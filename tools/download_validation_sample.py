#!/usr/bin/env python3
"""
Helper script to download a small sample of data from NIH Reporter API
for validation testing.

This downloads a small sample (10 grants) that can be used to validate
the parsing and analysis logic in test_nih_reporter_query.py
"""

import requests
import json
import sys
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR.mkdir(exist_ok=True)


def download_sample(output_file=str(DATA_DIR / "validation_sample.json")):
    """Download a small sample from NIH Reporter API"""

    url = "https://api.reporter.nih.gov/v2/projects/search"

    payload = {
        "criteria": {
            "fiscal_years": [2024],
            "advanced_text_search": {
                "operator": "and",
                "search_field": "terms",
                "search_text": "neuroimaging"
            }
        },
        "include_fields": [
            "ProjectTitle",
            "ProjectNum",
            "Organization",
            "FiscalYear",
            "AwardAmount",
            "CostSummary",
            "Agency",
            "FundingICs"
        ],
        "limit": 10,
        "offset": 0
    }

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    print(f"Downloading validation sample from NIH Reporter API...")
    print(f"Query: 'neuroimaging' in fiscal year 2024 (limit 10)")

    try:
        response = requests.post(url, json=payload, headers=headers)
        response.raise_for_status()

        data = response.json()

        # Save to file
        with open(output_file, 'w') as f:
            json.dump(data, f, indent=2)

        result_count = len(data.get("results", []))
        total_available = data.get("meta", {}).get("total", 0)

        print(f"\n✓ Successfully downloaded {result_count} sample grants")
        print(f"  (Total available: {total_available})")
        print(f"  Saved to: {output_file}")

        # Show sample of what was downloaded
        if result_count > 0:
            print(f"\nSample project fields from first result:")
            first_project = data["results"][0]
            for key in sorted(first_project.keys())[:10]:
                print(f"  - {key}")
            if len(first_project.keys()) > 10:
                print(f"  ... and {len(first_project.keys()) - 10} more fields")

        print(f"\nYou can now run validation tests:")
        print(f"  python tests/test_nih_reporter_query.py")
        print(f"  or")
        print(f"  pytest test_nih_reporter_query.py -v")

        return True

    except requests.exceptions.RequestException as e:
        print(f"\n✗ Error downloading sample: {e}")
        return False


if __name__ == "__main__":
    output_file = sys.argv[1] if len(sys.argv) > 1 else str(DATA_DIR / "validation_sample.json")
    success = download_sample(output_file)
    sys.exit(0 if success else 1)
