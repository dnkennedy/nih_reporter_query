#!/usr/bin/env python3
"""
Fetch PMCIDs for PMIDs using NCBI E-utilities API

This script takes PMIDs from the grant publications data and fetches
corresponding PMCIDs (PubMed Central IDs) for open-access full-text articles.

Usage:
    python fetch_pmcids.py [pmids_file]

Default input: data/nih_grants_publications_pmids.json
"""

import requests
import json
import time
import sys
from typing import List, Dict
from xml.etree import ElementTree as ET
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
DATA_DIR.mkdir(exist_ok=True)


class NCBIEUtils:
    """Interface to NCBI E-utilities API"""

    # PMC ID Converter (the old eutils/pmc/id_converter path no longer exists)
    IDCONV_URL = "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"

    def __init__(self, email: str = "user@example.com", tool: str = "nih_grant_analyzer"):
        """
        Initialize NCBI E-utilities client.

        Args:
            email: Your email (required by NCBI for tracking)
            tool: Tool name for NCBI tracking
        """
        self.email = email
        self.tool = tool

    def fetch_pmcids_batch(self, pmids: List[str], batch_size: int = 200) -> Dict[str, str]:
        """
        Fetch PMCIDs for a list of PMIDs in batches.

        Args:
            pmids: List of PMIDs
            batch_size: Number of PMIDs per request (max 200 for ID converter)

        Returns:
            Dictionary mapping PMID -> PMCID (only for articles with PMCIDs)
        """
        pmid_to_pmcid = {}

        # Process in batches
        for i in range(0, len(pmids), batch_size):
            batch = pmids[i:i + batch_size]

            # Rate limiting: NCBI allows 3 requests/second without API key
            time.sleep(0.34)  # ~3 requests per second

            try:
                # Use ID converter API
                url = self.IDCONV_URL
                params = {
                    'ids': ','.join(batch),
                    'format': 'json',
                    'tool': self.tool,
                    'email': self.email
                }

                response = requests.get(url, params=params, timeout=30)
                response.raise_for_status()

                data = response.json()

                # Parse results
                records = data.get('records', [])
                for record in records:
                    pmid = str(record.get('pmid') or '')  # the API returns PMIDs as integers
                    pmcid = record.get('pmcid')

                    if pmid and pmcid:
                        pmid_to_pmcid[pmid] = pmcid

                print(f"Processed {min(i + batch_size, len(pmids))}/{len(pmids)} PMIDs...")

            except requests.exceptions.RequestException as e:
                print(f"Error fetching batch {i//batch_size + 1}: {e}")
                continue

        return pmid_to_pmcid


def load_pmids_from_file(filename: str) -> Dict[str, List[str]]:
    """Load PMIDs by project from JSON file"""
    with open(filename, 'r') as f:
        return json.load(f)


def enrich_with_pmcids(
    pmids_by_project: Dict[str, List[str]],
    email: str = "user@example.com"
) -> Dict[str, Dict[str, str]]:
    """
    Fetch PMCIDs for all PMIDs and organize by project.

    Args:
        pmids_by_project: Dict mapping project_num -> list of PMIDs
        email: Your email for NCBI tracking

    Returns:
        Dict mapping project_num -> dict mapping PMID -> PMCID
    """
    # Collect all unique PMIDs
    all_pmids = set()
    for pmids in pmids_by_project.values():
        all_pmids.update(pmids)

    print(f"Found {len(all_pmids)} unique PMIDs across all projects")
    print("Fetching PMCIDs from NCBI...")
    print("(Rate limited to ~3 requests/second)")
    print()

    # Fetch PMCIDs
    ncbi = NCBIEUtils(email=email)
    pmid_to_pmcid = ncbi.fetch_pmcids_batch(list(all_pmids))

    print()
    print(f"✓ Found PMCIDs for {len(pmid_to_pmcid)}/{len(all_pmids)} PMIDs")
    print(f"  ({len(pmid_to_pmcid)/len(all_pmids)*100:.1f}% have open-access full text)")
    print()

    # Organize by project
    pmcids_by_project = {}
    for project_num, pmids in pmids_by_project.items():
        project_pmcids = {}
        for pmid in pmids:
            if pmid in pmid_to_pmcid:
                project_pmcids[pmid] = pmid_to_pmcid[pmid]

        if project_pmcids:
            pmcids_by_project[project_num] = project_pmcids

    return pmcids_by_project


def print_summary(
    pmids_by_project: Dict[str, List[str]],
    pmcids_by_project: Dict[str, Dict[str, str]]
):
    """Print summary statistics"""
    total_projects = len(pmids_by_project)
    projects_with_pmcids = len(pmcids_by_project)
    total_pmids = sum(len(pmids) for pmids in pmids_by_project.values())
    total_pmcids = sum(len(pmcids) for pmcids in pmcids_by_project.values())

    print("=" * 80)
    print("PMCID ENRICHMENT SUMMARY")
    print("=" * 80)
    print()
    print(f"Total projects: {total_projects}")
    print(f"Projects with PMCIDs: {projects_with_pmcids}")
    print(f"Total PMIDs: {total_pmids}")
    print(f"Total PMCIDs found: {total_pmcids} ({total_pmcids/total_pmids*100:.1f}%)")
    print()

    # Top 10 by PMCID count
    projects_sorted = sorted(
        pmcids_by_project.items(),
        key=lambda x: len(x[1]),
        reverse=True
    )

    print("TOP 10 PROJECTS BY PMCID COUNT (open-access articles)")
    print("-" * 80)
    print(f"{'Project Number':<25} {'PMCIDs':<10} {'Total PMIDs':<15}")
    print("-" * 80)

    for project_num, pmcids in projects_sorted[:10]:
        total = len(pmids_by_project.get(project_num, []))
        print(f"{project_num:<25} {len(pmcids):<10} {total:<15}")


def save_results(pmcids_by_project: Dict[str, Dict[str, str]], output_file: str):
    """Save PMCID mapping to file"""
    with open(output_file, 'w') as f:
        json.dump(pmcids_by_project, f, indent=2)

    print()
    print(f"✓ PMCID data saved to {output_file}")

    # Also save a combined list
    combined_file = output_file.replace('.json', '_list.txt')
    with open(combined_file, 'w') as f:
        for project_num, pmcids in pmcids_by_project.items():
            f.write(f"# {project_num}\n")
            for pmid, pmcid in pmcids.items():
                f.write(f"{pmid}\t{pmcid}\n")
            f.write("\n")

    print(f"✓ PMCID list saved to {combined_file}")


def main():
    """Main execution"""

    input_file = sys.argv[1] if len(sys.argv) > 1 else str(DATA_DIR / "nih_grants_publications_pmids.json")

    print(f"Loading PMIDs from {input_file}...")
    try:
        pmids_by_project = load_pmids_from_file(input_file)
        print(f"✓ Loaded PMIDs for {len(pmids_by_project)} projects")
        print()
    except FileNotFoundError:
        print(f"Error: File '{input_file}' not found.")
        print("Run fetch_grant_publications.py first to generate PMID data.")
        sys.exit(1)

    # Get user email for NCBI (optional but recommended)
    print("NCBI requests an email address for tracking (not required but recommended)")
    email = input("Your email (press Enter to skip): ").strip() or "user@example.com"
    print()

    # Fetch PMCIDs
    pmcids_by_project = enrich_with_pmcids(pmids_by_project, email)

    # Print summary
    print_summary(pmids_by_project, pmcids_by_project)

    # Save results
    # <name>_publications_pmids.json -> <name>_publications_pmcids.json
    in_name = Path(input_file).name
    if in_name.endswith("_pmids.json"):
        out_name = in_name[: -len("_pmids.json")] + "_pmcids.json"
    else:
        out_name = Path(input_file).stem + "_pmcids.json"
    output_file = str(DATA_DIR / out_name)
    save_results(pmcids_by_project, output_file)

    print()
    print("=" * 80)
    print("Done! PMCIDs are now available for open-access articles.")
    print("=" * 80)


if __name__ == "__main__":
    main()
