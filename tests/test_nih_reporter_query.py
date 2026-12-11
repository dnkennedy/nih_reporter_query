#!/usr/bin/env python3
"""
Unit tests for nih_reporter_query.py

Run from the project root with: pytest -v
"""

import sys
import pytest
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DATA_DIR = ROOT / "data"
from unittest.mock import Mock, patch, mock_open
from nih_reporter_query import NIHReporterAPI, GrantAnalyzer


class TestNIHReporterAPI:
    """Tests for NIHReporterAPI class"""

    def test_api_initialization(self):
        """Test API client initializes correctly"""
        api = NIHReporterAPI()
        assert api.BASE_URL == "https://api.reporter.nih.gov/v2/projects/search"
        assert api.session.headers['Content-Type'] == 'application/json'
        assert api.session.headers['Accept'] == 'application/json'

    @patch('nih_reporter_query.requests.Session')
    @patch('nih_reporter_query.time.sleep')
    def test_search_grants_success(self, mock_sleep, mock_session):
        """Test successful grant search"""
        # Setup mock response
        mock_response = Mock()
        mock_response.json.return_value = {
            "results": [{"project_num": "R01CA123456"}],
            "meta": {"total": 1}
        }
        mock_response.raise_for_status = Mock()

        mock_session_instance = Mock()
        mock_session_instance.post.return_value = mock_response
        mock_session.return_value = mock_session_instance

        api = NIHReporterAPI()
        api.session = mock_session_instance

        result = api.search_grants("cancer", [2024], limit=500, offset=0)

        assert result is not None
        assert "results" in result
        assert len(result["results"]) == 1
        assert mock_sleep.called  # Rate limiting

    @patch('nih_reporter_query.requests.Session')
    @patch('nih_reporter_query.time.sleep')
    def test_search_grants_handles_error(self, mock_sleep, mock_session):
        """Test API handles errors gracefully"""
        import requests

        mock_session_instance = Mock()
        mock_session_instance.post.side_effect = requests.exceptions.RequestException("Network error")

        api = NIHReporterAPI()
        api.session = mock_session_instance

        result = api.search_grants("cancer", [2024])

        assert result is None

    def test_search_grants_constructs_correct_payload(self):
        """Test that search constructs correct API payload"""
        api = NIHReporterAPI()

        with patch.object(api.session, 'post') as mock_post:
            mock_post.return_value.json.return_value = {"results": [], "meta": {"total": 0}}
            mock_post.return_value.raise_for_status = Mock()

            with patch('nih_reporter_query.time.sleep'):
                api.search_grants("neuroimaging", [2024], limit=100, offset=50)

            call_args = mock_post.call_args
            payload = call_args[1]['json']

            assert payload["criteria"]["advanced_text_search"]["search_text"] == "neuroimaging"
            assert payload["criteria"]["fiscal_years"] == [2024]
            assert payload["limit"] == 100
            assert payload["offset"] == 50


class TestGrantAnalyzer:
    """Tests for GrantAnalyzer class"""

    def test_extract_costs_from_award_amount(self):
        """Test cost extraction when only award_amount is present"""
        analyzer = GrantAnalyzer()
        project = {
            "award_amount": 500000
        }

        direct_cost, total_cost = analyzer.extract_costs(project)

        assert total_cost == 500000
        assert direct_cost == 0

    def test_extract_costs_from_direct_indirect(self):
        """Test cost extraction from direct and indirect cost fields"""
        analyzer = GrantAnalyzer()
        project = {
            "direct_cost_amt": 300000,
            "indirect_cost_amt": 150000
        }

        direct_cost, total_cost = analyzer.extract_costs(project)

        assert direct_cost == 300000
        assert total_cost == 450000

    def test_extract_costs_handles_none_values(self):
        """Test cost extraction handles None values"""
        analyzer = GrantAnalyzer()
        project = {
            "direct_cost_amt": None,
            "indirect_cost_amt": 150000
        }

        direct_cost, total_cost = analyzer.extract_costs(project)

        assert direct_cost == 0
        assert total_cost == 150000

    def test_extract_costs_empty_project(self):
        """Test cost extraction with empty project"""
        analyzer = GrantAnalyzer()
        project = {}

        direct_cost, total_cost = analyzer.extract_costs(project)

        assert direct_cost == 0
        assert total_cost == 0

    def test_get_funding_ics_from_dict(self):
        """Test extracting IC codes from agency_ic_fundings"""
        analyzer = GrantAnalyzer()
        project = {
            "agency_ic_fundings": [
                {"abbreviation": "NCI", "code": "CA"},
                {"abbreviation": "NIMH", "code": "MH"}
            ]
        }

        ics = analyzer.get_funding_ics(project)

        assert "NCI" in ics
        assert "NIMH" in ics
        assert len(ics) == 2

    def test_get_funding_ics_from_code_field(self):
        """Test extracting IC codes from code field when abbreviation missing"""
        analyzer = GrantAnalyzer()
        project = {
            "agency_ic_fundings": [
                {"code": "NS"},
                {"code": "DA"}
            ]
        }

        ics = analyzer.get_funding_ics(project)

        assert "NS" in ics
        assert "DA" in ics

    def test_get_funding_ics_fallback_to_agency(self):
        """Test fallback to agency_ic_admin when agency_ic_fundings is empty"""
        analyzer = GrantAnalyzer()
        project = {
            "agency_ic_admin": {
                "abbreviation": "NIA",
                "code": "AG"
            }
        }

        ics = analyzer.get_funding_ics(project)

        assert "NIA" in ics

    def test_get_funding_ics_returns_unknown_when_missing(self):
        """Test returns UNKNOWN when no IC data found"""
        analyzer = GrantAnalyzer()
        project = {}

        ics = analyzer.get_funding_ics(project)

        assert ics == ["UNKNOWN"]

    def test_summarize_by_institute(self):
        """Test summarizing multiple grants by institute"""
        analyzer = GrantAnalyzer()
        projects = [
            {
                "project_num": "R01CA111111",
                "project_title": "Cancer Research",
                "organization": {"org_name": "University A"},
                "award_amount": 500000,
                "agency_ic_fundings": [{"abbreviation": "NCI"}]
            },
            {
                "project_num": "R01CA222222",
                "project_title": "More Cancer Research",
                "organization": {"org_name": "University B"},
                "award_amount": 300000,
                "agency_ic_fundings": [{"abbreviation": "NCI"}]
            },
            {
                "project_num": "R01MH111111",
                "project_title": "Mental Health Study",
                "organization": {"org_name": "University C"},
                "direct_cost_amt": 400000,
                "indirect_cost_amt": 200000,
                "agency_ic_fundings": [{"abbreviation": "NIMH"}]
            }
        ]

        summary = analyzer.summarize_by_institute(projects)

        # Check NCI summary
        assert "NCI" in summary
        assert summary["NCI"]["grant_count"] == 2
        assert summary["NCI"]["total_cost"] == 800000

        # Check NIMH summary
        assert "NIMH" in summary
        assert summary["NIMH"]["grant_count"] == 1
        assert summary["NIMH"]["total_direct_cost"] == 400000
        assert summary["NIMH"]["total_cost"] == 600000

        # Check grant details are stored
        assert len(summary["NCI"]["grants"]) == 2
        assert summary["NCI"]["grants"][0]["project_num"] == "R01CA111111"

    def test_summarize_handles_multiple_funding_ics(self):
        """Test that grants with multiple ICs are counted for each IC"""
        analyzer = GrantAnalyzer()
        projects = [
            {
                "project_num": "U01CA111111",
                "project_title": "Multi-institute study",
                "organization": {"org_name": "University"},
                "award_amount": 1000000,
                "agency_ic_fundings": [{"abbreviation": "NCI"}, {"abbreviation": "NIMH"}]
            }
        ]

        summary = analyzer.summarize_by_institute(projects)

        # Should appear in both institutes
        assert summary["NCI"]["grant_count"] == 1
        assert summary["NIMH"]["grant_count"] == 1
        assert summary["NCI"]["total_cost"] == 1000000
        assert summary["NIMH"]["total_cost"] == 1000000


class TestIntegrationWithRealAPI:
    """Integration tests with real API (requires network)"""

    @pytest.mark.integration
    def test_real_api_search_small_query(self):
        """Test a small real API query to validate connectivity and parsing"""
        api = NIHReporterAPI()

        # Search for a very specific, small result set
        # Using a unique project number pattern that should return few results
        result = api.search_grants(
            search_text="crispr cas9",
            fiscal_years=[2024],
            limit=5,
            offset=0
        )

        # Basic validation
        assert result is not None
        assert "results" in result
        assert isinstance(result["results"], list)

        # If we got results, validate structure
        if len(result["results"]) > 0:
            project = result["results"][0]
            # Check for expected fields
            assert "project_num" in project or "appl_id" in project
            print(f"\nSample project keys: {list(project.keys())}")

    @pytest.mark.integration
    def test_real_api_end_to_end(self):
        """Test complete workflow with real API"""
        api = NIHReporterAPI()
        analyzer = GrantAnalyzer()

        # Get a small number of grants
        projects = api.get_all_grants("alzheimer disease", [2024])

        if projects:
            assert len(projects) > 0

            # Test analysis
            summary = analyzer.summarize_by_institute(projects)

            assert len(summary) > 0

            # Validate summary structure
            for ic, data in summary.items():
                assert "grant_count" in data
                assert "total_direct_cost" in data
                assert "total_cost" in data
                assert "grants" in data
                assert data["grant_count"] == len(data["grants"])

            print(f"\nFound {len(projects)} grants across {len(summary)} institutes")


class TestDataValidation:
    """Tests for data validation and edge cases"""

    def test_format_currency(self):
        """Test currency formatting"""
        from nih_reporter_query import format_currency

        assert format_currency(1000000) == "$1,000,000.00"
        assert format_currency(0) == "$0.00"
        assert format_currency(123.45) == "$123.45"

    def test_analyzer_handles_missing_organization(self):
        """Test that analyzer handles missing organization gracefully"""
        analyzer = GrantAnalyzer()
        projects = [
            {
                "project_num": "R01CA111111",
                "project_title": "Test",
                "award_amount": 100000,
                "agency_ic_fundings": [{"abbreviation": "NCI"}]
                # No organization field
            }
        ]

        summary = analyzer.summarize_by_institute(projects)

        assert "NCI" in summary
        assert summary["NCI"]["grants"][0]["organization"] == ""

    def test_analyzer_handles_empty_project_list(self):
        """Test analyzer with empty project list"""
        analyzer = GrantAnalyzer()
        projects = []

        summary = analyzer.summarize_by_institute(projects)

        assert summary == {}


def run_validation_against_saved_data():
    """
    Validation function to run against manually downloaded sample data.

    To use this:
    1. Manually query the NIH Reporter API and save response to 'validation_sample.json'
    2. Run: python test_nih_reporter_query.py
    """
    try:
        with open(DATA_DIR / 'validation_sample.json', 'r') as f:
            data = json.load(f)

        if "results" not in data:
            print("Error: validation_sample.json doesn't contain 'results' key")
            return False

        projects = data["results"]
        analyzer = GrantAnalyzer()

        print(f"\n{'='*80}")
        print("VALIDATION AGAINST MANUAL SAMPLE DATA")
        print(f"{'='*80}\n")
        print(f"Validating {len(projects)} projects from validation_sample.json")

        # Test each project can be parsed
        errors = []
        for i, project in enumerate(projects):
            try:
                # Test cost extraction
                direct, total = analyzer.extract_costs(project)

                # Test IC extraction
                ics = analyzer.get_funding_ics(project)

                print(f"✓ Project {i+1}: Parsed successfully")
                print(f"  - Direct cost: ${direct:,.2f}")
                print(f"  - Total cost: ${total:,.2f}")
                print(f"  - ICs: {', '.join(ics)}")

            except Exception as e:
                errors.append(f"Project {i+1}: {str(e)}")
                print(f"✗ Project {i+1}: ERROR - {str(e)}")

        # Test full summarization
        try:
            summary = analyzer.summarize_by_institute(projects)
            print(f"\n✓ Successfully created summary for {len(summary)} institutes")

            for ic, data in summary.items():
                print(f"  - {ic}: {data['grant_count']} grants, ${data['total_cost']:,.2f}")

        except Exception as e:
            errors.append(f"Summarization failed: {str(e)}")
            print(f"\n✗ Summarization failed: {str(e)}")

        if errors:
            print(f"\n{'='*80}")
            print(f"VALIDATION FAILED with {len(errors)} errors:")
            for error in errors:
                print(f"  - {error}")
            return False
        else:
            print(f"\n{'='*80}")
            print("✓ ALL VALIDATIONS PASSED")
            print(f"{'='*80}")
            return True

    except FileNotFoundError:
        print("validation_sample.json not found. See instructions in test file.")
        return None


class TestLoadQuery:
    """Tests for the query definition file loader"""

    def _write(self, tmp_path, content):
        f = tmp_path / "q.json"
        f.write_text(json.dumps(content))
        return f

    def test_valid_query_with_default_group_by(self, tmp_path):
        from nih_reporter_query import load_query
        q = load_query(self._write(tmp_path, {"search_text": "x", "fiscal_years": [2024]}))
        assert q["group_by"] == "funding"

    def test_missing_field_raises(self, tmp_path):
        from nih_reporter_query import load_query
        with pytest.raises(ValueError, match="fiscal_years"):
            load_query(self._write(tmp_path, {"search_text": "x"}))

    def test_invalid_group_by_raises(self, tmp_path):
        from nih_reporter_query import load_query
        with pytest.raises(ValueError, match="group_by"):
            load_query(self._write(tmp_path, {"search_text": "x", "fiscal_years": [2024], "group_by": "bad"}))

    def test_output_name_default_and_validation(self, tmp_path):
        from nih_reporter_query import load_query
        base = {"search_text": "x", "fiscal_years": [2024]}
        assert load_query(self._write(tmp_path, base))["output_name"] == "nih_grants"
        with pytest.raises(ValueError, match="output_name"):
            load_query(self._write(tmp_path, {**base, "output_name": "../evil"}))

    def test_default_query_file_is_valid(self):
        from nih_reporter_query import load_query, DEFAULT_QUERY_FILE
        load_query(DEFAULT_QUERY_FILE)


if __name__ == "__main__":
    # If run directly, try validation against saved sample
    result = run_validation_against_saved_data()

    if result is None:
        print("\nTo create validation sample, run:")
        print('curl -X POST "https://api.reporter.nih.gov/v2/projects/search" \\')
        print('  -H "Content-Type: application/json" \\')
        print('  -d \'{"criteria":{"fiscal_years":[2024],"advanced_text_search":{"operator":"and","search_field":"terms","search_text":"neuroimaging"}},"limit":10,"offset":0}\' \\')
        print('  > validation_sample.json')
        print("\nOr run pytest: pytest test_nih_reporter_query.py -v")
