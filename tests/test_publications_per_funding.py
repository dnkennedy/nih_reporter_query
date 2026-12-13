"""Tests for tools/publications_per_funding.py"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from publications_per_funding import compute, rate


def proj(num, cost, admin, fundings=None):
    p = {"project_num": num, "award_amount": cost, "agency_ic_admin": {"abbreviation": admin}}
    if fundings:
        p["agency_ic_fundings"] = [{"abbreviation": k, "total_cost": v} for k, v in fundings.items()]
    return p


def test_administering_basic():
    projects = [proj("5R01MH000001-01", 50_000_000, "NIMH"), proj("5R01NS000002-01", 50_000_000, "NINDS")]
    pmids = {"5R01MH000001-01": ["1", "2", "3", "4"], "5R01NS000002-01": ["5"]}
    rows, stats = compute(projects, pmids, "administering")
    assert rows["NIMH"]["pubs"] == 4 and rows["NINDS"]["pubs"] == 1
    assert rate(rows["NIMH"], 100_000_000) == pytest.approx(8.0)


def test_two_awards_on_one_core_project_count_pubs_once():
    projects = [proj("5R01MH000001-01", 1_000_000, "NIMH"), proj("3R01MH000001-01S1", 500_000, "NIMH")]
    pmids = {p["project_num"]: ["1", "2"] for p in projects}
    rows, _ = compute(projects, pmids, "administering")
    assert rows["NIMH"]["pubs"] == 2
    assert rows["NIMH"]["cost"] == 1_500_000
    assert rows["NIMH"]["grants"] == 2


def test_funding_mode_splits_dollars_and_pubs_without_double_counting():
    projects = [proj("5R01MH000001-01", 100, "NIMH", {"NIMH": 75, "NIA": 25})]
    rows, _ = compute(projects, {"5R01MH000001-01": ["1", "2", "3", "4"]}, "funding")
    assert rows["NIMH"]["cost"] == 75 and rows["NIA"]["cost"] == 25
    assert rows["NIMH"]["pubs"] == pytest.approx(3) and rows["NIA"]["pubs"] == pytest.approx(1)
    assert sum(r["pubs"] for r in rows.values()) == pytest.approx(4)


def test_grants_without_publication_data_are_excluded_from_dollars_too():
    projects = [
        proj("5R01MH000001-01", 100, "NIMH"),
        proj("75N95019D00012", 999, "NIMH"),      # contract: no derivable core project number
        proj("5R01NS000002-01", 200, "NINDS"),     # not in the publications file
    ]
    rows, stats = compute(projects, {"5R01MH000001-01": ["1"]}, "administering")
    assert rows["NIMH"]["cost"] == 100 and "NINDS" not in rows
    assert stats["no_core"] == 1 and stats["no_pub_data"] == 1
    assert stats["excluded_cost"] == 999 + 200


def test_grant_with_no_publications_counts_as_zero():
    rows, _ = compute([proj("5R01MH000001-01", 100, "NIMH")], {"5R01MH000001-01": []}, "administering")
    assert rows["NIMH"]["pubs"] == 0 and rows["NIMH"]["cost"] == 100


def test_default_is_funding():
    projects = [proj("5R01MH000001-01", 100, "NIMH", {"NIMH": 50, "NIA": 50})]
    rows, _ = compute(projects, {"5R01MH000001-01": ["1", "2"]})
    assert set(rows) == {"NIMH", "NIA"}
