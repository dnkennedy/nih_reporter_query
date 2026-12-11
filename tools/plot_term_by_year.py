#!/usr/bin/env python3
"""
Plot the number of PubMed Central articles that mention a term, per publication year.

Usage:
    python tools/plot_term_by_year.py [TERM] [--from 2006] [--out FILE] [--png [FILE]] [--refresh]

TERM defaults to the term in data/pmc_nitrc.json (NITRC). The counts come straight from
NCBI's PMC search (full text, by publication date), one request per year, and are cached
in data/pmc_<name>_by_year.json (use --refresh to fetch again). Writes a self-contained
interactive HTML chart (data/pmc_<name>_by_year.html) with a "Show table" view; --png also
saves a static image (needs Chrome, Chromium or Edge).

The most recent year is usually incomplete, because articles reach PMC some time after
publication, so it is drawn faded and marked in the notes.
"""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from nih_reporter_query import DATA_DIR
from search_pmc import NCBIClient, date_term, slug
from plot_term_grant_funding import find_browser


def year_counts(client, term, first, last):
    """{year: number of PMC full-text hits published that year}."""
    counts = {}
    for y in range(first, last + 1):
        res = client.esearch(date_term(term, date(y, 1, 1), date(y, 12, 31)))
        counts[y] = int(res["count"])
        print(f"  {y}: {counts[y]:,}", flush=True)
    return counts


TEMPLATE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root { color-scheme: light; --page:#f9f9f9; --surface:#ffffff; --ink:#191919; --ink2:#666666; --grid:#e7e7e7;
  --axis:#c2c2c2; --series:#257de0; --hover:rgba(11,11,11,0.05); --border:rgba(11,11,11,0.10); }
@media (prefers-color-scheme: dark) { :root { color-scheme: dark; --page:#0b0b0b; --surface:#191919; --ink:#efefef;
  --ink2:#9c9c9c; --grid:#303030; --axis:#474747; --series:#338ced; --hover:rgba(255,255,255,0.06); --border:rgba(255,255,255,0.10); } }
* { box-sizing:border-box; }
body { margin:0; padding:32px 20px; background:var(--page); color:var(--ink); font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif; }
.card { max-width:1120px; margin:0 auto; background:var(--surface); border:1px solid var(--border); border-radius:12px; padding:26px 28px 20px; }
h1 { font-size:20px; font-weight:600; margin:0 0 4px; }
.sub { color:var(--ink2); margin:0 0 14px; max-width:90ch; }
.toolbar { display:flex; justify-content:flex-end; margin-bottom:2px; }
button { font:inherit; font-size:12px; color:var(--ink); background:transparent; border:1px solid var(--axis); border-radius:6px; padding:4px 10px; cursor:pointer; }
button:hover { background:var(--hover); }
svg { width:100%; height:auto; display:block; }
svg text { font-family:inherit; fill:var(--ink2); font-size:12px; }
svg .lbl { fill:var(--ink); font-weight:600; }
.col { fill:var(--series); }
.col.partial { opacity:.45; }
.hit { fill:transparent; }
.hit:hover, .hit:focus-visible { fill:var(--hover); outline:none; }
.grid { stroke:var(--grid); stroke-width:1; }
.base { stroke:var(--axis); stroke-width:1; }
#tablewrap { display:none; max-width:420px; }
.show-table svg { display:none; } .show-table #tablewrap { display:block; }
table { width:100%; border-collapse:collapse; font-size:13px; font-variant-numeric:tabular-nums; }
th, td { text-align:right; padding:5px 8px; border-bottom:1px solid var(--grid); }
th:first-child, td:first-child { text-align:left; font-weight:600; }
th { color:var(--ink2); font-weight:500; }
.notes { color:var(--ink2); font-size:12px; margin-top:12px; max-width:100ch; }
.notes p { margin:0 0 4px; }
#tip { position:fixed; pointer-events:none; z-index:10; background:var(--surface); color:var(--ink); border:1px solid var(--axis);
  border-radius:8px; padding:7px 10px; font-size:12px; display:none; box-shadow:0 4px 14px rgba(0,0,0,.18); }
#tip b { font-weight:600; } #tip .m { color:var(--ink2); }
.static .toolbar { display:none; }
</style></head>
<body>
<div class="card" id="card">
  <h1 id="title"></h1>
  <p class="sub" id="sub"></p>
  <div class="toolbar"><button id="toggle" type="button">Show table</button></div>
  <svg id="chart" viewBox="0 0 1060 400" role="img"></svg>
  <div id="tablewrap"></div>
  <div class="notes" id="notes"></div>
</div>
<div id="tip" role="tooltip"></div>
<script>
const DATA = __DATA__;
if (location.hash === '#static') document.body.classList.add('static');
const NS = 'http://www.w3.org/2000/svg';
const svgEl = (tag, attrs, text) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text != null) e.textContent = text; return e; };
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const fmt = new Intl.NumberFormat('en-US');
const years = DATA.years, counts = DATA.counts;
const last = years[years.length - 1], partial = DATA.partial_year;

document.getElementById('title').textContent = `PubMed Central articles mentioning ${DATA.term}, by publication year`;
document.getElementById('sub').textContent =
  `${fmt.format(counts.reduce((a, b) => a + b, 0))} articles published ${years[0]}–${last} whose PMC full text mentions ${DATA.term} (searched ${DATA.fetched}).`;

// geometry
const W = 1060, H = 400, L = 58, R = 16, T = 18, B = 40, pw = W - L - R, ph = H - T - B;
const rawMax = Math.max(...counts);
const step = [100, 200, 250, 500, 1000, 2000, 2500, 5000].find(s => rawMax / s <= 6) || 5000;
const ymax = Math.ceil(rawMax * 1.08 / step) * step;
const y = v => T + ph - v / ymax * ph;
const slot = pw / years.length, bw = Math.min(24, slot * 0.6);
const svg = document.getElementById('chart');
svg.setAttribute('aria-label', `Column chart of ${DATA.term} articles per year`);
for (let v = 0; v <= ymax; v += step) {
  svg.append(svgEl('line', {x1: L, x2: W - R, y1: y(v), y2: y(v), class: v === 0 ? 'base' : 'grid'}));
  svg.append(svgEl('text', {x: L - 8, y: y(v) + 4, 'text-anchor': 'end'}, fmt.format(v)));
}
const tip = document.getElementById('tip');
function showTip(i, ex, ey) {
  tip.replaceChildren(); const b = el('b', null, fmt.format(counts[i])); tip.append(b, el('span', 'm', ` articles in ${years[i]}`));
  if (years[i] === partial) { tip.append(el('br'), el('span', 'm', 'year may be incomplete')); }
  tip.style.display = 'block';
  const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = Math.min(ex + 14, innerWidth - w - 8) + 'px'; tip.style.top = Math.max(ey - h - 10, 8) + 'px';
}
const hideTip = () => { tip.style.display = 'none'; };
const peak = counts.indexOf(rawMax);
years.forEach((yr, i) => {
  const cx = L + slot * (i + 0.5), top = y(counts[i]), x0 = cx - bw / 2, h = T + ph - top, r = Math.min(4, h);
  // bar: 4px rounded data end, square at the baseline
  svg.append(svgEl('path', {class: 'col' + (yr === partial ? ' partial' : ''),
    d: `M${x0},${T + ph} V${top + r} Q${x0},${top} ${x0 + r},${top} H${x0 + bw - r} Q${x0 + bw},${top} ${x0 + bw},${top + r} V${T + ph} Z`}));
  svg.append(svgEl('text', {x: cx, y: H - B + 18, 'text-anchor': 'middle'}, String(yr)));
  if (i === peak || i === years.length - 1)                       // label only the peak and the latest year
    svg.append(svgEl('text', {x: cx, y: top - 6, 'text-anchor': 'middle', class: 'lbl'}, fmt.format(counts[i])));
  const hit = svgEl('rect', {class: 'hit', x: cx - slot / 2, y: T, width: slot, height: ph, tabindex: 0});
  hit.setAttribute('aria-label', `${yr}: ${fmt.format(counts[i])} articles`);
  hit.addEventListener('pointermove', e => showTip(i, e.clientX, e.clientY)); hit.addEventListener('pointerleave', hideTip);
  hit.addEventListener('focus', () => { const b = hit.getBoundingClientRect(); showTip(i, b.left + b.width / 2, b.top + 40); });
  hit.addEventListener('blur', hideTip);
  svg.append(hit);
});

const wrap = document.getElementById('tablewrap'), table = el('table'), hr = el('tr');
['Year', 'Articles'].forEach(h => hr.append(el('th', null, h))); table.append(hr);
years.forEach((yr, i) => { const tr = el('tr'); tr.append(el('td', null, String(yr) + (yr === partial ? ' *' : '')), el('td', null, fmt.format(counts[i]))); table.append(tr); });
wrap.append(table);
document.getElementById('toggle').addEventListener('click', e => {
  const on = document.getElementById('card').classList.toggle('show-table'); e.target.textContent = on ? 'Show chart' : 'Show table'; });

const notes = document.getElementById('notes');
DATA.notes.forEach(t => notes.append(el('p', null, t)));
</script></body></html>
"""


def main():
    ap = argparse.ArgumentParser(description="Plot PMC articles mentioning a term, per year")
    ap.add_argument("term", nargs="?")
    ap.add_argument("--from", dest="first", type=int, default=2006)
    ap.add_argument("--out")
    ap.add_argument("--png", nargs="?", const=True)
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()

    term = args.term
    if not term:
        pmc_file = DATA_DIR / "pmc_nitrc.json"
        if not pmc_file.exists():
            sys.exit("Give a TERM, or run search_pmc.py first.")
        term = json.load(open(pmc_file))["term"]
    name = slug(term)
    cache = DATA_DIR / f"pmc_{name}_by_year.json"
    this_year = date.today().year

    cached = json.load(open(cache)) if cache.exists() and not args.refresh else None
    if cached and cached["first"] <= args.first and cached["last"] == this_year:
        counts = {int(k): v for k, v in cached["counts"].items()}
        total, fetched = cached["total"], cached["fetched"]
        print(f"Using cached counts ({cache.name}, fetched {fetched})")
    else:
        client = NCBIClient()
        total = int(client.esearch(term)["count"])
        print(f"PMC reports {total:,} hits for '{term}'; counting {args.first}-{this_year}:")
        counts = year_counts(client, term, args.first, this_year)
        fetched = date.today().isoformat()
        json.dump({"term": term, "fetched": fetched, "first": args.first, "last": this_year, "total": total,
                   "counts": counts}, open(cache, "w"))
    counts = {y: c for y, c in counts.items() if y >= args.first}
    years = sorted(counts)
    shown = sum(counts[y] for y in years)

    data = {"term": term, "fetched": fetched, "years": years, "counts": [counts[y] for y in years],
            "partial_year": years[-1] if years[-1] == this_year else None,
            "notes": [
                f"Counts are PMC full-text search hits by publication date. {shown:,} of the {total:,} total hits fall in {years[0]}–{years[-1]}; "
                f"the other {total - shown:,} were published earlier or have no usable date.",
                (f"{years[-1]} is drawn faded: articles reach PMC some time after publication, so the latest year is usually incomplete."
                 if years[-1] == this_year else "")]}
    out = Path(args.out) if args.out else DATA_DIR / f"pmc_{name}_by_year.html"
    out.write_text(TEMPLATE.replace("__DATA__", json.dumps(data).replace("</", "<\\/"))
                   .replace("__TITLE__", f"{term} articles in PMC by year"))
    print(f"\nChart written to {out}\nOpen it in a browser: open {out}")

    if args.png:
        import subprocess
        browser = find_browser()
        if not browser:
            sys.exit("No Chrome, Chromium or Edge found, so no PNG was made.")
        png = out.with_suffix(".png") if args.png is True else Path(args.png)
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--window-size=1200,640",
                        "--force-device-scale-factor=2", f"--screenshot={png}", out.resolve().as_uri() + "#static"],
                       capture_output=True, text=True, timeout=120)
        print(f"PNG written to {png}" if png.exists() else "PNG export failed")


if __name__ == "__main__":
    main()
