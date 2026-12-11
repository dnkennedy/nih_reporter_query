"""Smoke test for tools/build_report.py: the sections build from tiny made-up data and serialise."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from build_report import build_sections, fmt_money


def test_sections_build_from_small_data():
    def proj(num, cost, ic):
        return {"project_num": num, "award_amount": cost, "agency_ic_admin": {"abbreviation": ic},
                "agency_ic_fundings": [{"abbreviation": ic, "total_cost": cost}]}
    raw = {"search_text": "x", "fiscal_years": [2024],
           "projects": [proj(f"5R01MH0000{i:02d}-01", 1_000_000 * i, "NIMH" if i % 2 else "NIA") for i in range(1, 13)]}
    pmids = {p["project_num"]: [str(i * 10 + j) for j in range(i)] for i, p in enumerate(raw["projects"], 1)}
    pmc = {"term": "NITRC", "searched": "2026-01-01", "pmcids": ["PMC1", "PMC2"], "pmids": ["11", "31"]}
    links = {"11": ["R01MH000001"], "31": ["R01MH000003", "R01MH000002"]}
    funding = {c: {"admin": ["NIMH"], "funders": {"NIMH": 100.0}} for c in ("R01MH000001", "R01MH000002", "R01MH000003")}
    mention = {"location": "body", "section": "methods", "section_title": "Methods", "form": "url",
               "url": "http://www.nitrc.org/projects/conn", "project": "conn", "hidden_link": False, "context": "..."}
    recs = [{"pmcid": "PMC1", "pmid": "11", "status": "ok", "n_mentions": 1, "mentions": [mention]},
            {"pmcid": "PMC2", "pmid": "31", "status": "no_body", "n_mentions": 0, "mentions": []}]
    year_data = {"term": "NITRC", "fetched": "2026-01-01", "total": 20, "counts": {"2007": 0, "2008": 2, "2009": 9, "2010": 7}}
    out = build_sections(raw, pmids, pmc, links, funding, recs, year_data)
    for key in ("s1", "s_year", "s2", "s3", "s4", "s5", "kpis"):
        assert key in out
    assert out["s_year"]["counts"] == [0, 2, 9, 7] and "peak of 9 in 2009" in out["s_year"]["take"]
    assert abs(sum(r["cost"] for r in out["s1"]["rows"]) - out["s1"]["total"]) < 1e-6
    assert out["s4"]["projects"][0]["name"] == "conn" and out["s4"]["status"] == {"ok": 1, "no_body": 1}
    json.dumps(out)           # must be serialisable to embed in the page


def test_fmt_money():
    assert fmt_money(2.5e9) == "$2.5B" and fmt_money(4.2e7) == "$42M"
