"""Tests for fetch_grant_publications.py helpers (no network)"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fetch_grant_publications import derive_core_project_num, select_missing


def test_core_project_number_for_common_activity_codes():
    assert derive_core_project_num("5R00MH127296-04") == "R00MH127296"
    assert derive_core_project_num("1R43NS074540-01") == "R43NS074540"
    assert derive_core_project_num("5T32EB001680-20") == "T32EB001680"


def test_core_project_number_for_other_activity_code_shapes():
    assert derive_core_project_num("5DP1DA058986-02") == "DP1DA058986"
    assert derive_core_project_num("5IK2CX001861-05") == "IK2CX001861"
    assert derive_core_project_num("3RF1NS126102-01S2") == "RF1NS126102"
    assert derive_core_project_num("1UG3MH137656-01") == "UG3MH137656"
    assert derive_core_project_num("5P2CHD0000012-03") == "P2CHD0000012"


def test_intramural_and_unparseable_numbers():
    assert derive_core_project_num("1ZIAMH002917-17") == "ZIAMH002917"
    assert derive_core_project_num("75N95019D00012") is None
    assert derive_core_project_num("") is None and derive_core_project_num(None) is None


def test_select_missing_keeps_only_awards_without_an_entry():
    projects = [{"project_num": "A"}, {"project_num": "B"}, {"project_num": "C"}]
    assert select_missing(projects, {"A": [], "C": [{"pmid": 1}]}) == [{"project_num": "B"}]
