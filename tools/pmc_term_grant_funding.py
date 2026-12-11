#!/usr/bin/env python3
"""
Which grants are linked to the papers found by search_pmc.py, and which institutes fund them?

Usage:
    python tools/pmc_term_grant_funding.py [--pmc data/pmc_nitrc.json] [--ics NCCIH NEI ...] [--refresh]

Unlike pmc_term_fraction.py (which only looks at the grants in your query), this looks
up ALL grants NIH Reporter links to the term's papers, in any year:

  1. PMID -> grants: Reporter publications search for every PMID in the PMC result
     (cached in data/pmc_<name>_grant_links.json).
  2. Grant -> funding institutes: Reporter projects search for each linked core project,
     across all its fiscal years (cached in data/pmc_<name>_grant_funding.json).
  3. Counts the grants, papers and dollars for a chosen set of institutes
     (default: the NIH Blueprint for Neuroscience Research institutes).

A grant counts as funded by an institute if that institute is listed in the grant's
funding (agency_ic_fundings) in ANY fiscal year. Caches are reused unless --refresh.

Limits:
- OBSSR is an NIH Office of the Director unit; Reporter reports its funding as "OD",
  so OBSSR cannot be told apart and is not counted (the Blueprint count is a lower bound).
- Intramural (Z*) projects are not in Reporter's project search, so their funding
  institutes are unknown; they are reported separately.
"""

import argparse
import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from nih_reporter_query import DATA_DIR

PUBS_URL = "https://api.reporter.nih.gov/v2/publications/search"
PROJECTS_URL = "https://api.reporter.nih.gov/v2/projects/search"
BLUEPRINT = ["NCCIH", "NEI", "NIA", "NIAAA", "NIBIB", "NICHD", "NIDA", "NIDCR", "NIEHS", "NIMH", "NINDS", "OBSSR"]


def post(session, url, payload, retries=4):
    for attempt in range(retries):
        time.sleep(1)  # Reporter asks for at most 1 request/second
        try:
            r = session.post(url, json=payload, timeout=120)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as e:
            if attempt == retries - 1:
                raise
            print(f"  (request failed: {e}; retrying)")
            time.sleep(2 ** attempt)


def fetch_links(session, pmids, batch=250):
    """PMID -> [core projects] via the Reporter publications search."""
    links = defaultdict(set)
    for i in range(0, len(pmids), batch):
        ids = [int(p) for p in pmids[i:i + batch]]
        offset = 0
        while True:
            d = post(session, PUBS_URL, {"criteria": {"pmids": ids}, "offset": offset, "limit": 500})
            res = d["results"]
            for rec in res:
                links[str(rec["pmid"])].add(rec["coreproject"])
            offset += len(res)
            if not res or offset >= d["meta"]["total"]:
                break
        print(f"  links: {min(i + batch, len(pmids))}/{len(pmids)} PMIDs")
    return {k: sorted(v) for k, v in links.items()}


def fetch_funding(session, cores, batch=25):
    """core project -> {'admin': [...], 'funders': {IC: dollars}} across all fiscal years."""
    out = {}
    fields = ["CoreProjectNum", "FiscalYear", "SubprojectId", "AgencyIcFundings", "AgencyIcAdmin"]
    for i in range(0, len(cores), batch):
        chunk = cores[i:i + batch]
        offset = 0
        while True:
            d = post(session, PROJECTS_URL, {"criteria": {"project_nums": chunk, "exclude_subprojects": True}, "include_fields": fields,
                                             "offset": offset, "limit": 500})
            res = d["results"]
            for p in res:
                core = p.get("core_project_num")
                # Subproject rows repeat their parent project's money; never add them in
                if core not in chunk or p.get("subproject_id") is not None:
                    continue
                rec = out.setdefault(core, {"admin": set(), "funders": defaultdict(float)})
                admin = (p.get("agency_ic_admin") or {}).get("abbreviation")
                if admin:
                    rec["admin"].add(admin)
                for f in p.get("agency_ic_fundings") or []:
                    ic = f.get("abbreviation") or f.get("code")
                    if ic:
                        rec["funders"][ic] += f.get("total_cost") or 0
            offset += len(res)
            if not res or offset >= d["meta"]["total"]:
                break
        print(f"  funding: {min(i + batch, len(cores))}/{len(cores)} core projects")
    return {c: {"admin": sorted(r["admin"]), "funders": dict(r["funders"])} for c, r in out.items()}


def load_links(path):
    """Load a cached PMID -> core projects file (also accepts a raw list of Reporter records)."""
    links = json.load(open(path))
    if isinstance(links, list):
        tmp = defaultdict(set)
        for rec in links:
            tmp[str(rec["pmid"])].add(rec["coreproject"])
        links = {k: sorted(v) for k, v in tmp.items()}
    return links


def summarize(links, funding, ics):
    """Pure counting step. Returns a dict of results."""
    ics = set(ics)
    cores = {c for cs in links.values() for c in cs}
    known = {c for c in cores if c in funding}
    unknown = cores - known
    bp = {c for c in known if ics & set(funding[c]["funders"])}
    bp_admin = {c for c in known if ics & set(funding[c]["admin"])}

    papers_by_core = defaultdict(set)
    for pmid, cs in links.items():
        for c in cs:
            papers_by_core[c].add(pmid)

    per_ic = {}
    for ic in sorted(ics):
        gs = [c for c in known if ic in funding[c]["funders"]]
        per_ic[ic] = {
            "grants": len(gs),
            "papers": len(set().union(*[papers_by_core[c] for c in gs])) if gs else 0,
            "ic_funding": sum(funding[c]["funders"][ic] for c in gs),            # this IC's own dollars
            "grant_funding": sum(sum(funding[c]["funders"].values()) for c in gs),  # all ICs' dollars
        }
    papers_bp = set().union(*[papers_by_core[c] for c in bp]) if bp else set()
    return {"papers_with_grant": len(links), "cores": len(cores), "known": len(known),
            "unknown": len(unknown), "unknown_intramural": sum(1 for c in unknown if c.startswith("Z")),
            "bp": len(bp), "bp_admin": len(bp_admin), "per_ic": per_ic, "papers_bp": len(papers_bp),
            # no double counting: each grant once; each IC's dollars counted once
            "bp_ic_funding": sum(funding[c]["funders"].get(ic, 0) for c in bp for ic in ics),
            "bp_grant_funding": sum(sum(funding[c]["funders"].values()) for c in bp)}


def main():
    ap = argparse.ArgumentParser(description="Grants linked to a PMC term's papers, by funding institute")
    ap.add_argument("--pmc", default=str(DATA_DIR / "pmc_nitrc.json"))
    ap.add_argument("--ics", nargs="+", default=BLUEPRINT, help="institutes to count (default: NIH Blueprint)")
    ap.add_argument("--refresh", action="store_true", help="ignore cached lookups")
    args = ap.parse_args()

    pmc_path = Path(args.pmc)
    if not pmc_path.exists():
        raise SystemExit(f"Not found: {pmc_path}\nRun search_pmc.py first.")
    pmc = json.load(open(pmc_path))
    stem = pmc_path.stem
    links_file = DATA_DIR / f"{stem}_grant_links.json"
    funding_file = DATA_DIR / f"{stem}_grant_funding.json"
    session = requests.Session()

    if links_file.exists() and not args.refresh:
        links = load_links(links_file)
        print(f"Using cached PMID->grant links ({links_file.name})")
    else:
        print(f"Looking up grants for {len(pmc['pmids']):,} PMIDs...")
        links = fetch_links(session, pmc["pmids"])
        json.dump(links, open(links_file, "w"))

    cores = sorted({c for cs in links.values() for c in cs})
    if funding_file.exists() and not args.refresh:
        funding = json.load(open(funding_file))
        print(f"Using cached funding lookups ({funding_file.name})")
    else:
        todo = [c for c in cores if not c.startswith("Z")]   # intramural projects aren't searchable
        print(f"Looking up funding institutes for {len(todo):,} core projects...")
        funding = fetch_funding(session, todo)
        json.dump(funding, open(funding_file, "w"))

    s = summarize(links, funding, args.ics)
    term = pmc.get("term", "term")
    print("\n" + "=" * 78)
    print(f"GRANTS LINKED TO '{term}' PAPERS, BY FUNDING INSTITUTE")
    print("=" * 78)
    print(f"Papers mentioning '{term}' in PMC:          {len(pmc['pmids']):>7,}")
    print(f"  ...that link to at least one grant:       {s['papers_with_grant']:>7,}")
    print(f"Unique grants (core projects) linked:       {s['cores']:>7,}")
    print(f"  with funding data in Reporter:            {s['known']:>7,}")
    print(f"  without (intramural {s['unknown_intramural']}, other {s['unknown'] - s['unknown_intramural']}):"
          f"{'':<10}{s['unknown']:>7,}")
    print(f"\nInstitutes counted: {', '.join(sorted(args.ics))}")
    print(f"Grants funded by at least one of them (any year): {s['bp']:>6,}")
    print(f"Grants administered by one of them:               {s['bp_admin']:>6,}")
    print(f"Papers linked to at least one such grant:         {s['papers_bp']:>6,}")
    print("\nBy institute (a grant or paper can be counted under several institutes):")
    def per100m(papers, dollars):
        return papers / dollars * 100_000_000 if dollars else 0.0

    print(f"  {'IC':<8} {'Grants':>7} {'Papers':>8} {'IC funding':>16} {'Total funding':>16} "
          f"{'Papers/$100M (IC)':>18} {'Papers/$100M (total)':>21}")
    for ic, r in sorted(s["per_ic"].items(), key=lambda kv: -kv[1]["papers"]):
        print(f"  {ic:<8} {r['grants']:>7,} {r['papers']:>8,} ${r['ic_funding']:>14,.0f} ${r['grant_funding']:>14,.0f} "
              f"{per100m(r['papers'], r['ic_funding']):>18.1f} {per100m(r['papers'], r['grant_funding']):>21.1f}")
    print(f"  {'UNIQUE':<8} {s['bp']:>7,} {s['papers_bp']:>8,} ${s['bp_ic_funding']:>14,.0f} ${s['bp_grant_funding']:>14,.0f} "
          f"{per100m(s['papers_bp'], s['bp_ic_funding']):>18.1f} {per100m(s['papers_bp'], s['bp_grant_funding']):>21.1f}")
    print("\n  IC funding = that institute's own dollars on those grants; Total funding = all institutes' dollars on them.")
    print("  UNIQUE row: each grant and paper counted once; IC funding is summed over the listed institutes.")
    print("  Papers/$100M (IC) divides by the institute's own dollars, so it is inflated for institutes that are")
    print("  minor co-funders of big grants; Papers/$100M (total) divides by all dollars on the same grants.")
    print("  Dollars are summed over every fiscal year in Reporter (subprojects excluded, to avoid double counting).")
    if "OBSSR" in args.ics:
        print("\nNote: OBSSR funding is reported by Reporter as 'OD', so it is not counted here.")


if __name__ == "__main__":
    main()
