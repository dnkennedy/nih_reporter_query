#!/usr/bin/env python3
"""
List the individual grants from a saved query summary.

Usage:
    python tools/list_grants.py [summary_file] [options]

Default summary file: data/nih_grants_summary.json
(written by nih_reporter_query.py as data/<output_name>_summary.json)

Options:
    --ic NIMH [NCI ...]   Only show these institutes/centers
    --sort cost|project   Order grants within each IC (default: cost, highest first)
    --limit N             Show at most N grants per IC
    --compact             One line per grant instead of a block
"""

import argparse
import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def money(amount):
    return f"${(amount or 0):,.2f}"


def main():
    parser = argparse.ArgumentParser(description="List grants from a saved query summary")
    parser.add_argument("summary_file", nargs="?", default=str(DATA_DIR / "nih_grants_summary.json"))
    parser.add_argument("--ic", nargs="+", help="only these institutes/centers (e.g. NIMH NCI)")
    parser.add_argument("--sort", choices=["cost", "project"], default="cost")
    parser.add_argument("--limit", type=int, help="max grants shown per IC")
    parser.add_argument("--compact", action="store_true", help="one line per grant")
    args = parser.parse_args()

    try:
        with open(args.summary_file) as f:
            summary = json.load(f)
    except FileNotFoundError:
        raise SystemExit(f"Not found: {args.summary_file}\nRun nih_reporter_query.py first.")

    wanted = {ic.upper() for ic in args.ic} if args.ic else None
    if wanted:
        unknown = wanted - {ic.upper() for ic in summary}
        if unknown:
            raise SystemExit(f"No such IC in this summary: {', '.join(sorted(unknown))}\n"
                             f"Available: {', '.join(sorted(summary))}")

    institutes = sorted(summary.items(), key=lambda kv: kv[1]["total_cost"], reverse=True)
    for ic, data in institutes:
        if wanted and ic.upper() not in wanted:
            continue
        grants = data["grants"]
        grants = sorted(grants, key=(lambda g: g["total_cost"] or 0) if args.sort == "cost" else (lambda g: g["project_num"]),
                        reverse=(args.sort == "cost"))
        shown = grants[:args.limit] if args.limit else grants

        print(f"\n{ic} ({data['grant_count']} grants, {money(data['total_cost'])} total)")
        print("-" * 80)
        for g in shown:
            if args.compact:
                print(f"{g['project_num']:<18} {money(g['total_cost']):>16}  {(g['title'] or '')[:60]}")
            else:
                print(f"\nProject: {g['project_num']}")
                print(f"Title: {g['title']}")
                print(f"Organization: {g['organization']}")
                print(f"Direct Cost: {money(g['direct_cost'])}")
                print(f"Total Cost: {money(g['total_cost'])}")
        if args.limit and len(grants) > args.limit:
            print(f"\n... {len(grants) - args.limit} more (omit --limit to see all)")


if __name__ == "__main__":
    main()
