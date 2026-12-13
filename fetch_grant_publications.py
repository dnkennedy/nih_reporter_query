#!/usr/bin/env python3
"""
Fetch publications for NIH grants from NIH Reporter API

This script reads saved grant data and queries the NIH Reporter Publications API
to retrieve publications (PMIDs) associated with each grant.

Usage:
    python fetch_grant_publications.py [input_file] [--only-missing]

Default input: data/nih_grants_raw_data.json

--only-missing skips the questions and fetches only the awards that are not already in
the saved publications file for this input, then merges them in. Use it after a fix
that makes more awards fetchable, instead of fetching everything again.
"""

import argparse
import requests
import json
import time
import sys
from typing import Dict, List, Optional
import re
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
DATA_DIR.mkdir(exist_ok=True)


def derive_core_project_num(project_num: str) -> Optional[str]:
    """
    Derive core project number from full project number.

    Examples:
        "5R00MH127296-04" -> "R00MH127296"
        "1R43NS074540-01" -> "R43NS074540"
        "5T32EB001680-20" -> "T32EB001680"
        "5DP1DA058986-02" -> "DP1DA058986"   (activity codes need not be letter+digits)
        "1ZIAMH002917-17" -> "ZIAMH002917"   (intramural)

    Args:
        project_num: Full project number

    Returns:
        Core project number (without type prefix and year suffix)
    """
    if not project_num:
        return None

    # Remove leading digits (application type: 1-9)
    # and trailing dash with digits (year/amendment: -01, -04, etc)
    # The activity code is three characters (R01, UG3, DP1, IK2, P2C, ZIA, ...), then a
    # two-letter institute code and the serial number.
    match = re.match(r'^\d*([A-Z][A-Z0-9]{2}[A-Z]{2}\d+)', project_num)
    if match:
        return match.group(1)

    return None


class PublicationsAPI:
    """Interface to NIH Reporter Publications API v2"""

    BASE_URL = "https://api.reporter.nih.gov/v2/publications/search"

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        })

    def get_publications_by_core_project_num(
        self,
        core_project_num: str,
        limit: int = 500,
        offset: int = 0
    ) -> Optional[Dict]:
        """
        Query publications for a specific core project number.

        Args:
            core_project_num: Core project number (e.g., 'R01CA123456')
            limit: Maximum results per request (max 500)
            offset: Pagination offset

        Returns:
            Dictionary with publication results
        """
        payload = {
            "criteria": {
                "core_project_nums": [core_project_num]
            },
            "limit": limit,
            "offset": offset
        }

        # Rate limiting: 1 request per second
        time.sleep(1)

        try:
            response = self.session.post(self.BASE_URL, json=payload)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            print(f"Error querying publications for {core_project_num}: {e}")
            return None

    def get_all_publications_for_project(
        self,
        core_project_num: str
    ) -> List[Dict]:
        """
        Retrieve all publications for a project, handling pagination.

        Args:
            core_project_num: Core project number

        Returns:
            List of all publication records
        """
        all_pubs = []
        offset = 0
        limit = 500

        while True:
            result = self.get_publications_by_core_project_num(
                core_project_num, limit, offset
            )

            if not result or "results" not in result:
                break

            pubs = result["results"]
            if not pubs:
                break

            all_pubs.extend(pubs)

            total = result.get("meta", {}).get("total", 0)
            if len(all_pubs) >= total:
                break

            offset += limit

        return all_pubs


def load_grant_data(filename: str) -> Dict:
    """Load grant data from JSON file"""
    with open(filename, 'r') as f:
        return json.load(f)


def fetch_publications_for_grants(
    projects: List[Dict],
    max_projects: Optional[int] = None
) -> Dict[str, List[Dict]]:
    """
    Fetch publications for a list of projects.

    Args:
        projects: List of project dictionaries
        max_projects: Optional limit on number of projects to query

    Returns:
        Dictionary mapping project_num -> list of publications
    """
    api = PublicationsAPI()
    publications_by_project = {}

    projects_to_process = projects[:max_projects] if max_projects else projects
    total = len(projects_to_process)

    print(f"Fetching publications for {total} projects...")
    print("(Rate limited to 1 request/second)")
    print()

    for i, project in enumerate(projects_to_process, 1):
        project_num = project.get("project_num", "")

        # Derive core project number from full project number
        core_project_num = derive_core_project_num(project_num)

        if not core_project_num:
            print(f"{i}/{total}: {project_num} - Could not derive core project number, skipping")
            continue

        print(f"{i}/{total}: {project_num} -> {core_project_num}...", end=" ")

        pubs = api.get_all_publications_for_project(core_project_num)

        if pubs:
            publications_by_project[project_num] = pubs
            print(f"Found {len(pubs)} publications")
        else:
            publications_by_project[project_num] = []
            print("No publications found")

    return publications_by_project


def extract_pmids(publications: List[Dict]) -> List[str]:
    """Extract PMIDs from publication records"""
    pmids = []
    for pub in publications:
        pmid = pub.get("pmid")
        if pmid:
            pmids.append(str(pmid))
    return pmids


def generate_summary(
    projects: List[Dict],
    publications_by_project: Dict[str, List[Dict]]
) -> Dict:
    """
    Generate summary statistics about publications per project.

    Returns:
        Dictionary with summary statistics
    """
    total_projects = len(projects)
    projects_with_pubs = len([p for p in publications_by_project.values() if p])
    total_publications = sum(len(pubs) for pubs in publications_by_project.values())

    pub_counts = [len(pubs) for pubs in publications_by_project.values()]
    pub_counts_sorted = sorted(pub_counts, reverse=True)

    summary = {
        "total_projects_queried": total_projects,
        "projects_with_publications": projects_with_pubs,
        "projects_without_publications": total_projects - projects_with_pubs,
        "total_publications": total_publications,
        "avg_publications_per_project": total_publications / total_projects if total_projects > 0 else 0,
        "max_publications_per_project": max(pub_counts) if pub_counts else 0,
        "min_publications_per_project": min(pub_counts) if pub_counts else 0,
    }

    # Percentiles
    if pub_counts_sorted:
        n = len(pub_counts_sorted)
        summary["median_publications"] = pub_counts_sorted[n // 2]
        summary["75th_percentile"] = pub_counts_sorted[n // 4]
        summary["90th_percentile"] = pub_counts_sorted[n // 10] if n >= 10 else pub_counts_sorted[0]

    return summary


def print_summary_report(summary: Dict, publications_by_project: Dict[str, List[Dict]]):
    """Print a formatted summary report"""
    print()
    print("=" * 80)
    print("PUBLICATION SUMMARY")
    print("=" * 80)
    print()

    print(f"Total projects queried: {summary['total_projects_queried']}")
    print(f"Projects with publications: {summary['projects_with_publications']}")
    print(f"Projects without publications: {summary['projects_without_publications']}")
    print(f"Total publications found: {summary['total_publications']}")
    print()

    print(f"Average publications per project: {summary['avg_publications_per_project']:.2f}")
    print(f"Median publications per project: {summary.get('median_publications', 0)}")
    print(f"Maximum publications (single project): {summary['max_publications_per_project']}")
    print(f"Minimum publications (single project): {summary['min_publications_per_project']}")
    print()

    # Top 10 projects by publication count
    projects_sorted = sorted(
        publications_by_project.items(),
        key=lambda x: len(x[1]),
        reverse=True
    )

    print("=" * 80)
    print("TOP 10 PROJECTS BY PUBLICATION COUNT")
    print("=" * 80)
    print(f"{'Project Number':<25} {'Publications':<15} {'PMIDs (first 5)'}")
    print("-" * 80)

    for project_num, pubs in projects_sorted[:10]:
        pmids = extract_pmids(pubs)
        pmids_display = ', '.join(pmids[:5])
        if len(pmids) > 5:
            pmids_display += f" ... (+{len(pmids)-5} more)"
        print(f"{project_num:<25} {len(pubs):<15} {pmids_display}")


def save_results(
    publications_by_project: Dict[str, List[Dict]],
    summary: Dict,
    output_prefix: str
):
    """Save publication data and summary to files"""

    # Save detailed publication data
    detailed_file = f"{output_prefix}_detailed.json"
    with open(detailed_file, 'w') as f:
        json.dump(publications_by_project, f, indent=2)
    print(f"\n✓ Detailed publication data saved to {detailed_file}")

    # Save PMID list for each project
    pmid_file = f"{output_prefix}_pmids.json"
    pmids_by_project = {
        project_num: extract_pmids(pubs)
        for project_num, pubs in publications_by_project.items()
    }
    with open(pmid_file, 'w') as f:
        json.dump(pmids_by_project, f, indent=2)
    print(f"✓ PMID list saved to {pmid_file}")

    # Save summary statistics
    summary_file = f"{output_prefix}_summary.json"
    with open(summary_file, 'w') as f:
        json.dump(summary, f, indent=2)
    print(f"✓ Summary statistics saved to {summary_file}")

    # Save CSV for easy analysis
    csv_file = f"{output_prefix}_counts.csv"
    with open(csv_file, 'w') as f:
        f.write("project_number,publication_count,pmids\n")
        for project_num, pubs in publications_by_project.items():
            pmids = extract_pmids(pubs)
            pmids_str = ';'.join(pmids)
            f.write(f'"{project_num}",{len(pubs)},"{pmids_str}"\n')
    print(f"✓ CSV export saved to {csv_file}")


def select_missing(projects, existing):
    """The projects whose project_num has no entry yet in `existing`."""
    return [p for p in projects if p.get("project_num") not in existing]


def main():
    """Main execution"""

    ap = argparse.ArgumentParser(description="Fetch publications for saved NIH grants")
    ap.add_argument("input_file", nargs="?", default=str(DATA_DIR / "nih_grants_raw_data.json"))
    ap.add_argument("--only-missing", action="store_true",
                    help="fetch only awards not already in the saved publications file, and merge")
    args = ap.parse_args()
    input_file = args.input_file

    # Outputs are named after the input: <name>_raw_data.json -> <name>_publications_*
    stem = Path(input_file).name
    if stem.endswith("_raw_data.json"):
        stem = stem[: -len("_raw_data.json")]
    else:
        stem = Path(input_file).stem
    output_prefix = str(DATA_DIR / f"{stem}_publications")

    print(f"Loading grant data from {input_file}...")
    try:
        data = load_grant_data(input_file)
        projects = data.get("projects", [])
        print(f"✓ Loaded {len(projects)} projects")
        print(f"  Search: '{data.get('search_text', 'N/A')}'")
        print(f"  Fiscal Year(s): {data.get('fiscal_years', 'N/A')}")
        print()
    except FileNotFoundError:
        print(f"Error: File '{input_file}' not found.")
        print("Run nih_reporter_query.py first to generate grant data.")
        sys.exit(1)

    max_projects = None
    existing = {}
    if args.only_missing:
        detailed = Path(f"{output_prefix}_detailed.json")
        if not detailed.exists():
            print(f"Error: {detailed} not found, so there is nothing to add to. Run without --only-missing first.")
            sys.exit(1)
        with open(detailed) as f:
            existing = json.load(f)
        to_fetch = select_missing(projects, existing)
        print(f"{len(existing):,} awards already have publications saved; fetching {len(to_fetch):,} missing ones")
        print()
    else:
        # Option to test with subset
        print("Options:")
        print("  1. Process all projects")
        print("  2. Process first N projects (for testing)")
        choice = input("\nChoice (1 or 2, default=1): ").strip() or "1"
        if choice == "2":
            max_input = input("How many projects to process? (default=10): ").strip() or "10"
            max_projects = int(max_input)
        to_fetch = projects

    # Fetch publications
    publications_by_project = fetch_publications_for_grants(to_fetch, max_projects)
    if args.only_missing:
        publications_by_project = {**existing, **publications_by_project}

    # Generate and display summary
    summary = generate_summary(
        projects[:max_projects] if max_projects else projects,
        publications_by_project
    )
    print_summary_report(summary, publications_by_project)

    # Save results
    save_results(publications_by_project, summary, output_prefix)

    print()
    print("=" * 80)
    print("Done! You can now analyze the publication data.")
    print("=" * 80)


if __name__ == "__main__":
    main()
