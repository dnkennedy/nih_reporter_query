#!/usr/bin/env python3
"""
Search PubMed Central (full text) for a term and collect the matching PMCIDs/PMIDs.

Usage:
    python search_pmc.py TERM [--name NAME] [--email ADDRESS]

Example:
    python search_pmc.py NITRC

Output: data/pmc_<name>.json (name defaults to the lower-cased term), containing the
search term, the NCBI hit count, and the PMCIDs, PMIDs and PMCID->PMID mapping.

Notes:
- NCBI's ESearch will only return the first 9,999 hits of a query, so large result
  sets are split into publication-date ranges (by repeated bisection) until each
  slice is small enough, and the slices are merged. The merged total is checked
  against NCBI's own hit count.
- PMCIDs are converted to PMIDs with the PMC ID Converter. Some PMC articles have no
  PubMed record, so they have a PMCID but no PMID.
- Rate limit: ~3 requests/second, or ~10/second if the NCBI_API_KEY environment
  variable is set. No email is sent unless you pass --email.
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional

import requests

DATA_DIR = Path(__file__).resolve().parent / "data"
DATA_DIR.mkdir(exist_ok=True)

ESEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
IDCONV_URL = "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"
ESEARCH_MAX = 9999          # NCBI will not return hits beyond this per query
IDCONV_BATCH = 200
TOOL = "nih_grant_analyzer"


class NCBIClient:
    """Minimal rate-limited, retrying client for the two NCBI services used here."""

    def __init__(self, email: Optional[str] = None, api_key: Optional[str] = None):
        self.email = email
        self.api_key = api_key if api_key is not None else os.environ.get("NCBI_API_KEY")
        self.delay = 0.11 if self.api_key else 0.34
        self.session = requests.Session()
        self.requests_made = 0

    def _get(self, url: str, params: Dict, retries: int = 4) -> Dict:
        params = {**params, "tool": TOOL}
        if self.email:
            params["email"] = self.email
        if self.api_key:
            params["api_key"] = self.api_key
        for attempt in range(retries):
            time.sleep(self.delay)
            self.requests_made += 1
            try:
                r = self.session.get(url, params=params, timeout=60)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise requests.HTTPError(f"HTTP {r.status_code}")
                r.raise_for_status()
                data = r.json()
            except (requests.RequestException, ValueError) as e:
                if attempt == retries - 1:
                    raise
                wait = 2 ** attempt
                print(f"  (request failed: {e}; retrying in {wait}s)")
                time.sleep(wait)
                continue
            err = data.get("esearchresult", {}).get("ERROR")
            if err:
                raise RuntimeError(f"NCBI error: {err}")
            return data
        raise RuntimeError("unreachable")

    def esearch(self, term: str, retmax: int = 0) -> Dict:
        data = self._get(ESEARCH_URL, {"db": "pmc", "term": term, "retmax": retmax, "retmode": "json"})
        return data["esearchresult"]

    def idconv(self, ids: List[str]) -> List[Dict]:
        data = self._get(IDCONV_URL, {"ids": ",".join(ids), "format": "json"})
        return data.get("records", [])


def date_term(term: str, start: date, end: date) -> str:
    return f'({term}) AND ("{start:%Y/%m/%d}"[PDAT] : "{end:%Y/%m/%d}"[PDAT])'


def collect_pmcids(client, term: str,
                   start: date = date(1900, 1, 1), end: date = date(2100, 12, 31)) -> List[str]:
    """
    Return every PMCID (numeric UID as a string) matching the term, splitting the
    publication-date range as needed to stay under ESearch's 9,999-hit cap.
    """
    found: List[str] = []

    def walk(lo: date, hi: date):
        res = client.esearch(date_term(term, lo, hi))
        count = int(res["count"])
        if count == 0:
            return
        if count <= ESEARCH_MAX or lo == hi:
            if count > ESEARCH_MAX:
                print(f"  WARNING: {count} hits on the single day {lo}; only {ESEARCH_MAX} retrievable")
            ids = client.esearch(date_term(term, lo, hi), retmax=ESEARCH_MAX)["idlist"]
            found.extend(ids)
            print(f"  {lo} .. {hi}: {len(ids)} hits")
            return
        mid = lo + timedelta(days=(hi - lo).days // 2)
        walk(lo, mid)
        walk(mid + timedelta(days=1), hi)

    walk(start, end)
    return found


def convert_to_pmids(client, pmcids: List[str]) -> Dict[str, Optional[str]]:
    """Map 'PMC<uid>' -> PMID (or None when the article has no PubMed record)."""
    mapping: Dict[str, Optional[str]] = {}
    ids = [f"PMC{u}" for u in pmcids]
    for i in range(0, len(ids), IDCONV_BATCH):
        for rec in client.idconv(ids[i:i + IDCONV_BATCH]):
            pmcid = rec.get("pmcid") or rec.get("requested-id")
            pmid = rec.get("pmid")
            mapping[pmcid] = str(pmid) if pmid else None
        print(f"  converted {min(i + IDCONV_BATCH, len(ids))}/{len(ids)}")
    return mapping


def slug(term: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", term.lower()).strip("_") or "search"


def main():
    ap = argparse.ArgumentParser(description="Search PMC full text and collect PMCIDs/PMIDs")
    ap.add_argument("term")
    ap.add_argument("--name", help="output name (default: the term)")
    ap.add_argument("--email", help="optional contact email to send to NCBI")
    args = ap.parse_args()

    name = args.name or slug(args.term)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        sys.exit("--name may only contain letters, digits, _ . -")
    out_file = DATA_DIR / f"pmc_{name}.json"

    client = NCBIClient(email=args.email)
    total = int(client.esearch(args.term)["count"])
    print(f"PMC reports {total:,} full-text hits for '{args.term}'")
    if total == 0:
        sys.exit("Nothing found.")

    print("\nCollecting PMCIDs (splitting by publication date)...")
    uids = collect_pmcids(client, args.term)
    unique = sorted(set(uids), key=int)
    print(f"\nCollected {len(unique):,} unique PMCIDs ({len(uids) - len(unique)} duplicates across slices)")
    if len(unique) != total:
        print(f"WARNING: NCBI reported {total:,} hits but {len(unique):,} were collected "
              f"(records may have changed during the run, or lack a publication date)")

    print("\nConverting PMCIDs to PMIDs...")
    mapping = convert_to_pmids(client, unique)
    pmids = sorted({p for p in mapping.values() if p}, key=int)
    no_pmid = sum(1 for p in mapping.values() if not p)
    unmapped = len(unique) - len(mapping)
    print(f"\n{len(pmids):,} PMIDs; {no_pmid:,} PMC articles have no PubMed record"
          + (f"; {unmapped} not returned by the converter" if unmapped else ""))

    with open(out_file, "w") as f:
        json.dump({
            "term": args.term,
            "searched": date.today().isoformat(),
            "ncbi_count": total,
            "pmcids": [f"PMC{u}" for u in unique],
            "pmids": pmids,
            "pmcid_to_pmid": mapping,
        }, f, indent=1)
    print(f"Saved to {out_file}")


if __name__ == "__main__":
    main()
