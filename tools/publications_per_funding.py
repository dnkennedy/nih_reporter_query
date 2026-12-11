#!/usr/bin/env python3
"""
Publications per $100 million of funding, by NIH Institute/Center.

Usage:
    python tools/publications_per_funding.py [raw_data_file] [options]

Default raw data file: data/nih_grants_raw_data.json
The matching publications file is found automatically:
    data/<name>_raw_data.json  ->  data/<name>_publications_pmids.json
(or give it explicitly with --pmids).

Options:
    --group-by funding|administering   How to assign grants to institutes (default: funding)
    --per AMOUNT                       Dollar denominator (default: 100000000)
    --pmids FILE                       Publications (PMID) file
    --csv FILE                         Also write the table to a CSV file

How it is calculated
--------------------
Funding is the FY cost of each grant. Publications are the unique PMIDs linked to
each grant's core project (so multiple awards/supplements on one core project are
not counted twice).

  funding        Each IC is credited with its own share of the grant's cost
                 (agency_ic_fundings), and the core project's publications are
                 split between the funding ICs in proportion to those dollars.
                 Publication counts can therefore be fractional.
  administering  Each grant is credited, in full, to its administering IC.

In both modes the IC rows add up to the overall total (no double counting of
dollars or publications from multi-funded grants).

Grants with no publication data (not fetched, or core project number could not be
derived, e.g. intramural ZIA/Z01 projects) are left out of BOTH the dollars and
the publication counts, and are reported separately.

Caveats: publications are everything linked to the core project to date (all years),
while dollars are for the queried fiscal year(s). A paper that cites several
core projects is counted once for each.
"""

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from nih_reporter_query import GrantAnalyzer, DATA_DIR
from fetch_grant_publications import derive_core_project_num


def ic_dollars(project, group_by):
    """Return {IC: dollars} for one project row."""
    _, total = GrantAnalyzer.extract_costs(project)
    if group_by == "administering":
        return {GrantAnalyzer.get_administering_ic(project): total}

    # funding: use each IC's own FY cost where the API provides it
    shares = {}
    for f in project.get("agency_ic_fundings") or []:
        if isinstance(f, dict):
            ic = f.get("abbreviation") or f.get("code")
            if ic:
                shares[ic] = shares.get(ic, 0) + (f.get("total_cost") or 0)
    if sum(shares.values()) > 0:
        return shares
    # fall back: split the grant's cost equally across its funding ICs
    ics = GrantAnalyzer.get_funding_ics(project)
    return {ic: total / len(ics) for ic in ics}


def compute(projects, pmids_by_project, group_by="funding"):
    """
    Returns (rows, stats). rows maps IC -> {grants, cost, pubs}.
    """
    stats = {"projects": len(projects), "no_core": 0, "no_pub_data": 0, "no_cost": 0,
             "used": 0, "excluded_cost": 0.0}
    core_pmids = {}                       # core -> set of PMIDs
    core_ic_cost = defaultdict(lambda: defaultdict(float))
    core_ic_grants = defaultdict(lambda: defaultdict(int))

    for p in projects:
        num = p.get("project_num", "")
        core = derive_core_project_num(num)
        cost = ic_dollars(p, group_by)
        total = sum(cost.values())

        if not core:
            stats["no_core"] += 1
            stats["excluded_cost"] += total
            continue
        if num not in pmids_by_project:
            stats["no_pub_data"] += 1
            stats["excluded_cost"] += total
            continue
        if total <= 0:
            stats["no_cost"] += 1
            continue

        stats["used"] += 1
        core_pmids.setdefault(core, set()).update(str(x) for x in pmids_by_project[num])
        for ic, amt in cost.items():
            core_ic_cost[core][ic] += amt
            core_ic_grants[core][ic] += 1

    rows = defaultdict(lambda: {"grants": 0, "cost": 0.0, "pubs": 0.0})
    for core, by_ic in core_ic_cost.items():
        core_total = sum(by_ic.values())
        n_pubs = len(core_pmids[core])
        for ic, amt in by_ic.items():
            rows[ic]["grants"] += core_ic_grants[core][ic]
            rows[ic]["cost"] += amt
            rows[ic]["pubs"] += n_pubs * amt / core_total

    stats["unique_pmids"] = len(set().union(*core_pmids.values())) if core_pmids else 0
    return dict(rows), stats


def rate(row, per):
    return row["pubs"] / row["cost"] * per if row["cost"] else 0.0


def main():
    ap = argparse.ArgumentParser(description="Publications per $100M by institute")
    ap.add_argument("raw_file", nargs="?", default=str(DATA_DIR / "nih_grants_raw_data.json"))
    ap.add_argument("--group-by", choices=["funding", "administering"], default="funding")
    ap.add_argument("--per", type=float, default=100_000_000)
    ap.add_argument("--pmids")
    ap.add_argument("--csv")
    args = ap.parse_args()

    raw_path = Path(args.raw_file)
    if args.pmids:
        pmids_path = Path(args.pmids)
    elif raw_path.name.endswith("_raw_data.json"):
        pmids_path = raw_path.with_name(raw_path.name[: -len("_raw_data.json")] + "_publications_pmids.json")
    else:
        raise SystemExit("Cannot infer the publications file; use --pmids")

    for path, hint in ((raw_path, "nih_reporter_query.py"), (pmids_path, "fetch_grant_publications.py")):
        if not path.exists():
            raise SystemExit(f"Not found: {path}\nRun {hint} first.")

    with open(raw_path) as f:
        raw = json.load(f)
    with open(pmids_path) as f:
        pmids = json.load(f)

    rows, stats = compute(raw["projects"], pmids, args.group_by)

    unit = f"${args.per / 1e6:g}M"
    print("=" * 84)
    print(f"PUBLICATIONS PER {unit} BY INSTITUTE")
    print(f"Search: '{raw.get('search_text')}'   Fiscal Year(s): {raw.get('fiscal_years')}")
    print(f"Grouped by: {args.group_by} IC")
    print("=" * 84)
    print(f"\n{'Institute':<12} {'Grants':>7} {'Total cost':>18} {'Publications':>13} {'Pubs per ' + unit:>16}")
    print("-" * 84)
    ordered = sorted(rows.items(), key=lambda kv: rate(kv[1], args.per), reverse=True)
    for ic, r in ordered:
        print(f"{ic:<12} {r['grants']:>7} ${r['cost']:>16,.0f} {r['pubs']:>13,.1f} {rate(r, args.per):>16.2f}")
    tot = {k: sum(r[k] for r in rows.values()) for k in ("grants", "cost", "pubs")}
    print("-" * 84)
    print(f"{'TOTAL':<12} {tot['grants']:>7} ${tot['cost']:>16,.0f} {tot['pubs']:>13,.1f} {rate(tot, args.per):>16.2f}")

    print(f"\nGrants included: {stats['used']} of {stats['projects']}")
    left_out = stats["no_core"] + stats["no_pub_data"]
    if left_out or stats["no_cost"]:
        print(f"Left out: {stats['no_core']} with no derivable core project number (e.g. intramural), "
              f"{stats['no_pub_data']} with no publication data, {stats['no_cost']} with no cost data")
        print(f"  (${stats['excluded_cost']:,.0f} of funding excluded from the table)")
    print(f"Unique PMIDs overall: {stats['unique_pmids']:,} "
          f"(table total {tot['pubs']:,.1f}; difference = papers linked to more than one core project)")
    print("Note: publications are all-time per core project; dollars are for the queried fiscal year(s).")

    if args.csv:
        with open(args.csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["institute", "grants", "total_cost", "publications", f"pubs_per_{unit}"])
            for ic, r in ordered:
                w.writerow([ic, r["grants"], f"{r['cost']:.2f}", f"{r['pubs']:.2f}", f"{rate(r, args.per):.4f}"])
        print(f"\nTable written to {args.csv}")


if __name__ == "__main__":
    main()
