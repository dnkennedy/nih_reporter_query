#!/usr/bin/env python3
"""
Build one self-contained HTML report that brings together all the summary results.

Usage:
    python tools/build_report.py [--raw data/nih_grants_neuroimaging_2024_raw_data.json]
                                 [--pmc data/pmc_nitrc.json] [--out FILE] [--png [FILE]]

Needs everything the individual tools need (all in data/):
    - your query's grants and their publications   (nih_reporter_query.py, fetch_grant_publications.py)
    - the PMC term search                          (search_pmc.py)
    - the grant/funding lookups for those papers   (tools/pmc_term_grant_funding.py)
    - the extracted mentions                       (fetch_pmc_mentions.py)

Sections of the report:
    1. Your grants: funding, publications and publications per $100M by institute
    2. Your grants with a paper that mentions the term, by institute
    3. All grants linked to the term's papers: the Blueprint institutes
    4. How the term is mentioned: where, how, and which NITRC projects
    5. How it is mentioned in papers linked to each Blueprint institute's grants

Everything is computed from the saved files (no network access). The output is one HTML
file with the data embedded; it works offline, follows light/dark mode, and every chart has
a "Show table" view. --png also saves a full-page image (needs Chrome, Chromium or Edge).
"""

import argparse
import json
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from nih_reporter_query import DATA_DIR, GrantAnalyzer
from fetch_grant_publications import derive_core_project_num
from fetch_pmc_mentions import load_done
import publications_per_funding as ppf
import pmc_term_fraction as ptf
import pmc_mentions_by_ic as pmi
from pmc_term_grant_funding import BLUEPRINT, load_links, summarize
from plot_term_grant_funding import build_data as build_blueprint, find_browser


def fmt_money(v):
    return f"${v / 1e9:.1f}B" if v >= 1e9 else f"${v / 1e6:.0f}M"


def ranked(counter, total, top=None):
    return [{"name": k, "count": v, "pct": 100.0 * v / total} for k, v in counter.most_common(top)]


def build_sections(raw, pmids_by_project, pmc, links, funding, mention_recs, term_label=None):
    """Assemble everything the page shows. Pure function of the loaded data."""
    term = pmc.get("term", "term")
    projects = raw["projects"]
    out = {"term": term, "query": f"'{raw.get('search_text')}', FY {', '.join(map(str, raw.get('fiscal_years', [])))}",
           "generated": date.today().isoformat(), "searched": pmc.get("searched")}

    # ---- 1. the user's grants: funding, publications, publications per $100M
    rows1, st1 = ppf.compute(projects, pmids_by_project, "funding")
    s1 = []
    for ic, r in rows1.items():
        s1.append({"ic": ic, "grants": r["grants"], "cost": r["cost"], "pubs": r["pubs"],
                   "rate": ppf.rate(r, 1e8)})
    s1.sort(key=lambda r: -r["cost"])
    tot_cost = sum(r["cost"] for r in s1)
    tot_pubs = sum(r["pubs"] for r in s1)
    core_pubs = defaultdict(set)
    for num, pm in pmids_by_project.items():
        core = derive_core_project_num(num)
        if core:
            core_pubs[core].update(pm)
    sizes = sorted((len(v) for v in core_pubs.values()), reverse=True)
    top50 = sum(sizes[:50]) / sum(sizes) if sum(sizes) else 0
    best = max(s1, key=lambda r: r["rate"] if r["cost"] > 1e7 else 0)
    out["s1"] = {
        "rows": s1, "overall_rate": tot_pubs / tot_cost * 1e8 if tot_cost else 0,
        "take": (f"{len(projects):,} awards ({fmt_money(tot_cost)} for the grants with publication data) are linked to "
                 f"{tot_pubs:,.0f} publications, about {tot_pubs / tot_cost * 1e8:,.0f} per $100M. "
                 f"{max(s1, key=lambda r: r['cost'])['ic']} holds the most funding; among institutes with over $10M, "
                 f"{best['ic']} has the most publications per dollar."),
        "notes": [f"Publications are all-time per core project while dollars are one fiscal year, so these rates are inflated; "
                  f"read them as a ranking, not as a productivity figure. Just 50 core projects account for {top50:.0%} of all publications.",
                  f"Large centre grants list the same papers on several cores: the table adds up to {tot_pubs:,.0f} publications "
                  f"but only {st1['unique_pmids']:,} are unique.",
                  f"Left out for lack of data: {st1['no_core']} intramural rows with no derivable core project number and "
                  f"{st1['no_cost']} with no cost. Funding is split between funding institutes in proportion to their dollars."],
    }

    # ---- 2. the user's grants with a paper mentioning the term
    rows2, grants2, st2 = ptf.compute(projects, pmids_by_project, pmc["pmids"], "funding")
    s2 = []
    for ic, r in rows2.items():
        s2.append({"ic": ic, "grants": r["grants"], "hits": r["hits"], "pct_grants": ptf.pct(r["hits"], r["grants"]),
                   "cost": r["cost"], "hit_cost": r["hit_cost"], "pct_cost": ptf.pct(r["hit_cost"], r["cost"]),
                   "papers": len(r["papers"])})
    s2.sort(key=lambda r: -r["pct_grants"])
    n_all = len(grants2)
    n_hit = sum(1 for g in grants2.values() if g["hit_pmids"])
    c_all = sum(r["cost"] for r in s2)
    c_hit = sum(r["hit_cost"] for r in s2)
    big = [r for r in s2 if r["grants"] >= 10]
    top2 = max(big, key=lambda r: r["pct_grants"]) if big else None
    out["s2"] = {
        "rows": s2, "overall_pct_grants": ptf.pct(n_hit, n_all), "overall_pct_cost": ptf.pct(c_hit, c_all),
        "n_all": n_all, "n_hit": n_hit,
        "take": (f"{n_hit:,} of {n_all:,} grants ({ptf.pct(n_hit, n_all):.1f}%) have a publication that mentions {term}, "
                 f"and they hold {ptf.pct(c_hit, c_all):.1f}% of the funding, so larger grants are more likely to. "
                 + (f"Among institutes with at least 10 grants, {top2['ic']} has the highest share ({top2['pct_grants']:.1f}%)." if top2 else "")),
        "notes": ["A grant is a core project (its yearly awards and supplements count once). It has a hit if any publication "
                  f"linked to it is among the {len(pmc['pmids']):,} papers whose PMC full text mentions {term}.",
                  "A multi-funded grant counts once for each institute that funds it; dollars are split by funding share. "
                  "Institutes with fewer than 10 grants are drawn faded: their percentages rest on very few grants."],
    }

    # ---- 3. all grants linked to the term's papers: Blueprint institutes
    bp = build_blueprint(pmc, links, funding, BLUEPRINT)
    out["s3"] = bp
    top_bp = max(bp["rows"], key=lambda r: r["rate_total"])
    out["s3"]["take"] = (f"{bp['kpis']['papers']:,} {term} papers link to {bp['kpis']['grants']:,} grants funded by a Blueprint institute "
                         f"(any year). NIMH and NIA have the most papers; {top_bp['ic']} has the most papers per dollar "
                         f"({top_bp['rate_total']:.1f} per $100M of total funding, against {bp['overall']['rate_total']:.1f} overall).")
    out["s3"]["notes"] = [
        "Papers whose PMC full text mentions the term and that NIH Reporter links to a grant the institute funded in any fiscal year. "
        f"Only {100 * bp['kpis']['papers_with_grant'] / bp['kpis']['pmc_papers']:.0f}% of the papers link to any grant, so these counts are a lower bound.",
        "Papers per $100M of the institute's own funding is inflated for institutes that are minor co-funders of large grants; "
        "the total-funding rate divides by all dollars on the same grants.",
        "Dollars are summed over every fiscal year in Reporter (subprojects excluded). "
        + (f"{', '.join(bp['skipped'])} not shown: Reporter reports its funding under the Office of the Director." if bp["skipped"] else "")]

    # ---- 4. how the term is mentioned
    status = Counter(r["status"] for r in mention_recs)
    ms = [dict(m, pmcid=r["pmcid"]) for r in mention_recs for m in r["mentions"]]
    with_m = [r for r in mention_recs if r["n_mentions"]]
    papers_by_project = defaultdict(set)
    for m in ms:
        if m["project"]:
            papers_by_project[m["project"]].add(m["pmcid"])
    top_proj = sorted(papers_by_project.items(), key=lambda kv: -len(kv[1]))[:15]
    body_back = [m for m in ms if m["location"] in ("body", "back")]
    n = len(ms)
    form = Counter(m["form"] for m in ms)
    out["s4"] = {
        "n_papers": len(mention_recs), "status": dict(status), "n_with_mention": len(with_m), "n_mentions": n,
        "median": statistics.median([r["n_mentions"] for r in with_m]) if with_m else 0,
        "location": ranked(Counter(m["location"] for m in ms), n),
        "section": ranked(Counter(m["section"] or "(no section)" for m in body_back), max(1, len(body_back))),
        "form": ranked(form, n),
        "projects": [{"name": k, "count": len(v), "pct": 0} for k, v in top_proj],
        "n_projects": len(papers_by_project),
        "take": (f"{len(with_m):,} of the {len(mention_recs):,} papers have a detected mention ({n:,} in all). "
                 f"{100 * form['url'] / n:.0f}% are URLs to NITRC pages, most are in the Methods section, and the most-named "
                 f"project is {top_proj[0][0]} ({len(top_proj[0][1]):,} papers)."),
        "notes": [f"{status['ok']:,} papers returned full text; {status['no_body']:,} ({100 * status['no_body'] / len(mention_recs):.0f}%) "
                  f"returned metadata only, so their mentions cannot be seen. A further "
                  f"{sum(1 for r in mention_recs if r['status'] == 'ok' and not r['n_mentions']):,} full-text papers matched in PMC but had no mention I could detect.",
                  f"Projects are the NITRC projects named in URLs ({len(papers_by_project):,} distinct); {sum(1 for m in ms if m['form'] == 'url' and not m['project']):,} "
                  "URL mentions point to the NITRC home page or a page that names no project. Spelling variants (for example fcon1000 and fcon_1000) are not merged. "
                  "Projects are not yet split into datasets and software.",
                  "Form: url = a link to nitrc.org; name = the word written in the text; NITRC-IR / NITRC-CE = the image repository / computational environment. "
                  "Section applies to mentions in the main text and back matter."],
    }

    # ---- 5. mention features by funding institute (Blueprint)
    mentions_by_pmid = {str(r["pmid"]): r for r in mention_recs if r.get("pmid")}
    per_ic, overall, _ = pmi.compute(mentions_by_pmid, links, funding, set(BLUEPRINT))
    all_s = pmi.summarize_papers(set(mentions_by_pmid), {p: pmi.paper_features(r) for p, r in mentions_by_pmid.items()})
    s5 = [{"ic": ic, "papers": s["papers"], "text": s["text"], "with_mention": s["with_mention"],
           "pct_url": s["pct_url"], "pct_name": s["pct_name"], "pct_ir": s["pct_ir"], "pct_methods": s["pct_methods"],
           "top_projects": [f"{p} ({c})" for p, c in s["top_projects"]]} for ic, s in per_ic.items()]
    s5.sort(key=lambda r: -r["papers"])
    top_methods = max(s5, key=lambda r: r["pct_methods"])
    out["s5"] = {
        "rows": s5, "all": {k: all_s[k] for k in ("pct_url", "pct_name", "pct_ir", "pct_methods", "papers")},
        "take": (f"The mix is much alike across institutes: about {overall['pct_url']:.0f}% of the papers with a mention have a URL. "
                 f"Papers linked to grants name {term} in the text more often ({overall['pct_name']:.0f}%) than {term} papers overall "
                 f"({all_s['pct_name']:.1f}%), and the same few projects lead everywhere."),
        "notes": ["Percentages are of the papers linked to the institute's grants that have a detected mention; a paper counts once per institute "
                  "and can appear under several. The line marks all {0} papers overall.".format(term),
                  f"{top_methods['ic']} has the highest Methods share ({top_methods['pct_methods']:.0f}%) but it rests on {top_methods['with_mention']:,} papers; "
                  "differences of a few points between institutes are within noise."],
    }

    out["kpis"] = [
        ["Awards in your query", f"{len(projects):,}", out["query"]],
        [f"Papers mentioning {term} in PMC", f"{len(pmc['pmcids']):,}", f"searched {pmc.get('searched')}"],
        ["Papers with readable full text", f"{status['ok']:,}", f"{status['no_body']:,} metadata only"],
        ["Papers with a detected mention", f"{len(with_m):,}", f"{n:,} mentions"],
        ["Grants linked to those papers", f"{summarize(links, funding, BLUEPRINT)['cores']:,}", "any year, any funder"],
        ["...funded by a Blueprint institute", f"{bp['kpis']['grants']:,}", f"{bp['kpis']['papers']:,} papers link to them"],
    ]
    return out


def load_everything(raw_path, pmc_path):
    stem = pmc_path.stem
    need = {"raw": raw_path, "pmc": pmc_path,
            "pmids": raw_path.with_name(raw_path.name.replace("_raw_data.json", "_publications_pmids.json")),
            "links": DATA_DIR / f"{stem}_grant_links.json", "funding": DATA_DIR / f"{stem}_grant_funding.json",
            "mentions": DATA_DIR / f"{stem}_mentions.jsonl"}
    hints = {"raw": "nih_reporter_query.py", "pmc": "search_pmc.py", "pmids": "fetch_grant_publications.py",
             "links": "tools/pmc_term_grant_funding.py", "funding": "tools/pmc_term_grant_funding.py",
             "mentions": "fetch_pmc_mentions.py"}
    for k, p in need.items():
        if not p.exists():
            raise SystemExit(f"Not found: {p}\nRun {hints[k]} first.")
    return (json.load(open(need["raw"])), json.load(open(need["pmids"])), json.load(open(need["pmc"])),
            load_links(need["links"]), json.load(open(need["funding"])), list(load_done(need["mentions"]).values()))


def main():
    ap = argparse.ArgumentParser(description="Build the combined HTML report")
    ap.add_argument("--raw", default=str(DATA_DIR / "nih_grants_neuroimaging_2024_raw_data.json"))
    ap.add_argument("--pmc", default=str(DATA_DIR / "pmc_nitrc.json"))
    ap.add_argument("--out")
    ap.add_argument("--png", nargs="?", const=True, help="also save a full-page PNG")
    args = ap.parse_args()

    raw_path, pmc_path = Path(args.raw), Path(args.pmc)
    data = build_sections(*load_everything(raw_path, pmc_path))
    out = Path(args.out) if args.out else DATA_DIR / f"{pmc_path.stem}_report.html"
    template = (Path(__file__).resolve().parent / "report_template.html").read_text()
    payload = json.dumps(data).replace("</", "<\\/")
    out.write_text(template.replace("__DATA__", payload).replace("__TITLE__", f"{data['term']} and NIH-funded neuroimaging: summary of findings"))
    print(f"Report written to {out}\nOpen it in a browser: open {out}")

    if args.png:
        browser = find_browser()
        if not browser:
            raise SystemExit("No Chrome, Chromium or Edge found, so no PNG was made.")
        png = out.with_suffix(".png") if args.png is True else Path(args.png)
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--window-size=1240,6200",
                        "--force-device-scale-factor=1", f"--screenshot={png}", out.resolve().as_uri() + "#static"],
                       capture_output=True, text=True, timeout=180)
        print(f"PNG written to {png}" if png.exists() else "PNG export failed")


if __name__ == "__main__":
    main()
