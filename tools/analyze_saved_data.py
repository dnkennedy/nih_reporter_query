#!/usr/bin/env python3
"""
Example script showing how to analyze saved NIH Reporter data
without re-querying the API.

This demonstrates various analyses you can perform on the raw data
saved by nih_reporter_query.py
"""

import json
import sys
from collections import defaultdict, Counter
from typing import Dict, List
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR.mkdir(exist_ok=True)


def load_raw_data(filename: str = str(DATA_DIR / "nih_grants_raw_data.json")) -> Dict:
    """Load the raw grant data from JSON file"""
    with open(filename, 'r') as f:
        return json.load(f)


def analyze_by_organization(projects: List[Dict], top_n: int = 10):
    """Analyze grants by organization"""
    org_stats = defaultdict(lambda: {"count": 0, "total_funding": 0})

    for project in projects:
        if "organization" in project and project["organization"]:
            org_name = project["organization"].get("org_name", "Unknown")
            org_stats[org_name]["count"] += 1

            if "award_amount" in project:
                org_stats[org_name]["total_funding"] += (project.get("award_amount") or 0)

    # Sort by funding
    sorted_orgs = sorted(org_stats.items(), key=lambda x: x[1]["total_funding"], reverse=True)

    print(f"\n{'='*80}")
    print(f"TOP {top_n} ORGANIZATIONS BY TOTAL FUNDING")
    print(f"{'='*80}\n")
    print(f"{'Organization':<50} {'Grants':<10} {'Total Funding':<20}")
    print("-" * 80)

    for org, stats in sorted_orgs[:top_n]:
        print(f"{org[:48]:<50} {stats['count']:<10} ${stats['total_funding']:,.2f}")


def analyze_by_state(projects: List[Dict]):
    """Analyze grants by state"""
    state_counts = Counter()
    state_funding = defaultdict(float)

    for project in projects:
        if "organization" in project and project["organization"]:
            state = project["organization"].get("org_state") or "Unknown"
            state_counts[state] += 1
            if "award_amount" in project:
                state_funding[state] += (project.get("award_amount") or 0)

    print(f"\n{'='*80}")
    print("TOP 15 STATES BY GRANT COUNT")
    print(f"{'='*80}\n")
    print(f"{'State':<10} {'Grants':<10} {'Total Funding':<20}")
    print("-" * 80)

    for state, count in state_counts.most_common(15):
        print(f"{state:<10} {count:<10} ${state_funding[state]:,.2f}")


def analyze_by_project_type(projects: List[Dict]):
    """Analyze grants by project type (from project number prefix)"""
    type_counts = Counter()

    for project in projects:
        project_num = project.get("project_num", "")
        if project_num:
            # Extract activity code (e.g., R01, K99, P01)
            parts = project_num.split()
            if parts:
                # Activity code is typically the first part
                activity_code = parts[0] if len(parts[0]) <= 5 else "Other"
                type_counts[activity_code] += 1

    print(f"\n{'='*80}")
    print("GRANTS BY ACTIVITY CODE (PROJECT TYPE)")
    print(f"{'='*80}\n")
    print(f"{'Activity Code':<20} {'Count':<10}")
    print("-" * 80)

    for code, count in type_counts.most_common(20):
        print(f"{code:<20} {count:<10}")


def analyze_funding_distribution(projects: List[Dict]):
    """Analyze distribution of award amounts"""
    amounts = []

    for project in projects:
        if "award_amount" in project and project["award_amount"]:
            amounts.append(project["award_amount"])

    if not amounts:
        print("\nNo award amount data available")
        return

    amounts_sorted = sorted(amounts)
    n = len(amounts_sorted)

    print(f"\n{'='*80}")
    print("FUNDING DISTRIBUTION")
    print(f"{'='*80}\n")
    print(f"Total grants with funding data: {n}")
    print(f"Total funding: ${sum(amounts):,.2f}")
    print(f"Average award: ${sum(amounts)/n:,.2f}")
    print(f"Median award: ${amounts_sorted[n//2]:,.2f}")
    print(f"Min award: ${min(amounts):,.2f}")
    print(f"Max award: ${max(amounts):,.2f}")

    # Quartiles
    q1 = amounts_sorted[n//4]
    q3 = amounts_sorted[3*n//4]
    print(f"25th percentile: ${q1:,.2f}")
    print(f"75th percentile: ${q3:,.2f}")


def search_grants_by_keyword(projects: List[Dict], keyword: str):
    """Search grant titles for a specific keyword"""
    matching = []

    keyword_lower = keyword.lower()

    for project in projects:
        title = project.get("project_title", "").lower()
        if keyword_lower in title:
            matching.append(project)

    print(f"\n{'='*80}")
    print(f"GRANTS CONTAINING '{keyword}' IN TITLE")
    print(f"{'='*80}\n")
    print(f"Found {len(matching)} matching grants\n")

    for project in matching[:20]:  # Show first 20
        title = project.get("project_title", "No title")
        project_num = project.get("project_num", "")
        funding = (project.get("award_amount") or 0)
        org_name = ""
        if "organization" in project and project["organization"]:
            org_name = project["organization"].get("org_name", "")

        print(f"Project: {project_num}")
        print(f"Title: {title}")
        print(f"Organization: {org_name}")
        print(f"Funding: ${funding:,.2f}")
        print("-" * 80)

    if len(matching) > 20:
        print(f"\n... and {len(matching) - 20} more")


def main():
    """Run example analyses"""

    # Load the raw data
    print("Loading raw grant data...")
    data = load_raw_data(sys.argv[1]) if len(sys.argv) > 1 else load_raw_data()

    projects = data["projects"]
    search_text = data.get("search_text", "")
    fiscal_years = data.get("fiscal_years", [])

    print(f"Loaded {len(projects)} projects")
    print(f"Original search: '{search_text}' in fiscal year(s) {fiscal_years}")

    # Run various analyses
    analyze_by_organization(projects, top_n=15)
    analyze_by_state(projects)
    analyze_by_project_type(projects)
    analyze_funding_distribution(projects)

    # Example keyword search within results
    # Uncomment to search for specific keywords in titles
    # search_grants_by_keyword(projects, "fMRI")
    # search_grants_by_keyword(projects, "brain")


if __name__ == "__main__":
    main()
