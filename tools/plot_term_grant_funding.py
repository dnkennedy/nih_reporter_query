#!/usr/bin/env python3
"""
Make an interactive HTML chart of the pmc_term_grant_funding.py results.

Usage:
    python tools/plot_term_grant_funding.py [--pmc data/pmc_nitrc.json] [--ics NIMH NIA ...] [--out FILE] [--png [FILE]]

Run tools/pmc_term_grant_funding.py first (it creates the cached lookups this reads).
Writes one self-contained HTML file (default data/<name>_chart.html) - open it in a
browser. It shows, for each institute, on a shared row order: papers, total funding of the
linked grants, and papers per $100M of total funding and of the institute's own funding.
Hover (or tab to) a row for all the numbers; "Show table" gives the same data as a table.

--png also saves a static image (default: same name as the HTML, .png) for slides or
reports. It renders the HTML with an installed Chrome, Chromium or Edge in headless mode,
so one of those must be installed; it is always rendered in the light theme.
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from nih_reporter_query import DATA_DIR
from pmc_term_grant_funding import BLUEPRINT, load_links, summarize


def build_data(pmc, links, funding, ics):
    s = summarize(links, funding, ics)
    rows = []
    for ic, r in s["per_ic"].items():
        if r["grants"] == 0:
            continue          # e.g. OBSSR, which Reporter reports under OD
        rows.append({
            "ic": ic, "grants": r["grants"], "papers": r["papers"],
            "ic_funding": r["ic_funding"], "total_funding": r["grant_funding"],
            "rate_total": r["papers"] / r["grant_funding"] * 1e8,
            "rate_ic": r["papers"] / r["ic_funding"] * 1e8,
        })
    rows.sort(key=lambda r: -r["papers"])
    return {
        "term": pmc.get("term", "term"),
        "rows": rows,
        "skipped": [ic for ic, r in s["per_ic"].items() if r["grants"] == 0],
        "kpis": {"pmc_papers": len(pmc["pmids"]), "papers_with_grant": s["papers_with_grant"],
                 "grants": s["bp"], "papers": s["papers_bp"]},
        "overall": {"rate_total": s["papers_bp"] / s["bp_grant_funding"] * 1e8,
                    "rate_ic": s["papers_bp"] / s["bp_ic_funding"] * 1e8},
    }


TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root { color-scheme: light; --page:#f9f9f9; --surface:#ffffff; --ink:#191919; --ink2:#666666;
  --grid:#e7e7e7; --axis:#c2c2c2; --series:#257de0; --hover:rgba(11,11,11,0.05); --border:rgba(11,11,11,0.10); }
@media (prefers-color-scheme: dark) { :root { color-scheme: dark; --page:#0b0b0b; --surface:#191919;
  --ink:#efefef; --ink2:#9c9c9c; --grid:#303030; --axis:#474747; --series:#338ced;
  --hover:rgba(255,255,255,0.06); --border:rgba(255,255,255,0.10); } }
* { box-sizing: border-box; }
body { margin:0; padding:32px 20px; background:var(--page); color:var(--ink);
  font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif; }
.card { max-width:1120px; margin:0 auto; background:var(--surface); border:1px solid var(--border);
  border-radius:12px; padding:28px 28px 22px; }
h1 { font-size:20px; font-weight:600; margin:0 0 4px; }
.sub { color:var(--ink2); margin:0 0 20px; max-width:80ch; }
.kpis { display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:12px; margin-bottom:26px; }
.kpi { border:1px solid var(--border); border-radius:8px; padding:10px 14px; }
.kpi .l { color:var(--ink2); font-size:12px; }
.kpi .v { font-size:26px; font-weight:600; letter-spacing:-0.01em; }
.toolbar { display:flex; justify-content:flex-end; margin-bottom:6px; }
.static .toolbar { display:none; }   /* the PNG export opens the page with #static */
button { font:inherit; font-size:12px; color:var(--ink); background:transparent; border:1px solid var(--axis);
  border-radius:6px; padding:4px 10px; cursor:pointer; }
button:hover { background:var(--hover); }
.cols, .row { display:grid; grid-template-columns:64px repeat(4,minmax(0,1fr)); column-gap:22px; align-items:end; }
.cols { padding-bottom:8px; border-bottom:1px solid var(--axis); }
.cols .h { font-weight:600; font-size:13px; }
.cols .u { color:var(--ink2); font-size:12px; font-weight:400; }
.key { display:inline-block; width:12px; height:0; border-top:2px solid var(--ink); vertical-align:middle; margin-right:5px; }
.row { align-items:center; height:34px; outline-offset:-2px; border-radius:4px; }
.row:hover, .row:focus-visible { background:var(--hover); }
.name { font-weight:600; font-size:13px; padding-left:6px; }
.track { position:relative; height:34px; border-left:1px solid var(--axis); }
.bar { position:absolute; left:0; top:9px; height:16px; background:var(--series); border-radius:0 4px 4px 0; }
.val { position:absolute; top:0; line-height:34px; font-size:12px; color:var(--ink); padding-left:6px; white-space:nowrap; }
.ref { position:absolute; top:0; bottom:0; width:0; border-left:2px solid var(--ink); opacity:.55; }
.notes { color:var(--ink2); font-size:12px; margin-top:16px; max-width:100ch; }
.notes p { margin:0 0 4px; }
table { width:100%; border-collapse:collapse; font-size:13px; font-variant-numeric:tabular-nums; }
th, td { text-align:right; padding:6px 8px; border-bottom:1px solid var(--grid); }
th:first-child, td:first-child { text-align:left; font-weight:600; }
th { color:var(--ink2); font-weight:500; }
#tip { position:fixed; pointer-events:none; z-index:10; background:var(--surface); color:var(--ink);
  border:1px solid var(--axis); border-radius:8px; padding:8px 10px; font-size:12px; display:none;
  box-shadow:0 4px 14px rgba(0,0,0,.18); min-width:210px; }
#tip .t { font-weight:600; margin-bottom:4px; }
#tip .r { display:flex; justify-content:space-between; gap:18px; }
#tip .r span:first-child { color:var(--ink2); }
#tip .r b { font-weight:600; }
@media (max-width:820px) { .cols, .row { grid-template-columns:56px repeat(2,minmax(0,1fr)); }
  .cols > :nth-child(n+4), .row > :nth-child(n+4) { display:none; } }
</style></head>
<body>
<div class="card">
  <h1 id="title"></h1>
  <p class="sub" id="sub"></p>
  <div class="kpis" id="kpis"></div>
  <div class="toolbar"><button id="toggle" type="button" aria-pressed="false">Show table</button></div>
  <div id="chart">
    <div class="cols" id="cols"></div>
    <div id="rows" role="list"></div>
  </div>
  <div id="tablewrap" hidden></div>
  <div class="notes" id="notes"></div>
</div>
<div id="tip" role="tooltip"></div>
<script>
const DATA = __DATA__;
if (location.hash === '#static') document.body.classList.add('static');
const fmtInt = new Intl.NumberFormat('en-US');
const money = v => v >= 1e9 ? '$' + (v/1e9).toFixed(1) + 'B' : '$' + (v/1e6).toFixed(0) + 'M';
const moneyFull = v => '$' + fmtInt.format(Math.round(v));
const rate = v => v.toFixed(1);
const term = DATA.term;
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

document.getElementById('title').textContent = `${term} papers linked to Blueprint-funded grants, by institute`;
document.getElementById('sub').textContent =
  `Papers whose PMC full text mentions ${term} and that NIH Reporter links to a grant the institute funded (in any fiscal year). ` +
  `Institutes are ordered by number of papers; a grant or paper can count under several institutes.`;

const k = DATA.kpis;
[[`Papers mentioning ${term} in PMC`, k.pmc_papers], ['...that link to any NIH grant', k.papers_with_grant],
 ['Grants funded by a Blueprint institute', k.grants], ['...papers linked to those grants', k.papers]].forEach(([l, v]) => {
  const t = el('div', 'kpi'); t.append(el('div', 'l', l), el('div', 'v', fmtInt.format(v)));
  document.getElementById('kpis').append(t);
});

const COLS = [
  {key:'papers', title:'Papers', unit:'linked to the institute’s grants', fmt:v => fmtInt.format(v)},
  {key:'total_funding', title:'Total funding', unit:'all institutes, all years', fmt:money},
  {key:'rate_total', title:'Papers per $100M', unit:'of total funding', fmt:rate, ref:DATA.overall.rate_total},
  {key:'rate_ic', title:'Papers per $100M', unit:'of its own funding', fmt:rate, ref:DATA.overall.rate_ic},
];
const maxes = COLS.map(c => Math.max(...DATA.rows.map(r => r[c.key])));
const BAR_SPAN = 0.74;   // fraction of the track the longest bar may use; the rest holds the value label

const cols = document.getElementById('cols');
cols.append(el('div'));
COLS.forEach(c => {
  const h = el('div'); h.append(el('div', 'h', c.title));
  const u = el('div', 'u');
  if (c.ref) { u.append(el('span', 'key'), document.createTextNode(`${c.unit} · all: ${rate(c.ref)}`)); }
  else u.textContent = c.unit;
  h.append(u); cols.append(h);
});

const tip = document.getElementById('tip');
function showTip(r, x, y) {
  tip.replaceChildren(el('div', 't', r.ic));
  [['Grants', fmtInt.format(r.grants)], ['Papers', fmtInt.format(r.papers)], [`${r.ic} funding`, moneyFull(r.ic_funding)],
   ['Total funding', moneyFull(r.total_funding)], ['Papers per $100M (total)', rate(r.rate_total)],
   ['Papers per $100M (own)', rate(r.rate_ic)]].forEach(([a, b]) => {
    const row = el('div', 'r'); row.append(el('span', null, a), el('b', null, b)); tip.append(row); });
  tip.style.display = 'block';
  const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = Math.min(x + 16, window.innerWidth - w - 8) + 'px';
  tip.style.top = Math.min(Math.max(y - h / 2, 8), window.innerHeight - h - 8) + 'px';
}
const hideTip = () => { tip.style.display = 'none'; };

const rows = document.getElementById('rows');
DATA.rows.forEach(r => {
  const row = el('div', 'row'); row.tabIndex = 0; row.setAttribute('role', 'listitem');
  row.setAttribute('aria-label', `${r.ic}: ${fmtInt.format(r.papers)} papers, ${money(r.total_funding)} total funding, ` +
    `${rate(r.rate_total)} papers per $100M of total funding, ${rate(r.rate_ic)} per $100M of own funding`);
  row.append(el('div', 'name', r.ic));
  COLS.forEach((c, i) => {
    const tr = el('div', 'track');
    const w = r[c.key] / maxes[i] * BAR_SPAN * 100;
    const bar = el('div', 'bar'); bar.style.width = w + '%';
    const val = el('div', 'val', c.fmt(r[c.key])); val.style.left = w + '%';
    tr.append(bar, val);
    if (c.ref) { const ref = el('div', 'ref'); ref.style.left = (c.ref / maxes[i] * BAR_SPAN * 100) + '%'; tr.append(ref); }
    row.append(tr);
  });
  row.addEventListener('pointermove', e => showTip(r, e.clientX, e.clientY));
  row.addEventListener('pointerleave', hideTip);
  row.addEventListener('focus', () => { const b = row.getBoundingClientRect(); showTip(r, b.left + b.width / 2, b.top + b.height / 2); });
  row.addEventListener('blur', hideTip);
  rows.append(row);
});

// Table view: the same numbers without needing a pointer
const wrap = document.getElementById('tablewrap');
const table = el('table'); const head = el('tr');
['Institute', 'Grants', 'Papers', 'Own funding', 'Total funding', 'Papers/$100M (own)', 'Papers/$100M (total)']
  .forEach(h => head.append(el('th', null, h)));
table.append(head);
DATA.rows.forEach(r => { const tr = el('tr');
  [r.ic, fmtInt.format(r.grants), fmtInt.format(r.papers), moneyFull(r.ic_funding), moneyFull(r.total_funding),
   rate(r.rate_ic), rate(r.rate_total)].forEach(v => tr.append(el('td', null, v)));
  table.append(tr); });
wrap.append(table);
const btn = document.getElementById('toggle');
btn.addEventListener('click', () => {
  const showTable = wrap.hidden;
  wrap.hidden = !showTable; document.getElementById('chart').hidden = showTable;
  btn.textContent = showTable ? 'Show chart' : 'Show table'; btn.setAttribute('aria-pressed', String(showTable));
});

const notes = document.getElementById('notes');
[ 'The line in each rate column marks the overall rate (“all”) for all Blueprint-funded grants counted once.',
  'Papers per $100M of the institute’s own funding is inflated for institutes that are minor co-funders of large grants; the total-funding rate divides by all dollars on the same grants.',
  'Papers are all-time per grant while dollars are summed over every fiscal year in Reporter (subprojects excluded).' +
    (DATA.skipped.length ? ` ${DATA.skipped.join(', ')} not shown: Reporter reports its funding under the Office of the Director.` : ''),
].forEach(t => notes.append(el('p', null, t)));
</script></body></html>
"""


def find_browser():
    """Path of an installed Chrome/Chromium/Edge, or None."""
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    return None


def export_png(html_path: Path, png_path: Path, n_rows: int):
    """Screenshot the HTML at 2x resolution with a headless browser."""
    browser = find_browser()
    if not browser:
        raise SystemExit("No Chrome, Chromium or Edge found, so no PNG was made. "
                         "Open the HTML in a browser and take a screenshot instead.")
    height = 480 + 34 * n_rows
    cmd = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
           f"--window-size=1200,{height}", "--force-device-scale-factor=2",
           f"--screenshot={png_path}", html_path.resolve().as_uri() + "#static"]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if not png_path.exists():
        raise SystemExit(f"PNG export failed:\n{result.stderr[-500:]}")
    print(f"PNG written to {png_path}")


def main():
    ap = argparse.ArgumentParser(description="Chart the pmc_term_grant_funding.py results")
    ap.add_argument("--pmc", default=str(DATA_DIR / "pmc_nitrc.json"))
    ap.add_argument("--ics", nargs="+", default=BLUEPRINT)
    ap.add_argument("--out")
    ap.add_argument("--png", nargs="?", const=True, help="also save a PNG (optionally give the file name)")
    args = ap.parse_args()

    pmc_path = Path(args.pmc)
    links_file = DATA_DIR / f"{pmc_path.stem}_grant_links.json"
    funding_file = DATA_DIR / f"{pmc_path.stem}_grant_funding.json"
    for path, hint in ((pmc_path, "search_pmc.py"), (links_file, "tools/pmc_term_grant_funding.py"),
                       (funding_file, "tools/pmc_term_grant_funding.py")):
        if not path.exists():
            raise SystemExit(f"Not found: {path}\nRun {hint} first.")

    pmc = json.load(open(pmc_path))
    data = build_data(pmc, load_links(links_file), json.load(open(funding_file)), args.ics)
    out = Path(args.out) if args.out else DATA_DIR / f"{pmc_path.stem}_chart.html"
    payload = json.dumps(data).replace("</", "<\\/")
    title = f"{data['term']} papers linked to Blueprint-funded grants"
    out.write_text(TEMPLATE.replace("__DATA__", payload).replace("__TITLE__", title))
    print(f"Chart written to {out}\nOpen it in a browser: open {out}")
    if args.png:
        png = out.with_suffix(".png") if args.png is True else Path(args.png)
        export_png(out, png, len(data["rows"]))


if __name__ == "__main__":
    main()
