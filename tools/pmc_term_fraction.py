#!/usr/bin/env python3
"""
Which grants have a publication that mentions a search term (e.g. NITRC), by institute.

Usage:
    python tools/pmc_term_fraction.py [raw_data_file] [options]

Default raw data file: data/nih_grants_raw_data.json
The grant publications file is found automatically:
    data/<name>_raw_data.json  ->  data/<name>_publications_pmids.json
The term's articles come from search_pmc.py (default: data/pmc_nitrc.json).

Options:
    --pmc FILE                         PMC search result (default: data/pmc_nitrc.json)
    --pmids FILE                       Grant publications (PMID) file
    --group-by funding|administering   How to assign grants to institutes (default: funding)
    --csv FILE                         Write the institute table to CSV
    --grants-csv FILE                  Write the list of matching grants to CSV

How it is calculated
--------------------
The unit is a core project (one grant, however many yearly awards or supplements it
has in the data). A grant "has a hit" if any publication linked to its core project
is in the term's PMC result set. For each institute the table gives:

  Grants / With hit   Core projects funded by the IC, and how many have a hit.
                      A multi-funded grant counts once for each IC that funds it,
                      so these columns do not add up across institutes (the TOTAL
                      row counts each grant once).
  Funding / Hit $     FY funding. With --group-by funding an IC gets its own share
                      of each grant's cost, so dollars do add up; with administering
                      the full cost goes to the administering IC.
  Papers              Unique matching papers linked to the IC's hit grants.

Grants with no derivable core project number (e.g. intramural ZIA/Z01) or no cost
data are left out and reported below the table.

Caveat: a grant's publications are all-time, while funding is for the queried years.
"""

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from nih_reporter_query import DATA_DIR
from fetch_grant_publications import derive_core_project_num
from publications_per_funding import ic_dollars


def compute(projects, pmids_by_project, term_pmids, group_by="funding"):
    """
    Returns (rows, grants, stats).
      rows:   IC -> {grants, hits, cost, hit_cost, papers(set)}
      grants: core -> {pmids (term PMIDs linked), ics, cost, title, projects}
    """
    term_pmids = {str(p) for p in term_pmids}
    stats = {"projects": len(projects), "no_core": 0, "no_pub_data": 0, "no_cost": 0}
    cores = {}

    for p in projects:
        num = p.get("project_num", "")
        core = derive_core_project_num(num)
        cost = ic_dollars(p, group_by)
        if not core:
            stats["no_core"] += 1
            continue
        if num not in pmids_by_project:
            stats["no_pub_data"] += 1
            continue
        if sum(cost.values()) <= 0:
            stats["no_cost"] += 1
            continue
        c = cores.setdefault(core, {"pmids": set(), "ic_cost": defaultdict(float),
                                    "title": p.get("project_title", ""), "projects": []})
        c["pmids"].update(str(x) for x in pmids_by_project[num])
        c["projects"].append(num)
        for ic, amt in cost.items():
            c["ic_cost"][ic] += amt

    rows = defaultdict(lambda: {"grants": 0, "hits": 0, "cost": 0.0, "hit_cost": 0.0, "papers": set()})
    grants = {}
    for core, c in cores.items():
        hit = c["pmids"] & term_pmids
        grants[core] = {"hit_pmids": hit, "cost": sum(c["ic_cost"].values()),
                        "ics": sorted(c["ic_cost"]), "title": c["title"], "projects": c["projects"]}
        for ic, amt in c["ic_cost"].items():
            r = rows[ic]
            r["grants"] += 1
            r["cost"] += amt
            if hit:
                r["hits"] += 1
                r["hit_cost"] += amt
                r["papers"] |= hit
    return dict(rows), grants, stats


def pct(a, b):
    return 100.0 * a / b if b else 0.0


def main():
    ap = argparse.ArgumentParser(description="Fraction of grants with a term-mentioning publication, by IC")
    ap.add_argument("raw_file", nargs="?", default=str(DATA_DIR / "nih_grants_raw_data.json"))
    ap.add_argument("--pmc", default=str(DATA_DIR / "pmc_nitrc.json"))
    ap.add_argument("--pmids")
    ap.add_argument("--group-by", choices=["funding", "administering"], default="funding")
    ap.add_argument("--csv")
    ap.add_argument("--grants-csv")
    args = ap.parse_args()

    raw_path = Path(args.raw_file)
    if args.pmids:
        pmids_path = Path(args.pmids)
    elif raw_path.name.endswith("_raw_data.json"):
        pmids_path = raw_path.with_name(raw_path.name[: -len("_raw_data.json")] + "_publications_pmids.json")
    else:
        raise SystemExit("Cannot infer the publications file; use --pmids")

    for path, hint in ((raw_path, "nih_reporter_query.py"), (pmids_path, "fetch_grant_publications.py"),
                       (Path(args.pmc), "search_pmc.py")):
        if not path.exists():
            raise SystemExit(f"Not found: {path}\nRun {hint} first.")

    raw = json.load(open(raw_path))
    pmids = json.load(open(pmids_path))
    pmc = json.load(open(args.pmc))

    rows, grants, stats = compute(raw["projects"], pmids, pmc["pmids"], args.group_by)
    term = pmc.get("term", "term")

    print("=" * 96)
    print(f"GRANTS WITH A PUBLICATION MENTIONING '{term}' (PMC full text), BY INSTITUTE")
    print(f"Grants: '{raw.get('search_text')}', fiscal year(s) {raw.get('fiscal_years')}   "
          f"Grouped by: {args.group_by} IC")
    print(f"'{term}' articles: {len(pmc['pmids']):,} PMIDs (searched {pmc.get('searched')})")
    print("=" * 96)
    print(f"\n{'Institute':<10} {'Grants':>7} {'With hit':>9} {'% grants':>9} "
          f"{'Funding':>16} {'Hit funding':>16} {'% $':>7} {'Papers':>8}")
    print("-" * 96)
    ordered = sorted(rows.items(), key=lambda kv: pct(kv[1]["hits"], kv[1]["grants"]), reverse=True)
    for ic, r in ordered:
        print(f"{ic:<10} {r['grants']:>7} {r['hits']:>9} {pct(r['hits'], r['grants']):>8.1f}% "
              f"${r['cost']:>14,.0f} ${r['hit_cost']:>14,.0f} {pct(r['hit_cost'], r['cost']):>6.1f}% "
              f"{len(r['papers']):>8}")
    n_all = len(grants)
    n_hit = sum(1 for g in grants.values() if g["hit_pmids"])
    cost_all = sum(r["cost"] for r in rows.values())
    cost_hit = sum(r["hit_cost"] for r in rows.values())
    papers = set().union(*[g["hit_pmids"] for g in grants.values()]) if grants else set()
    print("-" * 96)
    print(f"{'TOTAL':<10} {n_all:>7} {n_hit:>9} {pct(n_hit, n_all):>8.1f}% "
          f"${cost_all:>14,.0f} ${cost_hit:>14,.0f} {pct(cost_hit, cost_all):>6.1f}% {len(papers):>8}")

    print(f"\nGrants (core projects) analysed: {n_all} from {stats['projects']} award rows")
    print(f"Left out: {stats['no_core']} rows with no derivable core project number (e.g. intramural), "
          f"{stats['no_pub_data']} with no publication data, {stats['no_cost']} with no cost data")
    print("Note: publications are all-time per core project; funding is for the queried fiscal year(s).")

    if args.csv:
        with open(args.csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["institute", "grants", "grants_with_hit", "pct_grants", "funding",
                        "hit_funding", "pct_funding", "papers"])
            for ic, r in ordered:
                w.writerow([ic, r["grants"], r["hits"], f"{pct(r['hits'], r['grants']):.2f}",
                            f"{r['cost']:.2f}", f"{r['hit_cost']:.2f}",
                            f"{pct(r['hit_cost'], r['cost']):.2f}", len(r["papers"])])
        print(f"\nInstitute table written to {args.csv}")

    if args.grants_csv:
        with open(args.grants_csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["core_project", "funding_ics", "funding", "term_papers", "term_pmids", "title"])
            for core, g in sorted(grants.items(), key=lambda kv: -len(kv[1]["hit_pmids"])):
                if g["hit_pmids"]:
                    w.writerow([core, ";".join(g["ics"]), f"{g['cost']:.2f}", len(g["hit_pmids"]),
                                ";".join(sorted(g["hit_pmids"], key=int)), g["title"]])
        print(f"Matching grants written to {args.grants_csv}")


if __name__ == "__main__":
    main()
