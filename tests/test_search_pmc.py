"""Tests for search_pmc.py using a fake NCBI backend (no network)."""

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import search_pmc
from search_pmc import collect_pmcids, convert_to_pmids, slug, ESEARCH_MAX


class FakeClient:
    """Pretends to be NCBI: a set of (uid, date) hits, with the 9,999 retrieval cap."""

    def __init__(self, hits):
        self.hits = hits
        self.calls = 0

    def esearch(self, term, retmax=0):
        self.calls += 1
        import re
        a, b = re.findall(r'"(\d{4})/(\d\d)/(\d\d)"', term)
        lo, hi = date(*map(int, a)), date(*map(int, b))
        ids = [u for u, d in self.hits if lo <= d <= hi]
        assert retmax <= ESEARCH_MAX
        return {"count": str(len(ids)), "idlist": [str(i) for i in ids[:retmax]]}

    def idconv(self, ids):
        return [{"pmcid": i, "pmid": int(i[3:]) * 10} if int(i[3:]) % 2 else {"pmcid": i} for i in ids]


def test_small_result_set_needs_no_splitting(monkeypatch):
    c = FakeClient([(i, date(2020, 1, 1)) for i in range(1, 50)])
    assert sorted(map(int, collect_pmcids(c, "x"))) == list(range(1, 50))


def test_large_result_set_is_split_and_complete():
    # 25,000 hits spread over 25 years: well over the 9,999 cap in total
    hits = [(i, date(1996 + i % 25, 1 + i % 12, 1 + i % 28)) for i in range(1, 25001)]
    c = FakeClient(hits)
    got = collect_pmcids(c, "x")
    assert len(got) == 25000 and len(set(got)) == 25000


def test_conversion_handles_articles_without_pmid():
    m = convert_to_pmids(FakeClient([]), ["1", "2", "3"])
    assert m == {"PMC1": "10", "PMC2": None, "PMC3": "30"}


def test_slug():
    assert slug("NITRC") == "nitrc"
    assert slug("brain imaging!") == "brain_imaging"
