"use strict";
// Draws the chart descriptions found in report files, as SVG. Text from files is only ever inserted as text.
const SVG = "http://www.w3.org/2000/svg";
function svg(tag, attrs = {}, ...kids) {
  const n = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  for (const k of kids) n.append(k);
  return n;
}
const colour = i => `var(--s${(i % 8) + 1})`;
const shown = (v, percent) => v === null || v === undefined ? "—" : percent ? `${(v * 100).toFixed(Math.abs(v) < 0.1 ? 1 : 0)}%`
  : Math.abs(v) >= 10000 ? `${(v / 1000).toFixed(0)}K` : Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(2);
function tip(event, text) {
  const box = document.getElementById("tip");
  if (!text) { box.hidden = true; return; }
  box.textContent = text;
  box.hidden = false;
  box.style.left = `${Math.min(event.clientX + 14, window.innerWidth - box.offsetWidth - 8)}px`;
  box.style.top = `${Math.max(event.clientY - box.offsetHeight - 10, 8)}px`;
}
function hover(node, text) {
  node.addEventListener("pointermove", e => tip(e, text));
  node.addEventListener("pointerdown", e => tip(e, text));
  node.addEventListener("pointerleave", () => tip());
  return node;
}
function ticks(low, high, count = 4) {
  if (!(high > low)) return [low];
  const raw = (high - low) / count, power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(m => m * power).find(s => s >= raw);
  const out = [];
  for (let v = Math.ceil(low / step) * step; v <= high + step * 1e-6; v += step) out.push(Math.abs(v) < step * 1e-6 ? 0 : v);
  return out;
}
// A frame with horizontal gridlines; returns the drawing area and the vertical scale.
function frame(width, low, high, percent, log = false, bottom = 34) {
  const height = 216 + bottom, left = 52, right = 10, top = 8;
  const t = v => log ? Math.log(v) : v;
  const y = v => top + (height - top - bottom) * (1 - (t(v) - t(low)) / ((t(high) - t(low)) || 1));
  const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "img" });
  const marks = log ? Array.from({ length: 5 }, (_, i) => Math.exp(t(low) + (t(high) - t(low)) * i / 4)) : ticks(low, high);
  const whole = marks.every(Number.isInteger) && !percent;
  const written = v => whole && Math.abs(v) < 10000 ? String(v) : percent && marks.every(m => Math.abs(m * 100 - Math.round(m * 100)) < 1e-6) ? `${Math.round(v * 100)}%` : shown(v, percent);
  for (const v of marks) {
    root.append(svg("line", { class: "gridline", x1: left, x2: width - right, y1: y(v), y2: y(v) }),
      svg("text", { x: left - 6, y: y(v) + 4, "text-anchor": "end" }, written(v)));
  }
  return { root, y, left, right: width - right, top, base: height - bottom, height };
}
function xLabel(f, x, text, anchor = "middle") { f.root.append(svg("text", { x, y: f.base + 16, "text-anchor": anchor }, text)); }
// A crosshair over a chart with one position per step; `says(i)` gives the lines of the tooltip.
function crosshair(f, width, n, x, says) {
  const cross = svg("line", { class: "axis", x1: 0, x2: 0, y1: f.top, y2: f.base, visibility: "hidden" });
  const area = svg("rect", { x: f.left, y: f.top, width: f.right - f.left, height: f.base - f.top, fill: "transparent" });
  const move = e => {
    const box = f.root.getBoundingClientRect(), px = (e.clientX - box.left) * width / box.width;
    let i = 0;
    for (let k = 1; k < n; k++) if (Math.abs(x(k) - px) < Math.abs(x(i) - px)) i = k;
    cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
    tip(e, says(i).join("\n"));
  };
  area.addEventListener("pointermove", move); area.addEventListener("pointerdown", move);
  area.addEventListener("pointerleave", () => { cross.setAttribute("visibility", "hidden"); tip(); });
  f.root.append(cross, area);
}
function dates(f, width, labels, x) {
  const n = labels.length, count = width < 520 ? 2 : 4;
  for (let k = 0; k <= count; k++) {
    const i = Math.round((n - 1) * k / count);
    xLabel(f, x(i), labels[i].slice(0, 10), k === 0 ? "start" : k === count ? "end" : "middle");
  }
}
function bandChart(g, width) {
  const all = [...Object.values(g.bands).flat(), ...g.series.flatMap(s => s.values)].filter(v => v !== null);
  let low = Math.min(...all), high = Math.max(...all);
  const log = !g.percent && low > 0 && high / low > 4;
  if (high === low) { high += 1; low -= 1; }
  const f = frame(width, low, high, g.percent, log), n = g.x.length;
  const x = i => f.left + (f.right - f.left) * (n > 1 ? i / (n - 1) : 0.5);
  const path = values => values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${f.y(v ?? low).toFixed(1)}`).join("");
  const band = (a, b, opacity) => f.root.append(svg("path", { fill: colour(0), "fill-opacity": opacity,
    d: path(g.bands[b]) + [...g.bands[a].keys()].reverse().map(i => `L${x(i).toFixed(1)} ${f.y(g.bands[a][i] ?? low).toFixed(1)}`).join("") + "Z" }));
  band("p5", "p95", 0.16); band("p25", "p75", 0.28);
  f.root.append(svg("path", { d: path(g.bands.p50), fill: "none", stroke: colour(0), "stroke-width": 1.5, "stroke-dasharray": "5 4" }));
  for (const s of g.series) f.root.append(svg("path", { d: path(s.values), fill: "none", stroke: colour(1), "stroke-width": 2, "stroke-linejoin": "round" }));
  dates(f, width, g.x, x);
  crosshair(f, width, n, x, i => [g.x[i], ...g.series.map(s => `${s.name}: ${shown(s.values[i], g.percent)}`),
    `median: ${shown(g.bands.p50[i], g.percent)}`, `5% to 95%: ${shown(g.bands.p5[i], g.percent)} to ${shown(g.bands.p95[i], g.percent)}`]);
  return f.root;
}
const price = v => v === null ? "—" : Math.abs(v) >= 100 ? v.toFixed(0) : v.toPrecision(4);
function candleChart(g, width) {
  const lows = g.bars.map(b => b[2]), highs = g.bars.map(b => b[1]);
  const spread = Math.max(...highs) - Math.min(...lows) || 1;
  const low = Math.min(...lows) - spread * 0.07, high = Math.max(...highs) + spread * 0.07;
  const f = frame(width, low, high, false), n = g.bars.length, slot = (f.right - f.left) / n;
  const x = i => f.left + slot * (i + 0.5), body = Math.max(Math.min(slot * 0.65, 10), 1);
  g.bars.forEach(([o, h, l, c], i) => {
    const fill = c >= o ? colour(0) : colour(7);
    f.root.append(svg("line", { x1: x(i), x2: x(i), y1: f.y(h), y2: f.y(l), stroke: fill, "stroke-width": 1 }),
      svg("rect", { x: x(i) - body / 2, y: f.y(Math.max(o, c)), width: body, height: Math.max(Math.abs(f.y(o) - f.y(c)), 1), fill }));
  });
  for (const m of g.marks) {
    const [, h, l] = g.bars[m.at], up = m.side === "buy", tipY = up ? f.y(l) + 4 : f.y(h) - 4, far = up ? tipY + 9 : tipY - 9;
    f.root.append(svg("path", { d: `M${x(m.at)} ${tipY}L${x(m.at) - 5} ${far}L${x(m.at) + 5} ${far}Z`, fill: "var(--ink)", stroke: "var(--card)", "stroke-width": 1 }));
  }
  dates(f, width, g.x, x);
  crosshair(f, width, n, x, i => {
    const [o, h, l, c] = g.bars[i];
    return [g.x[i], `open ${price(o)} · close ${price(c)}`, `high ${price(h)} · low ${price(l)}`,
      ...g.marks.filter(m => m.at === i).map(m => `${m.what}: ${m.side} at ${price(m.price)}${m.result === null ? "" : `, trade ${shown(m.result, true)}`}`)];
  });
  return f.root;
}
function xyChart(g, width) {
  const points = g.series.flatMap(s => s.points).filter(p => p[0] !== null && p[1] !== null);
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  const f = frame(width, Math.min(...ys), Math.max(...ys), g.percent);
  const x = v => f.left + 6 + (f.right - f.left - 12) * (v - x0) / ((x1 - x0) || 1);
  g.series.forEach((s, k) => {
    const kept = s.points.filter(p => p[0] !== null && p[1] !== null);
    f.root.append(svg("path", { d: kept.map((p, i) => `${i ? "L" : "M"}${x(p[0])} ${f.y(p[1])}`).join(""), fill: "none", stroke: colour(k), "stroke-width": 1.5 }));
    for (const p of kept) f.root.append(hover(svg("circle", { cx: x(p[0]), cy: f.y(p[1]), r: 4, fill: colour(k), stroke: "var(--card)", "stroke-width": 1 }),
      `${s.name}\n${g.x_name}: ${shown(p[0])}\n${g.y_name}: ${shown(p[1], g.percent)}`));
  });
  for (const v of ticks(x0, x1, width < 420 ? 3 : 5)) xLabel(f, x(v), shown(v));
  return f.root;
}
function lineChart(g, width) {
  const values = g.series.flatMap(s => s.values).filter(v => v !== null);
  let low = Math.min(...values), high = Math.max(...values);
  const log = g.log && low > 0 && high / low > 1.5;
  if (high === low) { high += 1; low -= 1; }
  const f = frame(width, low, high, g.percent, log), n = g.x.length;
  const x = i => f.left + (f.right - f.left) * (n > 1 ? i / (n - 1) : 0.5);
  for (const level of g.levels || []) if (level.value >= low && level.value <= high) {
    f.root.append(svg("line", { class: "axis", x1: f.left, x2: f.right, y1: f.y(level.value), y2: f.y(level.value), "stroke-dasharray": "4 4" }));
    if (level.label) f.root.append(svg("text", { x: f.right, y: f.y(level.value) - 4, "text-anchor": "end" }, level.label));
  }
  g.series.forEach((s, k) => {
    let d = "", pen = "M";
    s.values.forEach((v, i) => { if (v === null) pen = "M"; else { d += `${pen}${x(i).toFixed(1)} ${f.y(v).toFixed(1)}`; pen = "L"; } });
    f.root.append(svg("path", { d, fill: "none", stroke: colour(k), "stroke-width": 2, "stroke-linejoin": "round" }));
  });
  const count = width < 520 ? 2 : 4;
  for (let k = 0; k <= count; k++) {
    const i = Math.round((n - 1) * k / count);
    xLabel(f, x(i), g.x[i].slice(0, 10), k === 0 ? "start" : k === count ? "end" : "middle");
  }
  const cross = svg("line", { class: "axis", x1: 0, x2: 0, y1: f.top, y2: f.base, visibility: "hidden" });
  const area = svg("rect", { x: f.left, y: f.top, width: f.right - f.left, height: f.base - f.top, fill: "transparent" });
  const move = e => {
    const box = f.root.getBoundingClientRect(), px = (e.clientX - box.left) * width / box.width;
    const i = Math.max(0, Math.min(n - 1, Math.round((px - f.left) / (f.right - f.left) * (n - 1))));
    cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
    tip(e, [g.x[i], ...g.series.map(s => `${s.name}: ${shown(s.values[i], g.percent)}`)].join("\n"));
  };
  area.addEventListener("pointermove", move); area.addEventListener("pointerdown", move);
  area.addEventListener("pointerleave", () => { cross.setAttribute("visibility", "hidden"); tip(); });
  f.root.append(cross, area);
  return f.root;
}
// A bar from the baseline to the value, rounded at the data end only.
function bar(x, w, base, end, fill) {
  const r = Math.min(4, w / 2, Math.abs(base - end)), s = end < base ? 1 : -1;
  return svg("path", { d: `M${x} ${base}V${end + s * r}Q${x} ${end} ${x + r} ${end}H${x + w - r}Q${x + w} ${end} ${x + w} ${end + s * r}V${base}Z`, fill });
}
function histogramChart(g, width) {
  const top = Math.max(...g.counts, 1), f = frame(width, 0, top, false);
  let low = g.edges[0], high = g.edges[g.edges.length - 1];
  const mark = g.mark ? g.mark.value : null;
  if (mark !== null) { low = Math.min(low, mark); high = Math.max(high, mark); }
  const x = v => f.left + (f.right - f.left) * (v - low) / ((high - low) || 1);
  g.counts.forEach((c, i) => {
    const a = x(g.edges[i]), b = x(g.edges[i + 1]), total = g.counts.reduce((p, q) => p + q, 0);
    if (c) f.root.append(bar(a + 1, Math.max(b - a - 2, 1), f.base, f.y(c), colour(0)));
    f.root.append(hover(svg("rect", { x: a, y: f.top, width: Math.max(b - a, 1), height: f.base - f.top, fill: "transparent" }),
      `${shown(g.edges[i], g.percent)} to ${shown(g.edges[i + 1], g.percent)}\n${c} of ${total}`));
  });
  for (const v of ticks(low, high, width < 420 ? 3 : 5)) xLabel(f, x(v), shown(v, g.percent));
  f.root.append(svg("line", { class: "axis", x1: f.left, x2: f.right, y1: f.base, y2: f.base }));
  if (mark !== null) {
    const at = x(mark), after = at > (f.left + f.right) / 2;
    f.root.append(svg("line", { x1: at, x2: at, y1: f.top, y2: f.base, stroke: "var(--ink)", "stroke-width": 2 }),
      svg("text", { x: at + (after ? -6 : 6), y: f.top + 12, "text-anchor": after ? "end" : "start", class: "cell-text" }, `${g.mark.label}: ${shown(mark, g.percent)}`));
  }
  return f.root;
}
function barChart(g, width) {
  const values = g.series.flatMap(s => s.values).filter(v => v !== null);
  let low = Math.min(0, ...values), high = Math.max(0, ...values);
  if (high === low) high = low + 1;
  const n = g.categories.length, longest = Math.max(...g.categories.map(c => c.length));
  const tilted = longest * 6.5 > (width - 62) / n;  // names that do not fit side by side are slanted
  const f = frame(width, low, high, g.percent, false, tilted ? 34 + Math.min(longest, 12) * 3.6 : 34), slot = (f.right - f.left) / n;
  const w = Math.max(Math.min((slot - 4) / g.series.length - 2, 24), 2);
  g.categories.forEach((name, i) => {
    const start = f.left + slot * i + (slot - (w + 2) * g.series.length) / 2;
    g.series.forEach((s, k) => { if (s.values[i] !== null) f.root.append(bar(start + k * (w + 2), w, f.y(0), f.y(s.values[i]), colour(k))); });
    f.root.append(hover(svg("rect", { x: f.left + slot * i, y: f.top, width: slot, height: f.base - f.top, fill: "transparent" }),
      [name, ...g.series.map(s => `${s.name}: ${shown(s.values[i], g.percent)}`)].join("\n")));
    const every = Math.ceil(14 / slot), at = f.left + slot * (i + 0.5), text = name.length > 12 ? name.slice(0, 11) + "…" : name;
    if (i % every !== 0) return;
    if (!tilted) xLabel(f, at, text);
    else f.root.append(svg("text", { x: at, y: f.base + 12, "text-anchor": "end", transform: `rotate(-38 ${at} ${f.base + 12})` }, text));
  });
  f.root.append(svg("line", { class: "axis", x1: f.left, x2: f.right, y1: f.y(0), y2: f.y(0) }));
  return f.root;
}
function heatmapChart(g, width) {
  const left = 62, top = 6, nx = g.x.length, ny = g.y.length, cw = (width - left - 6) / nx, ch = Math.max(Math.min(44, 220 / ny), 14);
  const height = top + ch * ny + 40;
  const root = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "img" });
  const found = g.values.flat().filter(v => v !== null);
  const span = Math.max(...found.map(Math.abs), 1e-9), least = Math.min(...found);
  g.values.forEach((row, j) => {
    root.append(svg("text", { x: left - 6, y: top + ch * (j + 0.5) + 4, "text-anchor": "end" }, g.y[j]));
    row.forEach((v, i) => {
      const share = v === null ? 0 : g.sequential ? (v - least) / ((Math.max(...found) - least) || 1) : Math.abs(v) / span;
      const strength = Math.round(share * 75);
      const fill = v === null ? "none" : `color-mix(in oklab, var(${v < 0 ? "--neg" : "--pos"}) ${strength}%, var(--mid))`;
      const cell = svg("rect", { x: left + cw * i + 1, y: top + ch * j + 1, width: Math.max(cw - 2, 1), height: Math.max(ch - 2, 1), rx: 3, fill });
      root.append(hover(cell, `${g.x_name} ${g.x[i]}, ${g.y_name} ${g.y[j]}\n${shown(v, g.percent)}`));
      if (cw >= 38 && ch >= 18) root.append(hover(svg("text", { x: left + cw * (i + 0.5), y: top + ch * (j + 0.5) + 4, "text-anchor": "middle", class: "cell-text" }, shown(v, g.percent)),
        `${g.x_name} ${g.x[i]}, ${g.y_name} ${g.y[j]}\n${shown(v, g.percent)}`));
    });
  });
  g.x.forEach((v, i) => { if (i % Math.ceil(34 / cw) === 0) root.append(svg("text", { x: left + cw * (i + 0.5), y: top + ch * ny + 15, "text-anchor": "middle" }, v)); });
  root.append(svg("text", { x: left + (width - left) / 2, y: height - 6, "text-anchor": "middle" }, `${g.x_name} (across) · ${g.y_name} (down)`));
  return root;
}
// The numbers behind a chart, for reading without colour or pointer.
function chartTable(g) {
  if (g.type === "band") return [["Step", ...g.series.map(s => s.name), "5%", "25%", "median", "75%", "95%"],
    g.x.map((d, i) => [d, ...g.series.map(s => shown(s.values[i], g.percent)), ...["p5", "p25", "p50", "p75", "p95"].map(k => shown(g.bands[k][i], g.percent))])];
  if (g.type === "candles") return [["Date", "Open", "High", "Low", "Close", "Trades"],
    g.x.map((d, i) => [d, ...g.bars[i].map(price), g.marks.filter(m => m.at === i).map(m => `${m.what} ${m.side}`).join(", ")])];
  if (g.type === "xy") return [["", g.x_name, g.y_name], g.series.flatMap(s => s.points.map(p => [s.name, shown(p[0]), shown(p[1], g.percent)]))];
  if (g.type === "line") return [["Date", ...g.series.map(s => s.name)], g.x.map((d, i) => [d, ...g.series.map(s => shown(s.values[i], g.percent))])];
  if (g.type === "histogram") return [["From", "To", "Count"], g.counts.map((c, i) => [shown(g.edges[i], g.percent), shown(g.edges[i + 1], g.percent), c])];
  if (g.type === "bars") return [["", ...g.series.map(s => s.name)], g.categories.map((c, i) => [c, ...g.series.map(s => shown(s.values[i], g.percent))])];
  return [[`${g.y_name} \\ ${g.x_name}`, ...g.x], g.y.map((v, j) => [v, ...g.values[j].map(c => shown(c, g.percent))])];
}
const DRAW = { band: bandChart, candles: candleChart, xy: xyChart, line: lineChart, histogram: histogramChart, bars: barChart, heatmap: heatmapChart };
// Puts the chart inside `box`, at the width it really has, so that text keeps its size on a phone.
function drawChart(g, box) {
  const width = Math.max(Math.round(box.clientWidth), 260);
  box.replaceChildren(DRAW[g.type](g, width));
}
