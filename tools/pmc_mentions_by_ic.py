#!/usr/bin/env python3
"""
Join term mentions (fetch_pmc_mentions.py) to grants and funding institutes.

Usage:
    python tools/pmc_mentions_by_ic.py [--pmc data/pmc_nitrc.json] [--ics NIMH NIA ... | --ics ALL]
                                       [--grants-raw data/<name>_raw_data.json]
                                       [--csv FILE] [--grants-csv FILE]

Needs (all in data/): the mentions file from fetch_pmc_mentions.py, and the grant lookups
cached by pmc_term_grant_funding.py (run that first).

For each institute (default: the NIH Blueprint institutes) it takes the papers linked to
grants the institute funded (any fiscal year), and reports how the term is mentioned in
them: how many have text we could read, how many have a mention, and what share of those
mention it as a URL, as a written name, as NITRC-IR (the image repository), or in the
Methods section; plus the most-named projects.

--grants-raw restricts everything to the grants in a query (e.g. the neuroimaging 2024
grants), matched by core project number.
--csv writes the institute table; --grants-csv writes one row per grant with the features
of the mentions in its linked papers.

A paper counts once per institute, but can appear under several. Percentages are of papers
with a detected mention. Papers whose text could not be fetched have no mention features.
"""

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from nih_reporter_query import DATA_DIR
from fetch_grant_publications import derive_core_project_num
from pmc_term_grant_funding import BLUEPRINT, load_links


def paper_features(rec):
    """Summarise one paper's mention record (None when there is no record)."""
    if rec is None:
        return {"text": False, "mention": False, "forms": set(), "sections": set(), "projects": set()}
    ms = rec["mentions"]
    return {"text": rec["status"] == "ok", "mention": bool(ms),
            "forms": {m["form"] for m in ms}, "sections": {m["section"] for m in ms if m["section"]},
            "projects": {m["project"] for m in ms if m["project"]}}


def summarize_papers(pmids, feats):
    """Aggregate paper features over a set of PMIDs."""
    fs = [feats.get(p) or paper_features(None) for p in pmids]
    with_m = [f for f in fs if f["mention"]]
    n = len(with_m)

    def share(pred):
        return 100.0 * sum(1 for f in with_m if pred(f)) / n if n else 0.0
    proj = Counter(p for f in with_m for p in f["projects"])
    return {"papers": len(fs), "text": sum(1 for f in fs if f["text"]), "with_mention": n,
            "pct_url": share(lambda f: "url" in f["forms"]),
            "pct_name": share(lambda f: "name" in f["forms"]),
            "pct_ir": share(lambda f: "nitrc-ir" in f["forms"]),
            "pct_methods": share(lambda f: "methods" in f["sections"]),
            "top_projects": proj.most_common(5)}


def compute(mentions_by_pmid, links, funding, ics, core_filter=None):
    """
    mentions_by_pmid: PMID -> mention record; links: PMID -> [core projects];
    funding: core -> {admin, funders}; ics: set of institutes or None for all.
    Returns (per_ic, overall, grants) where grants maps core -> info.
    """
    feats = {p: paper_features(r) for p, r in mentions_by_pmid.items()}
    papers_by_ic = defaultdict(set)
    grants = {}
    all_papers = set()
    for pmid, cores in links.items():
        for core in cores:
            if core_filter is not None and core not in core_filter:
                continue
            f = funding.get(core)
            if f is None:
                continue
            all_papers.add(pmid)
            g = grants.setdefault(core, {"funders": f["funders"], "admin": f["admin"], "pmids": set()})
            g["pmids"].add(pmid)
            for ic in f["funders"]:
                if ics is None or ic in ics:
                    papers_by_ic[ic].add(pmid)
    per_ic = {ic: summarize_papers(ps, feats) for ic, ps in papers_by_ic.items()}
    overall = summarize_papers(all_papers, feats)
    for core, g in grants.items():
        s = summarize_papers(g["pmids"], feats)
        g.update(s)
        g["forms"] = sorted({x for p in g["pmids"] for x in feats.get(p, paper_features(None))["forms"]})
    return per_ic, overall, grants


def main():
    ap = argparse.ArgumentParser(description="Mention features by funding institute")
    ap.add_argument("--pmc", default=str(DATA_DIR / "pmc_nitrc.json"))
    ap.add_argument("--ics", nargs="+", default=BLUEPRINT, help="institutes, or ALL")
    ap.add_argument("--grants-raw", help="restrict to the grants in this query's raw data file")
    ap.add_argument("--csv")
    ap.add_argument("--grants-csv")
    args = ap.parse_args()

    stem = Path(args.pmc).stem
    paths = {"pmc": Path(args.pmc), "mentions": DATA_DIR / f"{stem}_mentions.jsonl",
             "links": DATA_DIR / f"{stem}_grant_links.json", "funding": DATA_DIR / f"{stem}_grant_funding.json"}
    hints = {"pmc": "search_pmc.py", "mentions": "fetch_pmc_mentions.py",
             "links": "tools/pmc_term_grant_funding.py", "funding": "tools/pmc_term_grant_funding.py"}
    for k, p in paths.items():
        if not p.exists():
            raise SystemExit(f"Not found: {p}\nRun {hints[k]} first.")

    pmc = json.load(open(paths["pmc"]))
    mentions = {}
    for line in open(paths["mentions"]):
        r = json.loads(line)
        if r.get("pmid"):
            mentions[str(r["pmid"])] = r
    links = load_links(paths["links"])
    funding = json.load(open(paths["funding"]))

    core_filter = None
    scope = "all grants Reporter links to the papers"
    if args.grants_raw:
        raw = json.load(open(args.grants_raw))
        core_filter = {derive_core_project_num(p.get("project_num", "")) for p in raw["projects"]} - {None}
        scope = f"grants in '{raw.get('search_text')}', FY {raw.get('fiscal_years')} ({len(core_filter):,} core projects)"

    ics = None if args.ics == ["ALL"] else set(args.ics)
    per_ic, overall, grants = compute(mentions, links, funding, ics, core_filter)
    term = pmc.get("term", "term")
    all_papers = summarize_papers(set(mentions), {p: paper_features(r) for p, r in mentions.items()})

    print("=" * 112)
    print(f"HOW '{term}' IS MENTIONED IN PAPERS LINKED TO GRANTS, BY FUNDING INSTITUTE")
    print(f"Scope: {scope}")
    print("=" * 112)
    print(f"\n{'':<12} {'Papers':>7} {'Text':>7} {'Mention':>8} | {'URL':>6} {'Name':>6} {'NITRC-IR':>9} {'Methods':>8}    (% of papers with a mention)")
    print("-" * 112)

    def line(label, s):
        print(f"{label:<12} {s['papers']:>7,} {s['text']:>7,} {s['with_mention']:>8,} | {s['pct_url']:>5.1f}% "
              f"{s['pct_name']:>5.1f}% {s['pct_ir']:>8.1f}% {s['pct_methods']:>7.1f}%")
    ordered = sorted(per_ic.items(), key=lambda kv: -kv[1]["papers"])
    for ic, s in ordered:
        line(ic, s)
    print("-" * 112)
    line("All linked", overall)
    line("All papers", all_papers)

    print("\nMost-named NITRC projects (papers) per institute:")
    for ic, s in ordered:
        print(f"  {ic:<8} " + ", ".join(f"{p} ({n})" for p, n in s["top_projects"]))

    if args.csv:
        with open(args.csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["institute", "papers", "text_available", "with_mention", "pct_url", "pct_name",
                        "pct_nitrc_ir", "pct_methods", "top_projects"])
            for ic, s in ordered:
                w.writerow([ic, s["papers"], s["text"], s["with_mention"], f"{s['pct_url']:.2f}", f"{s['pct_name']:.2f}",
                            f"{s['pct_ir']:.2f}", f"{s['pct_methods']:.2f}",
                            ";".join(f"{p}:{n}" for p, n in s["top_projects"])])
        print(f"\nInstitute table written to {args.csv}")
    if args.grants_csv:
        with open(args.grants_csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["core_project", "administering_ic", "funding_ics", "papers", "papers_with_mention",
                        "forms", "projects_named"])
            for core, g in sorted(grants.items(), key=lambda kv: -kv[1]["with_mention"]):
                w.writerow([core, ";".join(g["admin"]), ";".join(sorted(g["funders"])), g["papers"],
                            g["with_mention"], ";".join(g["forms"]), ";".join(p for p, _ in g["top_projects"])])
        print(f"Grant list written to {args.grants_csv}")


if __name__ == "__main__":
    main()
