#!/usr/bin/env python3
"""
Reprint the summary table (grants and costs by institute) from a saved query.

Usage:
    python tools/show_summary.py [summary_file]

Default summary file: data/nih_grants_summary.json
(written by nih_reporter_query.py as data/<output_name>_summary.json)

The search text and fiscal years in the header are read from the matching
data/<output_name>_raw_data.json if it exists.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nih_reporter_query import print_summary, DATA_DIR


def main():
    summary_file = Path(sys.argv[1]) if len(sys.argv) > 1 else DATA_DIR / "nih_grants_summary.json"
    try:
        with open(summary_file) as f:
            summary = json.load(f)
    except FileNotFoundError:
        raise SystemExit(f"Not found: {summary_file}\nRun nih_reporter_query.py first.")

    # Pick up query details from the sibling raw-data file, if present
    search_text = fiscal_years = group_by = None
    if summary_file.name.endswith("_summary.json"):
        raw_file = summary_file.with_name(summary_file.name[: -len("_summary.json")] + "_raw_data.json")
        if raw_file.exists():
            with open(raw_file) as f:
                raw = json.load(f)
            search_text = raw.get("search_text")
            fiscal_years = raw.get("fiscal_years")
            group_by = raw.get("group_by")  # absent in files saved before this field was added

    print_summary(summary, search_text, fiscal_years, group_by)
    print(f"\nTo list the individual grants:\n  python tools/list_grants.py {summary_file}")


if __name__ == "__main__":
    main()
