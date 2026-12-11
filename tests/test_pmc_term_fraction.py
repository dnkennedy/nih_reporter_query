"""Tests for tools/pmc_term_fraction.py"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from pmc_term_fraction import compute


def proj(num, cost, admin, fundings=None):
    p = {"project_num": num, "award_amount": cost, "agency_ic_admin": {"abbreviation": admin}}
    if fundings:
        p["agency_ic_fundings"] = [{"abbreviation": k, "total_cost": v} for k, v in fundings.items()]
    return p


def test_basic_fraction_and_funding():
    projects = [proj("5R01MH000001-01", 100, "NIMH"), proj("5R01MH000002-01", 300, "NIMH")]
    pmids = {"5R01MH000001-01": ["1", "2"], "5R01MH000002-01": ["3"]}
    rows, grants, _ = compute(projects, pmids, {"2", "99"})
    r = rows["NIMH"]
    assert (r["grants"], r["hits"]) == (2, 1)
    assert (r["cost"], r["hit_cost"]) == (400, 100)
    assert r["papers"] == {"2"}


def test_awards_on_same_core_project_are_one_grant():
    projects = [proj("5R01MH000001-01", 100, "NIMH"), proj("3R01MH000001-01S1", 50, "NIMH")]
    pmids = {p["project_num"]: ["7"] for p in projects}
    rows, grants, _ = compute(projects, pmids, {"7"})
    assert rows["NIMH"]["grants"] == 1 and rows["NIMH"]["hits"] == 1
    assert rows["NIMH"]["hit_cost"] == 150


def test_multi_funded_grant_dollars_split_counts_per_ic():
    projects = [proj("5R01MH000001-01", 100, "NIMH", {"NIMH": 60, "NIA": 40})]
    rows, grants, _ = compute(projects, {"5R01MH000001-01": ["1"]}, {"1"})
    assert rows["NIMH"]["hits"] == 1 and rows["NIA"]["hits"] == 1
    assert rows["NIMH"]["hit_cost"] == 60 and rows["NIA"]["hit_cost"] == 40
    assert len(grants) == 1


def test_exclusions_are_counted():
    projects = [proj("1ZIAMH002917-17", 10, "NIMH"), proj("5R01NS000002-01", 10, "NINDS"),
                proj("5R01NS000003-01", 0, "NINDS")]
    rows, _, stats = compute(projects, {"5R01NS000003-01": []}, {"1"})
    assert rows == {} and (stats["no_core"], stats["no_pub_data"], stats["no_cost"]) == (1, 1, 1)


def test_integer_pmids_in_term_set_match():
    rows, _, _ = compute([proj("5R01MH000001-01", 10, "NIMH")], {"5R01MH000001-01": ["5"]}, {5})
    assert rows["NIMH"]["hits"] == 1
