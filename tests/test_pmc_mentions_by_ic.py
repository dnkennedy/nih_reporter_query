"""Tests for tools/pmc_mentions_by_ic.py"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from pmc_mentions_by_ic import compute


def rec(pmid, status="ok", mentions=()):
    return {"pmid": pmid, "status": status, "mentions": list(mentions)}


def m(form, section="methods", project=None):
    return {"form": form, "section": section, "project": project}


def test_features_by_ic_and_filtering():
    mentions = {
        "1": rec("1", mentions=[m("url", project="conn")]),
        "2": rec("2", mentions=[m("name", section="introduction")]),
        "3": rec("3", status="no_body"),             # no text, so no mention features
        "4": rec("4", mentions=[m("url", project="bnv")]),
    }
    links = {"1": ["R01A"], "2": ["R01A", "R01B"], "3": ["R01A"], "4": ["R01C"]}
    funding = {"R01A": {"admin": ["NIMH"], "funders": {"NIMH": 1}},
               "R01B": {"admin": ["NIA"], "funders": {"NIA": 1, "NIMH": 1}},
               "R01C": {"admin": ["NIA"], "funders": {"NIA": 1}}}
    per_ic, overall, grants = compute(mentions, links, funding, {"NIMH", "NIA"})
    nimh = per_ic["NIMH"]
    assert (nimh["papers"], nimh["text"], nimh["with_mention"]) == (3, 2, 2)
    assert nimh["pct_url"] == 50.0 and nimh["pct_name"] == 50.0 and nimh["pct_methods"] == 50.0
    assert nimh["top_projects"] == [("conn", 1)]
    assert per_ic["NIA"]["papers"] == 2                 # papers 2 (via R01B) and 4
    assert overall["papers"] == 4 and grants["R01A"]["papers"] == 3

    only_c, _, g = compute(mentions, links, funding, None, core_filter={"R01C"})
    assert set(only_c) == {"NIA"} and only_c["NIA"]["papers"] == 1 and set(g) == {"R01C"}


def test_grants_without_funding_data_are_ignored():
    per_ic, overall, grants = compute({"1": rec("1", mentions=[m("url")])}, {"1": ["ZIA1"]}, {}, None)
    assert per_ic == {} and overall["papers"] == 0 and grants == {}
