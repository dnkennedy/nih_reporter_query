#!/usr/bin/env python3
"""
Fetch the full text of the papers found by search_pmc.py and extract every mention of
the search term, with its context.

Usage:
    python fetch_pmc_mentions.py [--pmc data/pmc_nitrc.json] [--limit N] [--refresh]
    python fetch_pmc_mentions.py --summary [--examples N]        # just summarise what is saved

Input:  data/pmc_<name>.json (from search_pmc.py)
Output: data/pmc_<name>_mentions.jsonl - one line per paper:
    {pmcid, pmid, title, year, status, n_mentions, mentions: [...]}
status is "ok", "no_body" (NCBI returned only metadata, so mentions in the text cannot
be seen), "not_returned" or "error" (the XML could not be parsed). Each mention records:
    location       title, abstract, keywords, body, figure, table, footnote, reference,
                   acknowledgments, back, supplement or other
    section        normalised section (methods, results, discussion, introduction,
                   data availability, conclusions, acknowledgments, ethics, other) or None
    section_title  the section heading as written
    form           url, nitrc-ir, nitrc-ce or name (the bare word)
    url, project   the URL, and the NITRC project it points to (e.g. /projects/conn -> "conn",
                   fcon_1000.projects.nitrc.org -> "fcon_1000")
    hidden_link    true when the URL is only in a link attribute, not in the visible text
    context        the surrounding text

Fetching is resumable: papers already in the output file are skipped, so an interrupted
run can simply be started again. Only the mentions are kept, not the full text.
Rate limit ~3 requests/second (~10/second with the NCBI_API_KEY environment variable).
No email is sent.
"""

import argparse
import json
import os
import random
import re
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

import requests

DATA_DIR = Path(__file__).resolve().parent / "data"
DATA_DIR.mkdir(exist_ok=True)

EFETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
TOOL = "nih_grant_analyzer"
BATCH = 10
CONTEXT_CHARS = 150

# Elements whose text we scan. Nested blocks are handled at the innermost level, except
# citations, which are scanned whole.
BLOCK = {"p", "article-title", "kwd", "mixed-citation", "element-citation", "td", "th",
         "title", "caption", "label", "attrib", "copyright-statement", "named-content"}
CITATION = {"mixed-citation", "element-citation"}
HREF_TAGS = {"ext-link", "uri"}

SECTION_GROUPS = [
    ("data availability", ("availab",)),
    ("methods", ("method", "material", "procedure", "experimental", "subjects", "participants", "pipeline")),
    ("results", ("result", "finding")),
    ("discussion", ("discussion", "limitation")),
    ("introduction", ("introduction", "background")),
    ("conclusions", ("conclusion",)),
    ("acknowledgments", ("acknowledg", "funding", "support")),
    ("ethics", ("ethic",)),
]


def section_group(title):
    t = (title or "").lower()
    for name, keys in SECTION_GROUPS:
        if any(k in t for k in keys):
            return name
    return "other"


def local(tag):
    return tag.rsplit("}", 1)[-1]


def norm_url(u):
    return re.sub(r"^https?://", "", u.strip().lower()).rstrip("/")


def clean_token(tok):
    return tok.strip("()[]{}<>\"'“”‘’.,;:")


def project_from_url(url):
    """NITRC project name from a URL, or None."""
    u = url if "://" in url else "http://" + url
    try:
        p = urlparse(u)
    except ValueError:          # e.g. a stray "[" in the text makes urlparse reject it
        return None
    host = (p.hostname or "").lower()
    m = re.search(r"/projects/([^/?#\s]+)", p.path, re.I)
    if m:
        return m.group(1).lower()
    if host.endswith(".nitrc.org") and host not in ("www.nitrc.org",):
        first = host.split(".")[0]
        return "nitrc-ir" if first == "ir" else first
    if host.endswith("nitrc.org") and re.match(r"/ir(/|$)", p.path, re.I):
        return "nitrc-ir"
    return None


def classify_nonurl(window):
    if re.search(r"nitrc[\s\-_]*(ir\b|image)", window, re.I):
        return "nitrc-ir"
    if re.search(r"nitrc[\s\-_]*ce\b", window, re.I):
        return "nitrc-ce"
    return "name"


def location_and_section(chain):
    """chain: elements from the block up to the root. Returns (location, section_title, section_group)."""
    tags = [local(c.tag) for c in chain]
    titles = []
    for c in reversed(chain):      # outermost first
        if local(c.tag) == "sec":
            t = c.find("title")
            titles.append("".join(t.itertext()).strip() if t is not None else "")
    section_title = titles[-1] if titles else None
    group = None
    for t in titles:               # the outermost recognisable heading wins
        g = section_group(t)
        if g != "other":
            group = g
            break
    if titles and group is None:
        group = "other"

    def has(t):
        return t in tags
    if has("ref-list"):
        loc = "reference"
    elif has("abstract"):
        loc = "abstract"
    elif has("kwd-group"):
        loc = "keywords"
    elif has("ack"):
        loc = "acknowledgments"
        group = group or "acknowledgments"
    elif has("front") and has("article-title"):
        loc = "title"
    elif has("supplementary-material"):
        loc = "supplement"
    elif has("table-wrap"):
        loc = "table"
    elif has("fig"):
        loc = "figure"
    elif has("fn-group") or has("fn"):
        loc = "footnote"
    elif has("body"):
        loc = "body"
    elif has("back"):
        loc = "back"
    else:
        loc = "other"
    return loc, section_title, group


def article_ids(article):
    pmcid = pmid = None
    for x in article.iter():
        if local(x.tag) == "article-id" and x.text:
            kind, val = x.get("pub-id-type"), x.text.strip()
            if kind == "pmid":
                pmid = val
            elif kind in ("pmcid", "pmc", "pmc-uid", "pmcaid") and pmcid is None:
                pmcid = val if val.upper().startswith("PMC") else "PMC" + val
            if pmid and pmcid:
                break
    return pmcid, pmid


def article_year(article):
    for x in article.iter():
        if local(x.tag) == "pub-date":
            y = x.find("year")
            if y is not None and y.text and y.text.strip().isdigit():
                return int(y.text.strip())
    return None


def window(txt, start, end):
    s, e = max(0, start - CONTEXT_CHARS), min(len(txt), end + CONTEXT_CHARS)
    return ("…" if s else "") + " ".join(txt[s:e].split()) + ("…" if e < len(txt) else "")


def extract_mentions(article, term):
    """Return (status, mentions) for one <article> element."""
    rx = re.compile(re.escape(term), re.I)
    parents = {c: p for p in article.iter() for c in p}
    body = next((c for c in article if local(c.tag) == "body"), None)
    has_body = body is not None and len("".join(body.itertext()).strip()) > 500

    skip = set()
    for el in article.iter():
        if local(el.tag) in CITATION:
            skip.update(d for d in el.iter() if d is not el)

    mentions = []
    for el in article.iter():
        if local(el.tag) not in BLOCK or el in skip:
            continue
        if local(el.tag) not in CITATION and any(local(c.tag) in BLOCK for c in el.iter() if c is not el):
            continue
        txt = "".join(el.itertext())
        hrefs = [v for e in el.iter() if local(e.tag) in HREF_TAGS
                 for k, v in e.attrib.items() if k.endswith("href") and rx.search(v)]
        if not rx.search(txt) and not hrefs:
            continue

        chain, e = [], el
        while e is not None:
            chain.append(e)
            e = parents.get(e)
        loc, sec_title, sec = location_and_section(chain)

        covered_until = -1
        for m in rx.finditer(txt):
            if m.start() < covered_until:
                continue
            ts = m.start()
            while ts > 0 and not txt[ts - 1].isspace():
                ts -= 1
            te = m.end()
            while te < len(txt) and not txt[te].isspace():
                te += 1
            covered_until = te
            token = clean_token(txt[ts:te])
            rec = {"location": loc, "section": sec, "section_title": sec_title,
                   "context": window(txt, m.start(), m.end()), "hidden_link": False}
            if re.search(r"nitrc\.org", token, re.I):
                rec.update(form="url", url=token, project=project_from_url(token))
            else:
                rec.update(form=classify_nonurl(txt[max(0, m.start() - 40):m.end() + 40]), url=None, project=None)
            mentions.append(rec)

        visible = txt.lower()
        for h in hrefs:
            if norm_url(h) in visible or norm_url(h).rstrip("/") in visible:
                continue            # the visible text already carries this link
            mentions.append({"location": loc, "section": sec, "section_title": sec_title, "form": "url",
                             "url": h, "project": project_from_url(h), "hidden_link": True,
                             "context": window(txt, 0, 0)})

    if mentions:
        return ("ok" if has_body else "no_body"), mentions
    return ("ok" if has_body else "no_body"), []


class Fetcher:
    def __init__(self):
        self.api_key = os.environ.get("NCBI_API_KEY")
        self.delay = 0.11 if self.api_key else 0.34
        self.session = requests.Session()

    def efetch(self, uids, retries=4):
        params = {"db": "pmc", "id": ",".join(uids), "retmode": "xml", "tool": TOOL}
        if self.api_key:
            params["api_key"] = self.api_key
        for attempt in range(retries):
            time.sleep(self.delay)
            try:
                r = self.session.get(EFETCH_URL, params=params, timeout=180)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise requests.HTTPError(f"HTTP {r.status_code}")
                r.raise_for_status()
                return ET.fromstring(r.content)
            except (requests.RequestException, ET.ParseError) as e:
                if attempt == retries - 1:
                    raise
                wait = 2 ** attempt * 2
                print(f"  (request failed: {e}; retrying in {wait}s)", flush=True)
                time.sleep(wait)


def load_done(path):
    done = {}
    if path.exists():
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        rec = json.loads(line)
                        done[rec["pmcid"]] = rec
                    except (ValueError, KeyError):
                        pass        # a truncated last line from an interrupted run
    return done


def fetch_all(pmcids, term, out_path, limit=None):
    done = load_done(out_path)
    todo = [p for p in pmcids if p not in done]
    if limit:
        todo = todo[:limit]
    print(f"{len(pmcids):,} papers; {len(done):,} already done; fetching {len(todo):,}", flush=True)
    fetcher = Fetcher()
    t0 = time.time()
    with open(out_path, "a") as out:
        for i in range(0, len(todo), BATCH):
            batch = todo[i:i + BATCH]
            root = fetcher.efetch([p[3:] for p in batch])
            seen = set()
            for art in root.iter():
                if local(art.tag) != "article":
                    continue
                pmcid, pmid = article_ids(art)
                if pmcid not in batch:
                    continue
                seen.add(pmcid)
                try:
                    status, mentions = extract_mentions(art, term)
                except Exception as e:      # keep going; the paper is recorded as an error
                    print(f"  (could not parse {pmcid}: {e})", flush=True)
                    status, mentions = "error", []
                title_el = next((e for e in art.iter() if local(e.tag) == "article-title"), None)
                rec = {"pmcid": pmcid, "pmid": pmid, "year": article_year(art),
                       "title": " ".join("".join(title_el.itertext()).split()) if title_el is not None else None,
                       "status": status, "n_mentions": len(mentions), "mentions": mentions}
                out.write(json.dumps(rec) + "\n")
            for p in batch:
                if p not in seen:
                    out.write(json.dumps({"pmcid": p, "pmid": None, "year": None, "title": None,
                                          "status": "not_returned", "n_mentions": 0, "mentions": []}) + "\n")
            out.flush()
            n = min(i + BATCH, len(todo))
            if (i // BATCH) % 10 == 9 or n == len(todo):
                rate = n / (time.time() - t0)
                print(f"  {n:,}/{len(todo):,} fetched ({rate:.1f} papers/s, ~{(len(todo) - n) / rate / 60:.0f} min left)",
                      flush=True)


def summarize(out_path, examples=0, term="the term"):
    recs = list(load_done(out_path).values())
    if not recs:
        print(f"No data in {out_path}")
        return
    status = Counter(r["status"] for r in recs)
    ok = [r for r in recs if r["status"] == "ok"]
    mentions = [dict(m, pmcid=r["pmcid"]) for r in recs for m in r["mentions"]]
    with_m = [r for r in recs if r["n_mentions"]]
    print("=" * 78)
    print(f"MENTIONS OF '{term}' IN PMC FULL TEXT")
    print("=" * 78)
    print(f"Papers fetched: {len(recs):,}   (full text {status['ok']:,}, metadata only {status['no_body']:,}, "
          f"not returned {status['not_returned']:,})")
    print(f"Papers with a detected mention: {len(with_m):,}   "
          f"(full-text papers with none detected: {sum(1 for r in ok if not r['n_mentions']):,})")
    counts = [r["n_mentions"] for r in with_m]
    if counts:
        print(f"Mentions: {len(mentions):,} total; per paper median {statistics.median(counts):g}, max {max(counts)}")

    def table(title, counter, total, top=None):
        print(f"\n{title}")
        for k, v in counter.most_common(top):
            print(f"  {v:>7,} {100 * v / total:5.1f}%  {k}")
    table("By location in the paper:", Counter(m["location"] for m in mentions), len(mentions))
    table("By section (body and back matter):",
          Counter(m["section"] or "(no section)" for m in mentions if m["location"] in ("body", "back")),
          max(1, sum(1 for m in mentions if m["location"] in ("body", "back"))))
    table("By form:", Counter(m["form"] for m in mentions), len(mentions))
    papers_by_project = defaultdict(set)
    for m in mentions:
        if m["project"]:
            papers_by_project[m["project"]].add(m["pmcid"])
    print(f"\nNITRC projects named in URLs: {len(papers_by_project):,} distinct; "
          f"{sum(1 for m in mentions if m['form'] == 'url' and not m['project']):,} URL mentions name no project")
    print("Most-cited projects (papers):")
    for proj, ps in sorted(papers_by_project.items(), key=lambda kv: -len(kv[1]))[:25]:
        print(f"  {len(ps):>6,}  {proj}")
    if examples:
        rnd = random.Random(1)
        print("\nExamples:")
        for m in rnd.sample(mentions, min(examples, len(mentions))):
            print(f"  [{m['form']} | {m['location']}/{m['section']}] {m['context']}")


def main():
    ap = argparse.ArgumentParser(description="Extract mentions of a PMC search term from full text")
    ap.add_argument("--pmc", default=str(DATA_DIR / "pmc_nitrc.json"))
    ap.add_argument("--limit", type=int, help="fetch at most N more papers (for a trial run)")
    ap.add_argument("--refresh", action="store_true", help="discard saved results and start again")
    ap.add_argument("--summary", action="store_true", help="only summarise the saved results")
    ap.add_argument("--examples", type=int, default=0, help="with --summary, show N random contexts")
    args = ap.parse_args()

    pmc_path = Path(args.pmc)
    if not pmc_path.exists():
        sys.exit(f"Not found: {pmc_path}\nRun search_pmc.py first.")
    pmc = json.load(open(pmc_path))
    out_path = DATA_DIR / f"{pmc_path.stem}_mentions.jsonl"
    if args.refresh and out_path.exists():
        out_path.unlink()
    if not args.summary:
        fetch_all(pmc["pmcids"], pmc["term"], out_path, args.limit)
    summarize(out_path, args.examples, pmc["term"])
    if not args.summary:
        print(f"\nSaved to {out_path}")


if __name__ == "__main__":
    main()
