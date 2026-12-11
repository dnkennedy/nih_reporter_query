"""Tests for tools/plot_term_by_year.py (no network)"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from plot_term_by_year import year_counts


class FakeClient:
    def __init__(self, per_year):
        self.per_year = per_year
        self.terms = []

    def esearch(self, term, retmax=0):
        self.terms.append(term)
        year = int(re.search(r'"(\d{4})/01/01"', term).group(1))
        return {"count": str(self.per_year.get(year, 0))}


def test_year_counts_queries_each_year_by_publication_date():
    c = FakeClient({2007: 1, 2008: 3})
    assert year_counts(c, "NITRC", 2006, 2008) == {2006: 0, 2007: 1, 2008: 3}
    assert len(c.terms) == 3 and all("[PDAT]" in t and "NITRC" in t for t in c.terms)
