#!/usr/bin/env python3
"""
NIH Reporter Grant Query Script

This script queries the NIH Reporter API for grants matching specific criteria
(e.g., keywords and fiscal year) and generates a summary of funding by NIH institute.
"""

import requests
import json
from typing import Dict, List, Optional
from collections import defaultdict
import time
import re
import sys
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
DATA_DIR.mkdir(exist_ok=True)


class NIHReporterAPI:
    """Interface to the NIH Reporter API v2"""

    BASE_URL = "https://api.reporter.nih.gov/v2/projects/search"

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        })

    def search_grants(
        self,
        search_text: str,
        fiscal_years: List[int],
        limit: int = 500,
        offset: int = 0
    ) -> Dict:
        """
        Search for grants matching criteria.

        Args:
            search_text: Keywords to search for (e.g., "neuroimaging")
            fiscal_years: List of fiscal years (e.g., [2024])
            limit: Maximum number of results per request (max 500)
            offset: Offset for pagination

        Returns:
            Dictionary containing search results and metadata
        """
        payload = {
            "criteria": {
                "advanced_text_search": {
                    "operator": "and",
                    "search_field": "terms",
                    "search_text": search_text
                },
                "fiscal_years": fiscal_years
            },
            "include_fields": [
                "ProjectTitle",
                "ProjectNum",
                "Organization",
                "FiscalYear",
                "AwardAmount",
                "DirectCostAmt",
                "IndirectCostAmt",
                "AgencyIcAdmin",
                "AgencyIcFundings"
            ],
            "limit": limit,
            "offset": offset
        }

        # Rate limiting: Wait 1 second between requests
        time.sleep(1)

        try:
            response = self.session.post(self.BASE_URL, json=payload)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            print(f"Error querying API: {e}")
            return None

    def get_all_grants(
        self,
        search_text: str,
        fiscal_years: List[int]
    ) -> List[Dict]:
        """
        Retrieve all grants matching criteria, handling pagination.

        Args:
            search_text: Keywords to search for
            fiscal_years: List of fiscal years

        Returns:
            List of all matching projects
        """
        all_projects = []
        offset = 0
        limit = 500

        print(f"Searching for '{search_text}' in fiscal year(s) {fiscal_years}...")

        while True:
            result = self.search_grants(search_text, fiscal_years, limit, offset)

            if not result or "results" not in result:
                break

            projects = result["results"]
            if not projects:
                break

            all_projects.extend(projects)

            total_count = result.get("meta", {}).get("total", 0)
            print(f"Retrieved {len(all_projects)} of {total_count} projects...")

            # Check if we've retrieved all results
            if len(all_projects) >= total_count:
                break

            offset += limit

        print(f"Total projects retrieved: {len(all_projects)}\n")
        return all_projects


class GrantAnalyzer:
    """Analyze and summarize grant data"""

    @staticmethod
    def extract_costs(project: Dict) -> tuple:
        """
        Extract direct and total costs from a project.

        Returns:
            Tuple of (direct_cost, total_cost)
        """
        direct_cost = 0
        total_cost = 0

        # Try to get direct and indirect costs from top-level fields
        if "direct_cost_amt" in project:
            direct_cost = project["direct_cost_amt"] or 0

        if "indirect_cost_amt" in project:
            indirect_cost = project["indirect_cost_amt"] or 0
            if direct_cost > 0 or indirect_cost > 0:
                total_cost = direct_cost + indirect_cost

        # Fallback to award_amount if no direct/indirect costs
        if total_cost == 0 and "award_amount" in project:
            total_cost = project["award_amount"] or 0

        return direct_cost, total_cost

    @staticmethod
    def get_funding_ics(project: Dict) -> List[str]:
        """
        Extract funding IC (Institute/Center) codes from a project.

        Returns:
            List of IC codes (e.g., ['NCI', 'NIMH'])
        """
        ics = []

        # Primary source: agency_ic_fundings (list of funding ICs)
        if "agency_ic_fundings" in project and project["agency_ic_fundings"]:
            for ic in project["agency_ic_fundings"]:
                if isinstance(ic, dict):
                    # Prefer abbreviation (e.g., 'NIA'), fallback to code (e.g., 'AG')
                    abbr = ic.get("abbreviation", "") or ic.get("code", "")
                    if abbr:
                        ics.append(abbr)

        # Fallback to agency_ic_admin if no fundings found
        if not ics and "agency_ic_admin" in project:
            admin = project["agency_ic_admin"]
            if isinstance(admin, dict):
                abbr = admin.get("abbreviation", "") or admin.get("code", "")
                if abbr:
                    ics.append(abbr)

        return ics if ics else ["UNKNOWN"]

    @staticmethod
    def get_administering_ic(project: Dict) -> str:
        """
        Extract administering IC (Institute/Center) code from a project.

        The administering IC is the institute that administratively manages the grant,
        which may differ from the institute(s) that fund it.

        Returns:
            IC code (e.g., 'NIA', 'NIMH')
        """
        # Primary source: agency_ic_admin
        if "agency_ic_admin" in project and project["agency_ic_admin"]:
            admin = project["agency_ic_admin"]
            if isinstance(admin, dict):
                abbr = admin.get("abbreviation", "") or admin.get("code", "")
                if abbr:
                    return abbr

        return "UNKNOWN"

    def summarize_by_institute(self, projects: List[Dict], group_by: str = "funding") -> Dict:
        """
        Generate summary statistics grouped by NIH institute.

        Args:
            projects: List of project dictionaries from API
            group_by: How to group grants - either "funding" or "administering"
                     "funding" - Group by funding IC(s) (default, can be multiple per grant)
                     "administering" - Group by administering IC (single IC per grant)

        Returns:
            Dictionary with institute summaries
        """
        institute_data = defaultdict(lambda: {
            "grant_count": 0,
            "total_direct_cost": 0,
            "total_cost": 0,
            "grants": []
        })

        for project in projects:
            direct_cost, total_cost = self.extract_costs(project)

            project_title = project.get("project_title", "No title")
            project_num = project.get("project_num", "No number")
            org_name = ""
            if "organization" in project and project["organization"]:
                org = project["organization"]
                org_name = org.get("org_name", "")

            grant_info = {
                "project_num": project_num,
                "title": project_title,
                "organization": org_name,
                "direct_cost": direct_cost,
                "total_cost": total_cost
            }

            # Get ICs based on grouping mode
            if group_by == "administering":
                # Single administering IC
                ics = [self.get_administering_ic(project)]
            else:
                # Multiple funding ICs (default)
                ics = self.get_funding_ics(project)

            # Add to each IC
            for ic in ics:
                institute_data[ic]["grant_count"] += 1
                institute_data[ic]["total_direct_cost"] += direct_cost
                institute_data[ic]["total_cost"] += total_cost
                institute_data[ic]["grants"].append(grant_info)

        return dict(institute_data)


def format_currency(amount: float) -> str:
    """Format amount as currency string"""
    return f"${amount:,.2f}"


def print_summary(summary: Dict, search_text: str, fiscal_years: List[int], group_by: str = "funding"):
    """Print formatted summary of grants by institute"""

    print("=" * 80)
    print(f"NIH REPORTER GRANT SUMMARY")
    print(f"Search: '{search_text}'")
    print(f"Fiscal Year(s): {', '.join(map(str, fiscal_years))}")
    print(f"Grouped by: {'Funding IC' if group_by == 'funding' else 'Administering IC'}")
    print("=" * 80)
    print()

    # Sort institutes by total cost (descending)
    sorted_institutes = sorted(
        summary.items(),
        key=lambda x: x[1]["total_cost"],
        reverse=True
    )

    # Print summary table
    print(f"{'Institute':<15} {'Grants':<10} {'Direct Cost':<20} {'Total Cost':<20}")
    print("-" * 80)

    total_grants = 0
    total_direct = 0
    total_overall = 0

    for institute, data in sorted_institutes:
        total_grants += data["grant_count"]
        total_direct += data["total_direct_cost"]
        total_overall += data["total_cost"]

        print(f"{institute:<15} {data['grant_count']:<10} "
              f"{format_currency(data['total_direct_cost']):<20} "
              f"{format_currency(data['total_cost']):<20}")

    print("-" * 80)
    print(f"{'TOTAL':<15} {total_grants:<10} "
          f"{format_currency(total_direct):<20} "
          f"{format_currency(total_overall):<20}")
    print()

    # Detailed grant listings by institute
    print("=" * 80)
    print("DETAILED GRANT LISTINGS BY INSTITUTE")
    print("=" * 80)
    print()

    for institute, data in sorted_institutes:
        print(f"\n{institute} ({data['grant_count']} grants, {format_currency(data['total_cost'])} total)")
        print("-" * 80)

        for grant in data["grants"]:
            print(f"\nProject: {grant['project_num']}")
            print(f"Title: {grant['title']}")
            print(f"Organization: {grant['organization']}")
            print(f"Direct Cost: {format_currency(grant['direct_cost'])}")
            print(f"Total Cost: {format_currency(grant['total_cost'])}")


def save_to_json(summary: Dict, filename: str):
    """Save summary data to JSON file"""
    with open(filename, 'w') as f:
        json.dump(summary, f, indent=2)
    print(f"\nData saved to {filename}")


DEFAULT_QUERY_FILE = Path(__file__).resolve().parent / "queries" / "default.json"


def load_query(path) -> Dict:
    """Load and validate a query definition file (JSON)."""
    with open(path, 'r') as f:
        query = json.load(f)

    missing = [k for k in ("search_text", "fiscal_years") if k not in query]
    if missing:
        raise ValueError(f"{path}: missing required field(s): {', '.join(missing)}")
    if not isinstance(query["fiscal_years"], list) or not query["fiscal_years"]:
        raise ValueError(f"{path}: 'fiscal_years' must be a non-empty list, e.g. [2024]")

    query.setdefault("output_name", "nih_grants")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", str(query["output_name"])):
        raise ValueError(f"{path}: 'output_name' may only contain letters, digits, _ . -")

    query.setdefault("group_by", "funding")
    if query["group_by"] not in ("funding", "administering"):
        raise ValueError(f"{path}: 'group_by' must be 'funding' or 'administering'")
    return query


def main():
    """Main execution function.

    Usage: python nih_reporter_query.py [query_file.json]
    Defaults to queries/default.json.
    """
    query_file = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_QUERY_FILE
    query = load_query(query_file)
    print(f"Using query definition: {query_file}")

    SEARCH_TEXT = query["search_text"]
    FISCAL_YEARS = query["fiscal_years"]
    GROUP_BY = query["group_by"]
    OUTPUT_FILE_SUMMARY = DATA_DIR / f"{query['output_name']}_summary.json"
    OUTPUT_FILE_RAW = DATA_DIR / f"{query['output_name']}_raw_data.json"

    # Initialize API and analyzer
    api = NIHReporterAPI()
    analyzer = GrantAnalyzer()

    # Retrieve grants
    projects = api.get_all_grants(SEARCH_TEXT, FISCAL_YEARS)

    if not projects:
        print("No grants found matching criteria.")
        return

    # Save raw data for future analysis
    print(f"\nSaving raw API data to {OUTPUT_FILE_RAW}...")
    with open(OUTPUT_FILE_RAW, 'w') as f:
        json.dump({
            "search_text": SEARCH_TEXT,
            "fiscal_years": FISCAL_YEARS,
            "total_projects": len(projects),
            "projects": projects
        }, f, indent=2)
    print(f"Raw data saved ({len(projects)} projects)")

    # Analyze and summarize
    summary = analyzer.summarize_by_institute(projects, group_by=GROUP_BY)

    # Display results
    print_summary(summary, SEARCH_TEXT, FISCAL_YEARS, group_by=GROUP_BY)

    # Save summary to file
    save_to_json(summary, OUTPUT_FILE_SUMMARY)


if __name__ == "__main__":
    main()
