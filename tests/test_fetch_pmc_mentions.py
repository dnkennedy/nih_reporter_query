"""Tests for fetch_pmc_mentions.py using small made-up JATS articles (no network)."""

import sys
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fetch_pmc_mentions import extract_mentions, project_from_url, section_group, article_ids

FILLER = "Lorem ipsum dolor sit amet. " * 40


def art(body="", back="", front_title="A paper", extra_front=""):
    return ET.fromstring(f"""<article xmlns:xlink="http://www.w3.org/1999/xlink">
      <front><article-meta>
        <article-id pub-id-type="pmid">123</article-id><article-id pub-id-type="pmcid">PMC456</article-id>
        <title-group><article-title>{front_title}</article-title></title-group>{extra_front}
      </article-meta></front>
      <body>{body}</body><back>{back}</back></article>""")


def test_url_mention_in_methods_with_hidden_link_not_double_counted():
    a = art(f'<sec><title>2. Materials and Methods</title><p>{FILLER}We used CONN (<ext-link '
            f'ext-link-type="uri" xlink:href="http://www.nitrc.org/projects/conn">http://www.nitrc.org/projects/conn</ext-link>; 63) here.</p></sec>')
    status, ms = extract_mentions(a, "NITRC")
    assert status == "ok" and len(ms) == 1
    m = ms[0]
    assert (m["form"], m["project"], m["location"], m["section"]) == ("url", "conn", "body", "methods")
    assert "CONN" in m["context"] and not m["hidden_link"]


def test_link_only_in_attribute_is_kept_and_flagged():
    a = art(f'<sec><title>Results</title><p>{FILLER}See the <ext-link xlink:href="https://www.nitrc.org/projects/gretna/">GRETNA toolbox</ext-link>.</p></sec>')
    _, ms = extract_mentions(a, "NITRC")
    assert len(ms) == 1 and ms[0]["hidden_link"] and ms[0]["project"] == "gretna"


def test_locations_reference_footnote_and_name_forms():
    back = ('<ref-list><ref><mixed-citation>Smith J. The NITRC resource. <italic>Neuroimage</italic>. 2013.</mixed-citation></ref></ref-list>'
            '<fn-group><fn><p>Data from NITRC-IR were used.</p></fn></fn-group>')
    _, ms = extract_mentions(art(body=f"<p>{FILLER}</p>", back=back), "NITRC")
    by = {m["location"]: m for m in ms}
    assert set(by) == {"reference", "footnote"}
    assert by["footnote"]["form"] == "nitrc-ir"
    assert by["reference"]["form"] == "name"


def test_metadata_only_article_is_flagged_no_body():
    a = art(body="", front_title="About NITRC")
    status, ms = extract_mentions(a, "NITRC")
    assert status == "no_body" and ms[0]["location"] == "title"


def test_dataset_subdomain_project_and_missing_project():
    assert project_from_url("http://fcon_1000.projects.nitrc.org/indi/adhd200/") == "fcon_1000"
    assert project_from_url("www.nitrc.org/projects/ART") == "art"
    assert project_from_url("https://www.nitrc.org/frs/?group_id=51") is None
    assert project_from_url("http://www.nitrc.org/ir/") == "nitrc-ir"
    assert project_from_url("http://[www.nitrc.org/projects/x") is None      # urlparse raises on this


def test_section_grouping_and_ids():
    assert section_group("2. Materials and Methods") == "methods"
    assert section_group("DATA AVAILABILITY STATEMENT") == "data availability"
    assert section_group("Some odd heading") == "other"
    assert article_ids(art()) == ("PMC456", "123")
