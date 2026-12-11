#!/usr/bin/env python3
"""
Compare manual NIH Reporter export with API results

Usage:
    python compare_results.py <manual_export.csv>

This script helps identify why manual exports might differ from API results.
"""

import sys
import json
import csv
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from collections import defaultdict
from nih_reporter_query import NIHReporterAPI, GrantAnalyzer


def load_manual_csv(filename):
    """Load a manual CSV export from NIH Reporter"""
    grants_by_ic = defaultdict(lambda: {"count": 0, "total": 0})

    with open(filename, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)

        # Try to detect column names (NIH Reporter exports have varying formats)
        headers = reader.fieldnames
        print(f"CSV columns found: {headers}\n")

        for row in reader:
            # Try to find IC column (various possible names)
            ic = None
            for col in ['IC', 'Institute', 'Agency/IC', 'Admin IC']:
                if col in row:
                    ic = row[col]
                    break

            # Try to find cost column
            cost = 0
            for col in ['Award Amount', 'Total Cost', 'FY Total Cost', 'Amount']:
                if col in row:
                    try:
                        cost_str = row[col].replace('$', '').replace(',', '')
                        cost = float(cost_str)
                        break
                    except (ValueError, AttributeError):
                        pass

            if ic:
                grants_by_ic[ic]["count"] += 1
                grants_by_ic[ic]["total"] += cost

    return grants_by_ic


def compare_results(manual_data, api_data):
    """Compare manual export with API results"""
    print("="*80)
    print("COMPARISON: Manual Export vs API Results")
    print("="*80)
    print()

    all_ics = set(manual_data.keys()) | set(api_data.keys())

    print(f"{'Institute':<15} {'Manual':<20} {'API':<20} {'Difference':<20}")
    print("-"*80)

    total_manual = 0
    total_api = 0

    for ic in sorted(all_ics):
        manual_count = manual_data.get(ic, {}).get("count", 0)
        api_count = api_data.get(ic, {}).get("grant_count", 0)

        manual_total = manual_data.get(ic, {}).get("total", 0)
        api_total = api_data.get(ic, {}).get("total_cost", 0)

        total_manual += manual_count
        total_api += api_count

        diff = api_count - manual_count
        diff_str = f"{diff:+d}" if diff != 0 else "="

        print(f"{ic:<15} {manual_count:<8} ${manual_total:>9,.0f}  "
              f"{api_count:<8} ${api_total:>9,.0f}  {diff_str}")

    print("-"*80)
    print(f"{'TOTAL':<15} {total_manual:<20} {total_api:<20} {total_api-total_manual:+d}")
    print()

    # Analysis
    print("Analysis:")
    print(f"  - Total grant difference: {abs(total_api - total_manual)} "
          f"({abs(total_api - total_manual)/total_manual*100:.1f}% difference)")

    manual_only = set(manual_data.keys()) - set(api_data.keys())
    api_only = set(api_data.keys()) - set(manual_data.keys())

    if manual_only:
        print(f"  - Institutes only in manual export: {', '.join(manual_only)}")
    if api_only:
        print(f"  - Institutes only in API results: {', '.join(api_only)}")

    # Check if differences are within expected range
    diff_pct = abs(total_api - total_manual) / total_manual * 100
    if diff_pct < 1:
        print(f"\n✓ Difference is < 1% - likely due to timing (data updates)")
    elif diff_pct < 5:
        print(f"\n⚠ Difference is {diff_pct:.1f}% - worth investigating")
    else:
        print(f"\n✗ Difference is {diff_pct:.1f}% - significant, may indicate an issue")


def main():
    if len(sys.argv) < 2:
        print("Usage: python compare_results.py <manual_export.csv>")
        print("\nThis script compares a manual CSV export from NIH Reporter")
        print("with the API results for the same query.")
        print("\nYou'll be prompted for the search terms and fiscal year.")
        sys.exit(1)

    csv_file = sys.argv[1]

    # Load manual export
    print("Loading manual export...")
    manual_data = load_manual_csv(csv_file)
    print(f"Loaded {sum(d['count'] for d in manual_data.values())} grants "
          f"across {len(manual_data)} institutes\n")

    # Get API results
    search_text = input("Enter search text used in manual export: ")
    fiscal_year = int(input("Enter fiscal year: "))

    print(f"\nQuerying API for '{search_text}' in {fiscal_year}...")
    api = NIHReporterAPI()
    analyzer = GrantAnalyzer()

    projects = api.get_all_grants(search_text, [fiscal_year])
    api_data = analyzer.summarize_by_institute(projects)

    # Compare
    compare_results(manual_data, api_data)


if __name__ == "__main__":
    main()
