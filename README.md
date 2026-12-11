# NIH Reporter Grant Query Tool

A Python script to query the NIH Reporter API and analyze grant funding by institute.

## Features

- Search for grants by keyword and fiscal year
- Retrieve comprehensive grant data including costs and funding institutes
- Generate summaries grouped by NIH Institute/Center (IC)
- Export results to JSON format
- Handle pagination automatically for large result sets
- Rate limiting to respect API guidelines

## Project Layout

```
queries/                    Query definition files (search text, years, grouping, output name)
nih_reporter_query.py       Step 1: query NIH Reporter for grants  -> data/nih_grants_*.json
fetch_grant_publications.py Step 2: fetch publications/PMIDs        -> data/nih_grants_publications_*
fetch_pmcids.py             Step 3: map PMIDs to PMCIDs (optional)  -> data/nih_grants_publications_pmcids*
search_pmc.py               Separate: PMC full-text search for a term -> data/pmc_<name>.json
fetch_pmc_mentions.py       Full-text mentions of that term, with context -> data/pmc_<name>_mentions.jsonl
tools/                      Optional helpers (analyze_saved_data.py, compare_results.py,
                            download_validation_sample.py,
                            list_grants.py, show_summary.py,
                            publications_per_funding.py, pmc_term_fraction.py,
                            pmc_term_grant_funding.py,
                            plot_term_grant_funding.py, pmc_mentions_by_ic.py,
                            build_report.py [+ report_template.html, year_chart.js],
                            plot_term_by_year.py)
tests/                      Test suite and TESTING.md
data/                       All generated output (git-ignored)
```

Add a query file for each search you run, and commit it so the query is reproducible. Run the three numbered steps from the project root, in order. All outputs are written to `data/`.

## Installation

1. Install Python dependencies:
```
pip install -r requirements.txt
```

## Testing

A comprehensive test suite is included. See [tests/TESTING.md](tests/TESTING.md) for details.

**Quick test:**
```
pytest -v
```

The two `integration` tests call the live NIH Reporter API. `pytest -m "not integration"` runs only the offline tests (under a second); this is what the GitHub Actions workflow in `.github/workflows/tests.yml` runs on every push, together with a light lint check, `ruff check .`, which looks only for real errors such as unused imports and undefined names (the rules are in `ruff.toml`; `pip install ruff` to run it locally).

**Download sample data and validate:**
```
python tools/download_validation_sample.py
python tests/test_nih_reporter_query.py
```

## Usage

### Basic Usage

Run with the default query definition (`queries/default.json`, which searches for "neuroimaging" grants in 2024):
```
python nih_reporter_query.py
```

### Customize Your Search

Edit `queries/default.json`, or copy it to a new file in `queries/` and pass that as an argument:

```
python nih_reporter_query.py queries/my_query.json
```

```json
{
  "search_text": "neuroimaging",
  "fiscal_years": [2024],
  "group_by": "funding",
  "output_name": "nih_grants"
}
```

- `search_text` - search term (required)
- `fiscal_years` - list of years, e.g. `[2023, 2024]` (required)
- `group_by` - `"funding"` (default) or `"administering"`
- `output_name` - base name for the output files (default `"nih_grants"`). The query writes `data/<output_name>_raw_data.json` and `data/<output_name>_summary.json`. Use a different name per query so results aren't overwritten.

Later steps name their outputs after the file you give them, so a named query stays separate all the way through:

```
python nih_reporter_query.py queries/asthma.json            # output_name "asthma"
python fetch_grant_publications.py data/asthma_raw_data.json
python fetch_pmcids.py data/asthma_publications_pmids.json
```

#### `group_by` options

- **`"funding"`** (default) - Groups by Funding IC(s)
  - Shows which institutes provide the money
  - Grants can appear under multiple ICs if multi-funded
  - Matches how funding is actually distributed

- **`"administering"`** - Groups by Administering IC
  - Shows which institute manages the grant administratively
  - Each grant appears under exactly one IC
  - Matches NIH Reporter web interface default view


### Output

The script provides:

1. **Console output** with:
   - Summary table showing grants and costs by institute
   - (Individual grants are not printed; use `tools/list_grants.py`, below)

2. **Two JSON files**:
   - `data/nih_grants_raw_data.json` - Complete raw API data for all grants (use for further analysis)
   - `data/nih_grants_summary.json` - Analyzed data organized by institute

The raw data file contains all fields returned by the NIH Reporter API, allowing you to perform additional analyses without re-querying.

### Example Output

```
================================================================================
NIH REPORTER GRANT SUMMARY
Search: 'neuroimaging'
Fiscal Year(s): 2024
================================================================================

Institute       Grants     Direct Cost          Total Cost
--------------------------------------------------------------------------------
NIMH            45         $12,500,000.00       $18,750,000.00
NCI             23         $8,200,000.00        $12,300,000.00
NINDS           18         $6,100,000.00        $9,150,000.00
--------------------------------------------------------------------------------
TOTAL           86         $26,800,000.00       $40,200,000.00
```

## API Rate Limiting

The script automatically implements rate limiting (1 request per second) to comply with NIH API guidelines. For large queries, consider running during off-peak hours (9 PM - 5 AM EST weekdays or weekends).

## Data Fields

Each grant includes:
- Project number
- Title
- Organization
- Direct cost
- Total cost (direct + indirect)
- Funding Institute/Center (IC)

## Fetching Publications for Grants

After collecting grant data, you can fetch associated publications and PMIDs/PMCIDs:

### Step 1: Fetch Publications

```
python fetch_grant_publications.py [data/<output_name>_raw_data.json]
```

This script:
- Reads saved grant data from `data/nih_grants_raw_data.json`
- Queries the NIH Reporter Publications API for each grant
- Extracts PMIDs for publications
- Generates summary statistics
- Creates multiple output files:
  - `data/nih_grants_publications_detailed.json` - Full publication data
  - `data/nih_grants_publications_pmids.json` - PMID lists by project
  - `data/nih_grants_publications_summary.json` - Summary statistics
  - `data/nih_grants_publications_counts.csv` - CSV for easy analysis

**Options:**
- Process all projects (may take time due to rate limiting)
- Process first N projects for testing

**Rate limiting:** 1 request per second (NIH API requirement)

### Step 2: Fetch PMCIDs (Optional)

```
python fetch_pmcids.py [data/<output_name>_publications_pmids.json]
```

This script enriches PMIDs with PMCIDs (PubMed Central IDs) for open-access articles:
- Reads PMID lists from `data/nih_grants_publications_pmids.json`
- Uses NCBI E-utilities ID converter API
- Processes in batches (200 PMIDs per request)
- Returns PMCIDs only for open-access articles (~30-40% typically)
- Creates output files:
  - `data/nih_grants_publications_pmcids.json` - PMID→PMCID mapping by project
  - `data/nih_grants_publications_pmcids_list.txt` - Tab-separated list

**Rate limiting:** ~3 requests per second (NCBI API guideline)

**Note:** The script will prompt for your email address (optional but recommended by NCBI for tracking).

## Searching PubMed Central for a Term

To collect every PMC article whose full text matches a term (for example, "NITRC"):

```
python search_pmc.py NITRC
```

This writes `data/pmc_nitrc.json` with the PMCIDs, the matching PMIDs, and NCBI's hit count. NCBI's search returns at most 9,999 hits per query, so larger result sets are split into publication-date ranges and merged automatically. Articles in PMC without a PubMed record have a PMCID but no PMID. Options: `--name` (output name) and `--email` (optional contact address sent to NCBI; none is sent by default). Setting the `NCBI_API_KEY` environment variable speeds it up.

## Grants with a Term-Mentioning Publication (e.g. NITRC)

After `search_pmc.py NITRC` and step 2 have both run:

```
python tools/pmc_term_fraction.py data/<output_name>_raw_data.json
python tools/pmc_term_fraction.py data/<output_name>_raw_data.json --csv by_ic.csv --grants-csv hits.csv
```

For each institute it reports how many grants (core projects) have a publication in the term's PMC result set, the fraction of grants and of funding that represents, and the number of matching papers. `--grants-csv` lists the matching grants. Use `--pmc` to point at a different `search_pmc.py` result. See the docstring in the script for how grants and dollars are attributed to institutes.

## Context of the Term Mentions

To see *how* a term such as NITRC is mentioned, fetch the full text of the `search_pmc.py` papers and extract every mention:

```
python fetch_pmc_mentions.py              # ~10,000 papers takes about 15 minutes
python fetch_pmc_mentions.py --summary --examples 10
```

This writes `data/pmc_<name>_mentions.jsonl`, one line per paper, holding each mention's location in the paper (body, footnote, figure, reference, ...), normalised section (methods, data availability, ...), form (URL, written name, NITRC-IR), the NITRC project a URL points to (e.g. `conn`, `fcon_1000`), and the surrounding text. Only the mentions are kept, not the full text. The run is resumable. About 12% of papers return metadata only (the publisher restricts the text), so their mentions cannot be seen; the summary reports how many. See the docstring in the script for the record format.

### Mentions by institute

Joins the mention records to the grants and funding institutes (needs `fetch_pmc_mentions.py` and `pmc_term_grant_funding.py` to have run):

```
python tools/pmc_mentions_by_ic.py
python tools/pmc_mentions_by_ic.py --grants-raw data/<output_name>_raw_data.json --ics ALL --grants-csv grants.csv
```

For each institute it reports how many of the papers linked to its grants have readable text and a mention, what share of those mention the term as a URL, as a written name, as NITRC-IR, or in the Methods section, and the most-named NITRC projects. `--grants-raw` limits it to the grants in one of your queries, `--ics ALL` shows every institute, and `--csv` / `--grants-csv` save the institute table and a per-grant list.

## Articles per Year

```
python tools/plot_term_by_year.py --png
open data/pmc_nitrc_by_year.html
```

Plots how many PMC articles mention the term (NITRC by default, or give another term) per publication year since 2006 (`--from` changes the start). The counts come from NCBI's PMC search, one request per year, and are cached in `data/pmc_<name>_by_year.json` (`--refresh` fetches again). The latest year is drawn faded because it is usually incomplete. `--png` also saves a static image.

## One Combined Report

To see all the summary results together on one page:

```
python tools/build_report.py
open data/pmc_nitrc_report.html
```

Builds a single self-contained HTML report (works offline, follows light/dark mode, hover tooltips, a "Show tables" toggle per section) from the saved files, with no network access. It covers your query's funding by institute, the term's articles per year, the share of your grants with a paper mentioning the term, the Blueprint institutes, how the term is mentioned, and how that differs by institute. Options: `--raw` and `--pmc` to point at a different query or search, `--out` for the file name, and `--png` for a full-page image. It needs every earlier step to have been run, including `tools/plot_term_by_year.py` for the per-year counts (it names the missing file if one is absent). The page layout is in `tools/report_template.html` and the per-year chart code (shared with `plot_term_by_year.py`) in `tools/year_chart.js`.

## All Grants Linked to a Term's Papers, by Funding Institute (e.g. Blueprint)

`tools/pmc_term_fraction.py` only looks at the grants in your query. To look at *every* grant NIH Reporter links to the papers found by `search_pmc.py`, and the institutes that fund them:

```
python tools/pmc_term_grant_funding.py
python tools/pmc_term_grant_funding.py --pmc data/pmc_nitrc.json --ics NIMH NIA NINDS
```

By default it counts the NIH Blueprint for Neuroscience Research institutes. For each institute it reports the number of grants, the number of papers linked to them, the institute's own funding of those grants, and the total funding of those grants from all institutes. Dollars are summed over all fiscal years (subprojects are excluded so centre grants are not double counted). OBSSR funding is reported by Reporter as "OD", so it cannot be separated and shows as zero. The lookups are cached in `data/` (use `--refresh` to redo them); the first run makes a few hundred API requests at 1 per second.

### Chart of the results

```
python tools/plot_term_grant_funding.py
open data/pmc_nitrc_chart.html
```

Add `--png` to also save a high-resolution image (`data/pmc_nitrc_chart.png`, or give a file name) for slides or reports. It needs Chrome, Chromium or Edge installed.

Writes a self-contained interactive HTML chart (works offline, follows light/dark mode) with papers, total funding and papers per $100M for each institute, a hover/keyboard tooltip with every number, and a "Show table" toggle. Run `pmc_term_grant_funding.py` first so the lookups it reads exist; accepts the same `--pmc` and `--ics` options.

## Publications per $100M by Institute

After step 2 (`fetch_grant_publications.py`) has finished:

```
python tools/publications_per_funding.py data/<output_name>_raw_data.json
python tools/publications_per_funding.py data/<output_name>_raw_data.json --group-by administering --csv rates.csv
```

It finds `data/<output_name>_publications_pmids.json` automatically. `--group-by funding` (default) splits each grant's cost, and its publications, between its funding ICs in proportion to their dollars; `--group-by administering` credits each grant in full to its administering IC. Either way the rows add up to the total with no double counting. Grants with no publication data (for example intramural ZIA/Z01 projects, whose core project number can't be derived) are left out of both dollars and publications and reported below the table. See the docstring at the top of the script for details and caveats.

## Reprinting the Summary Table

To redisplay the summary table from a saved query later, without re-querying:

```
python tools/show_summary.py data/<output_name>_summary.json
```

The search text and fiscal years in the header come from the matching `_raw_data.json`. The "Grouped by" line appears only for queries run after this feature was added; older saved files don't record it.

## Listing Individual Grants

The query prints only the summary table. To see the grants themselves, use the helper on the saved summary:

```
python tools/list_grants.py data/<output_name>_summary.json
python tools/list_grants.py data/<output_name>_summary.json --ic NIMH NCI --limit 20 --compact
```

Options: `--ic` (only these institutes), `--sort cost|project`, `--limit N` (per institute), `--compact` (one line per grant). Without a file argument it uses `data/nih_grants_summary.json`. To save the list, redirect it: `... > grants.txt`.

## Additional Analysis Without Re-querying

After running the main script, you can perform additional analyses on the saved raw data without querying the API again:

```
python tools/analyze_saved_data.py [data/<output_name>_raw_data.json]
```

This example script demonstrates various analyses:
- Top organizations by funding
- Geographic distribution by state
- Distribution of grant types (activity codes)
- Funding statistics (min, max, median, quartiles)
- Keyword search within results

You can modify `analyze_saved_data.py` to create your own custom analyses.

## Programmatic Use

You can also import and use the classes in your own scripts:

```python
from nih_reporter_query import NIHReporterAPI, GrantAnalyzer

api = NIHReporterAPI()
analyzer = GrantAnalyzer()

# Search for grants
projects = api.get_all_grants("cancer research", [2024])

# Analyze by institute
summary = analyzer.summarize_by_institute(projects)
```

Or load and analyze saved data:

```python
import json

# Load raw data
with open("data/nih_grants_raw_data.json", 'r') as f:
    data = json.load(f)
    projects = data["projects"]

# Perform your analysis on projects
# Each project contains all fields from the NIH Reporter API
```
