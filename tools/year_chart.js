// Column chart of counts per year, drawn into an <svg viewBox="0 0 1060 400">.
// Shared by plot_term_by_year.py and the combined report (build_report.py).
// The page supplies the CSS classes (.col .partial .hit .grid .base .lbl) and the tooltip callbacks.
function renderYearChart(svg, years, counts, partialYear, term, onTip, offTip) {
  const NS = 'http://www.w3.org/2000/svg';
  const mk = (tag, attrs, text) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text != null) e.textContent = text; return e; };
  const fmt = new Intl.NumberFormat('en-US');
  const W = 1060, H = 400, L = 58, R = 16, T = 18, B = 40, pw = W - L - R, ph = H - T - B;
  const rawMax = Math.max(...counts);
  const step = [100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000, 20000, 50000].find(s => rawMax / s <= 6) || 100000;
  const ymax = Math.ceil(rawMax * 1.08 / step) * step;
  const y = v => T + ph - v / ymax * ph;
  const slot = pw / years.length, bw = Math.min(24, slot * 0.6);
  svg.setAttribute('aria-label', `Column chart of ${term} articles per year`);
  for (let v = 0; v <= ymax; v += step) {
    svg.append(mk('line', {x1: L, x2: W - R, y1: y(v), y2: y(v), class: v === 0 ? 'base' : 'grid'}));
    svg.append(mk('text', {x: L - 8, y: y(v) + 4, 'text-anchor': 'end'}, fmt.format(v)));
  }
  const peak = counts.indexOf(rawMax);
  years.forEach((yr, i) => {
    const cx = L + slot * (i + 0.5), top = y(counts[i]), x0 = cx - bw / 2, h = T + ph - top, r = Math.min(4, h);
    // bar: 4px rounded data end, square at the baseline
    svg.append(mk('path', {class: 'col' + (yr === partialYear ? ' partial' : ''),
      d: `M${x0},${T + ph} V${top + r} Q${x0},${top} ${x0 + r},${top} H${x0 + bw - r} Q${x0 + bw},${top} ${x0 + bw},${top + r} V${T + ph} Z`}));
    svg.append(mk('text', {x: cx, y: H - B + 18, 'text-anchor': 'middle'}, String(yr)));
    if (i === peak || i === years.length - 1)                     // label only the peak and the latest year
      svg.append(mk('text', {x: cx, y: top - 6, 'text-anchor': 'middle', class: 'lbl'}, fmt.format(counts[i])));
    const hit = mk('rect', {class: 'hit', x: cx - slot / 2, y: T, width: slot, height: ph, tabindex: 0});
    hit.setAttribute('aria-label', `${yr}: ${fmt.format(counts[i])} articles`);
    hit.addEventListener('pointermove', e => onTip(i, e.clientX, e.clientY));
    hit.addEventListener('pointerleave', offTip);
    hit.addEventListener('focus', () => { const b = hit.getBoundingClientRect(); onTip(i, b.left + b.width / 2, b.top + 40); });
    hit.addEventListener('blur', offTip);
    svg.append(hit);
  });
}
