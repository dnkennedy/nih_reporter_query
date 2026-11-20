# Testing Guide for NIH Reporter Query Script

This document explains the testing strategy and how to run tests for `nih_reporter_query.py`.

## Overview

The test suite (`test_nih_reporter_query.py`) includes:

1. **Unit Tests** - Test individual functions and methods with mock data
2. **Integration Tests** - Test against the real NIH Reporter API
3. **Validation Tests** - Validate parsing logic against manually downloaded sample data

## Quick Start

### 1. Install Test Dependencies

```bash
pip install -r requirements.txt
```

This installs both `requests` and `pytest`.

### 2. Run Unit Tests (No Network Required)

```bash
pytest test_nih_reporter_query.py -v
```

Or without pytest installed:
```bash
python -m pytest test_nih_reporter_query.py -v
```

### 3. Run Integration Tests (Requires Network)

```bash
pytest test_nih_reporter_query.py -v -m integration
```

These tests make real API calls to verify the script works with live data.

### 4. Run Validation Against Sample Data

**Option A: Automatic Download**
```bash
# Download sample data
python download_validation_sample.py

# Run validation
python test_nih_reporter_query.py
```

**Option B: Manual Download**
```bash
# Download sample using curl
curl -X POST "https://api.reporter.nih.gov/v2/projects/search" \
  -H "Content-Type: application/json" \
  -d '{"criteria":{"fiscal_years":[2024],"advanced_text_search":{"operator":"and","search_field":"terms","search_text":"neuroimaging"}},"limit":10,"offset":0}' \
  > validation_sample.json

# Run validation
python test_nih_reporter_query.py
```

## Test Coverage

### Unit Tests

| Test Class | Purpose |
|------------|---------|
| `TestNIHReporterAPI` | Tests API client initialization, request construction, error handling |
| `TestGrantAnalyzer` | Tests cost extraction, IC code parsing, summarization logic |
| `TestDataValidation` | Tests edge cases, missing data, empty inputs |

### Key Test Cases

#### Cost Extraction Tests
- ✓ Extract costs from `award_amount` field
- ✓ Extract costs from `cost_summary` (direct + indirect)
- ✓ Handle `None` values in cost fields
- ✓ Handle missing cost data

#### Funding Institute Tests
- ✓ Parse IC codes from `funding_ics` with `nic` field
- ✓ Parse IC codes from `funding_ics` with `code` field
- ✓ Fallback to `agency_ic_admin` when `funding_ics` is empty
- ✓ Return "UNKNOWN" when no IC data exists

#### Summarization Tests
- ✓ Aggregate multiple grants by institute
- ✓ Calculate correct totals (direct cost, total cost, grant count)
- ✓ Handle grants with multiple funding institutes
- ✓ Store detailed grant information in summary

#### API Tests
- ✓ Construct correct API payload
- ✓ Handle network errors gracefully
- ✓ Implement rate limiting
- ✓ Parse API responses correctly

## Running Specific Tests

```bash
# Run only unit tests (exclude integration)
pytest test_nih_reporter_query.py -v -m "not integration"

# Run only tests for GrantAnalyzer
pytest test_nih_reporter_query.py::TestGrantAnalyzer -v

# Run a specific test
pytest test_nih_reporter_query.py::TestGrantAnalyzer::test_extract_costs_from_award_amount -v

# Run with verbose output showing print statements
pytest test_nih_reporter_query.py -v -s
```

## Validation Workflow

The validation process ensures the script correctly parses real API data:

1. **Download Sample Data**
   ```bash
   python download_validation_sample.py
   ```
   This creates `validation_sample.json` with 10 real grants from the API.

2. **Run Validation**
   ```bash
   python test_nih_reporter_query.py
   ```
   This validates that:
   - Each project can be parsed without errors
   - Cost extraction works on real data structures
   - IC code extraction finds the correct institutes
   - Summarization produces accurate totals

3. **Review Results**
   The validation output shows:
   - ✓ for each successfully parsed project
   - Details about extracted costs and ICs
   - Summary statistics for all institutes
   - ✗ for any parsing errors with details

## Expected Test Results

### Unit Tests
All unit tests should pass. Example output:
```
test_nih_reporter_query.py::TestNIHReporterAPI::test_api_initialization PASSED
test_nih_reporter_query.py::TestNIHReporterAPI::test_search_grants_success PASSED
test_nih_reporter_query.py::TestGrantAnalyzer::test_extract_costs_from_award_amount PASSED
...
======================== 15 passed in 0.23s ========================
```

### Integration Tests
Integration tests should pass if:
- Network connection is available
- NIH Reporter API is online and responding
- API structure hasn't changed

If integration tests fail, check:
1. Network connectivity
2. NIH Reporter API status
3. API version changes (the script uses v2)

### Validation Tests
Validation should show output like:
```
================================================================================
VALIDATION AGAINST MANUAL SAMPLE DATA
================================================================================

Validating 10 projects from validation_sample.json
✓ Project 1: Parsed successfully
  - Direct cost: $250,000.00
  - Total cost: $375,000.00
  - ICs: NIMH
✓ Project 2: Parsed successfully
  - Direct cost: $180,000.00
  - Total cost: $270,000.00
  - ICs: NCI
...
✓ Successfully created summary for 5 institutes
  - NIMH: 3 grants, $1,125,000.00
  - NCI: 2 grants, $750,000.00
  ...

================================================================================
✓ ALL VALIDATIONS PASSED
================================================================================
```

## Troubleshooting

### "validation_sample.json not found"
Run `python download_validation_sample.py` first, or manually download sample data using the curl command shown in the error message.

### Integration tests fail with network error
- Check internet connection
- Verify NIH Reporter API is accessible: `curl https://api.reporter.nih.gov/`
- Try running during off-peak hours if rate limited

### Import errors
Make sure you're in the correct directory:
```bash
cd /Users/kennedyd/claude
python -m pytest test_nih_reporter_query.py -v
```

### Tests pass but validation fails
This likely means the API response structure has changed. Compare the fields in `validation_sample.json` with what the code expects. The API documentation is at: https://api.reporter.nih.gov/

## Continuous Testing

For ongoing development, run tests after any changes:

```bash
# Quick check (unit tests only)
pytest test_nih_reporter_query.py -v -m "not integration"

# Full check (includes real API)
pytest test_nih_reporter_query.py -v

# Validation against real data
python download_validation_sample.py && python test_nih_reporter_query.py
```

## Adding New Tests

When adding features to `nih_reporter_query.py`, add corresponding tests:

1. Add unit tests to test the logic with mock data
2. Add integration tests if the feature requires API interaction
3. Update validation to check the feature works with real API responses

Example:
```python
def test_new_feature(self):
    """Test description"""
    # Arrange
    analyzer = GrantAnalyzer()
    test_data = {...}

    # Act
    result = analyzer.new_method(test_data)

    # Assert
    assert result == expected_value
```
