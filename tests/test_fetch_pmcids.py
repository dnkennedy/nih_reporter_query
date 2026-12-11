"""Tests for fetch_pmcids.py (network mocked)"""

import sys
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fetch_pmcids import NCBIEUtils


def test_fetch_pmcids_batch_uses_current_endpoint_and_matches_string_pmids():
    resp = Mock()
    resp.raise_for_status.return_value = None
    # The API returns PMIDs as integers and omits pmcid for non-PMC articles
    resp.json.return_value = {"records": [
        {"pmid": 21151592, "pmcid": "PMC3000000"},
        {"pmid": 111, "requested-id": "111"},
    ]}
    with patch("fetch_pmcids.requests.get", return_value=resp) as get, patch("fetch_pmcids.time.sleep"):
        result = NCBIEUtils().fetch_pmcids_batch(["21151592", "111"])
    assert result == {"21151592": "PMC3000000"}
    assert get.call_args[0][0].startswith("https://pmc.ncbi.nlm.nih.gov/tools/idconv/")
