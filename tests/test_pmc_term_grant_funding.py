"""Tests for tools/pmc_term_grant_funding.py (counting logic only)"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from pmc_term_grant_funding import summarize


def test_summarize_counts_funders_admins_and_unknowns():
    links = {"1": ["R01A", "R01B"], "2": ["R01B"], "3": ["R01C", "ZIA1"], "4": ["R01D"]}
    funding = {
        "R01A": {"admin": ["NIMH"], "funders": {"NIMH": 10}},
        "R01B": {"admin": ["NCI"], "funders": {"NCI": 5, "NIA": 5}},   # funded by a counted IC, not administered by one
        "R01C": {"admin": ["NCI"], "funders": {"NCI": 5}},
        # R01D has no funding data; ZIA1 is intramural
    }
    s = summarize(links, funding, ["NIMH", "NIA"])
    assert s["cores"] == 5 and s["known"] == 3 and s["unknown"] == 2 and s["unknown_intramural"] == 1
    assert s["bp"] == 2          # R01A, R01B
    assert s["bp_admin"] == 1    # R01A
    assert s["papers_bp"] == 2   # papers 1 and 2
    assert s["per_ic"]["NIA"] == {"grants": 1, "papers": 2, "ic_funding": 5, "grant_funding": 10}
    assert s["per_ic"]["NIMH"] == {"grants": 1, "papers": 1, "ic_funding": 10, "grant_funding": 10}
    assert s["bp_ic_funding"] == 15 and s["bp_grant_funding"] == 20
