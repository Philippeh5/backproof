"use strict";
const $ = s => document.querySelector(s);
// Everything shown comes from files and strategy code: it is only ever inserted as text.
function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === false || v === null || v === undefined) continue;
    if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else n.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k !== null && k !== undefined && k !== false) n.append(k);
  return n;
}
async function api(path, body) {
  const options = body ? { method: "POST", headers: { "Content-Type": "application/json", "X-Backproof": "1" }, body: JSON.stringify(body) } : undefined;
  const r = await fetch(path, options), j = await r.json();
  if (!r.ok) throw new Error(j.error || r.status);
  return j;
}
const plain = t => t.replace(/\*\*([^*]+)\*\*/g, "$1").replace(/`([^`]+)`/g, "$1");
function table(head, rows) {
  return el("div", { class: "wrap" }, el("table", {}, el("tr", {}, head.map(c => el("th", {}, c))), rows.map(r => el("tr", {}, r.map(c => el("td", {}, c))))));
}
function markdown(text) {
  const box = el("div"), lines = text.split("\n");
  for (let i = 0; i < lines.length; i++) {
    if (lines[i].startsWith("|")) {
      const rows = [];
      while (i < lines.length && lines[i].startsWith("|")) rows.push(lines[i++].split("|").slice(1, -1).map(c => plain(c.trim())));
      i--;
      box.append(table(rows[0], rows.slice(2)));
    } else if (lines[i].trim()) box.append(el("p", {}, plain(lines[i])));
  }
  return box;
}

/* ---------- the run form ---------- */
const COMMANDS = [["validate", "Validate: try to break it"], ["backtest", "Backtest"], ["stress", "Stress report"], ["compare", "Compare strategies"],
  ["optimize", "Optimize"], ["walk-forward", "Walk-forward"], ["overfit", "Overfitting probability"], ["ml", "ML walk-forward"], ["ml-cv", "ML cross-validation"]];
const SEVERAL = ["validate", "backtest", "optimize", "walk-forward", "overfit"];
let overview;
function field(label, id, options, multiple = false, selected = []) {
  return el("label", {}, label, el("select", { id, multiple, size: multiple ? Math.min(options.length, 5) : null },
    options.map(([v, t]) => el("option", { value: v, selected: selected.includes(v) }, t))));
}
function buildForm(keep = {}) {
  const command = keep.command || "validate";
  const multiOk = SEVERAL.includes(command);
  const names = overview.strategies.filter(s => multiOk || !s.multi).map(s => [s.name, s.multi ? `${s.name} (several markets)` : s.name]);
  const picked = names.some(n => n[0] === keep.strategy) ? keep.strategy : names.some(n => n[0] === "SmaCross") ? "SmaCross" : (names[0] || [""])[0];
  const several = multiOk && overview.strategies.some(s => s.name === picked && s.multi);
  const symbols = overview.data.map(d => [d.symbol, `${d.symbol} (${d.rows} bars)`]);
  const parts = [field("Command", "command", COMMANDS, false, [command])];
  if (command === "ml" || command === "ml-cv") parts.push(field("Models", "models", overview.models.map(m => [m, m]), true, ["ridge", "logistic"]));
  else if (command === "compare") parts.push(field("Strategies", "strategies", names, true, names.slice(0, 2).map(n => n[0])));
  else parts.push(field("Strategy", "strategy", names, false, [picked]));
  if (several) parts.push(field("Markets (choose at least two)", "symbols", symbols, true, symbols.filter(s => /^DEMO_/.test(s[0])).map(s => s[0])));
  else parts.push(field("Data", "symbol", symbols, false, [keep.symbol || overview.default_symbol]));
  if (!several && ["validate", "backtest", "stress"].includes(command)) parts.push(field("Finer data (optional)", "detail", [["", "none"], ...symbols], false, [keep.detail || ""]));
  const about = overview.strategies.find(s => s.name === picked);
  if (about && about.doc && !["compare", "ml", "ml-cv"].includes(command)) parts.push(el("p", { class: "soft" }, about.doc));
  parts.push(el("button", { class: "main", type: "submit" }, "Run"));
  $("#form").replaceChildren(...parts);
  const again = () => buildForm({ command: $("#command").value, symbol: $("#symbol") ? $("#symbol").value : undefined,
    strategy: $("#strategy") ? $("#strategy").value : undefined });
  $("#command").addEventListener("change", again);
  if ($("#strategy")) $("#strategy").addEventListener("change", again);
}
const chosen = id => [...$("#" + id).selectedOptions].map(o => o.value);
const rebuild = () => buildForm({ command: $("#command") ? $("#command").value : undefined, symbol: $("#symbol") ? $("#symbol").value : undefined,
  strategy: $("#strategy") ? $("#strategy").value : undefined });
function buildDownload() {
  const bars = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"];
  $("#download").replaceChildren(
    field("Exchange", "dl-exchange", overview.exchanges.map(e => [e, e]), false, [overview.exchange]),
    el("label", {}, "Pairs (separated by commas)", el("input", { type: "text", id: "dl-pairs", placeholder: "BTC/USDT, ETH/USDT", value: "BTC/USDT" })),
    field("Bar lengths", "dl-bars", bars.map(b => [b, b]), true, ["1d"]),
    el("label", {}, "Last days", el("input", { type: "number", id: "dl-days", min: 1, max: 3650, value: 365 })),
    el("label", {}, el("span", {}, el("input", { type: "checkbox", id: "dl-futures" }), " perpetual futures (pairs like BTC/USDT:USDT)")),
    el("button", { class: "main", type: "submit" }, "Download"));
}
$("#download").addEventListener("submit", async e => {
  e.preventDefault();
  const body = { command: "download-data", exchange: $("#dl-exchange").value, pairs: $("#dl-pairs").value.split(/[\s,]+/).filter(Boolean),
    timeframes: chosen("dl-bars"), days: Number.parseInt($("#dl-days").value, 10), futures: $("#dl-futures").checked };
  try { $("#download-error").textContent = ""; await api("/api/run", body); poll(); } catch (err) { $("#download-error").textContent = err.message; }
});
$("#form").addEventListener("submit", async e => {
  e.preventDefault();
  const body = { command: $("#command").value };
  if ($("#symbol")) body.symbol = $("#symbol").value;
  if ($("#symbols")) body.symbols = chosen("symbols");
  if ($("#strategy")) body.strategy = $("#strategy").value;
  if ($("#strategies")) body.strategies = chosen("strategies");
  if ($("#models")) body.models = chosen("models");
  if ($("#detail") && $("#detail").value) body.detail = $("#detail").value;
  try { $("#error").textContent = ""; const job = await api("/api/run", body); watched = job.id; poll(); } catch (err) { $("#error").textContent = err.message; }
});

/* ---------- the strategy form: backtest, hyperopt, ai (run here) and trade (a command to paste) ---------- */
const MODES = [["backtest", "Backtest (pairs)"], ["hyperopt", "Hyperopt"], ["ai", "AI model"], ["trade", "Trade (command only)"]];
async function buildSform(keep = {}) {
  const mode = keep.mode || "backtest";
  const names = overview.strategies.filter(s => !s.multi).map(s => [s.name, s.name]);
  const strat = mode === "ai" ? "AdaptiveModel" : (names.some(n => n[0] === keep.strategy) ? keep.strategy : (names[0] || [""])[0]);
  const spec = await api(`/api/form?mode=${mode}&strategy=${encodeURIComponent(strat)}`);
  const input = (id, label, def, source) => el("label", {}, label, el("input", { type: "text", id, placeholder: def === null || def === undefined ? "" : `${Array.isArray(def) ? def.join(" ") : def}${source ? ` (${source})` : ""}` }));
  const parts = [field("Mode", "sf-mode", MODES, false, [mode])];
  if (mode !== "ai") parts.push(field("Strategy", "sf-strategy", names, false, [strat]));
  for (const f of spec.fields) {
    if (f.kind === "bool") { if (f.name !== "live") parts.push(el("label", {}, el("span", {}, el("input", { type: "checkbox", id: "sf-" + f.name }), ` ${f.label}`))); continue; }
    parts.push(input("sf-" + f.name, f.label, f.default, f.source));
  }
  const more = el("details", {}, el("summary", {}, "Exits and parameters of the strategy"));
  for (const e of spec.exits) more.append(input("sf-exit-" + e.name, e.name, e.default, e.source));
  for (const p of spec.params) more.append(input("sf-param-" + p.name, p.name, p.default, p.source));
  parts.push(more);
  if (mode === "trade") parts.push(el("button", { class: "main", type: "submit", "data-do": "command" }, "Show the command"));
  else parts.push(el("button", { class: "main", type: "submit", "data-do": "run" }, "Run"), el("button", { type: "submit", "data-do": "command" }, "Show the command"));
  $("#sform").replaceChildren(...parts);
  const again = () => buildSform({ mode: $("#sf-mode").value, strategy: $("#sf-strategy") ? $("#sf-strategy").value : undefined }).catch(e => { $("#sform-error").textContent = e.message; });
  $("#sf-mode").addEventListener("change", again);
  if ($("#sf-strategy")) $("#sf-strategy").addEventListener("change", again);
  $("#sform").dataset.fields = JSON.stringify(spec.fields.filter(f => f.kind !== "bool" || f.name !== "live").map(f => [f.name, f.kind]));
  $("#sform").dataset.exits = JSON.stringify(spec.exits.map(e => e.name));
  $("#sform").dataset.params = JSON.stringify(spec.params.map(p => [p.name, p.kind]));
}
$("#sform").addEventListener("submit", async e => {
  e.preventDefault();
  const values = {}, get = id => $("#" + id) ? $("#" + id).value.trim() : "";
  for (const [name, kind] of JSON.parse($("#sform").dataset.fields)) {
    if (kind === "bool") { if ($("#sf-" + name) && $("#sf-" + name).checked) values[name] = true; continue; }
    if (get("sf-" + name)) values[name] = get("sf-" + name);
  }
  for (const name of JSON.parse($("#sform").dataset.exits)) if (get("sf-exit-" + name)) values["exit." + name] = get("sf-exit-" + name);
  for (const [name, kind] of JSON.parse($("#sform").dataset.params)) if (get("sf-param-" + name)) values["param." + name] = kind === "bool" ? get("sf-param-" + name).toLowerCase() === "true" : kind === "text" ? get("sf-param-" + name) : Number(get("sf-param-" + name));
  const body = { mode: get("sf-mode"), strategy: get("sf-strategy") || undefined, values };
  const go = e.submitter && e.submitter.dataset.do === "run";
  try {
    $("#sform-error").textContent = "";
    if (go) { const job = await api("/api/run", { ...body, command: "form" }); watched = job.id; $("#sform-command").hidden = true; poll(); }
    else { const made = await api("/api/form-command", body); $("#sform-command").textContent = made.command; $("#sform-command").hidden = false; }
  } catch (err) { $("#sform-error").textContent = err.message; }
});

/* ---------- a report ---------- */
const KINDS = { backtest: "Backtest", validate: "Validation", stress: "Stress report", compare: "Comparison", optimize: "Parameter search",
  walkforward: "Walk-forward", overfit: "Overfitting", ml: "ML walk-forward", mlcv: "ML cross-validation", pairs: "Pairs", var: "Value at Risk",
  regimes: "Regimes", kelly: "Kelly criterion", frontier: "Efficient frontier", kalman: "Kalman hedge ratio", paper: "Paper trading", garch: "Volatility", portfolio: "Portfolios", surface: "Volatility surface", cointegration: "Cointegration", hedge: "Hedging" };
const label = name => { const [kind, ...rest] = name.split("_"); return [KINDS[kind] || kind, rest.join(" ")]; };
const percent = v => v === null || v === undefined ? "—" : `${v > 0 ? "+" : ""}${(v * 100).toFixed(1)}%`;
const fixed = v => v === null || v === undefined ? "—" : v.toFixed(2);
const MARK = { pass: "✓", yes: "✓", fail: "✕", fragile: "✕", rejected: "✕", warn: "!", no: "!" };
const badge = (status, text) => el("span", { class: `badge ${status}` }, MARK[status] ? `${MARK[status]} ` : "", text || status.toUpperCase());
let charts = [];  // [description, element] of the report on screen, redrawn when the width changes
function chartBlock(g) {
  const box = el("div", { class: "chart" });
  charts.push([g, box]);
  const entry = (text, i, opacity = 1) => el("span", {}, svg("svg", { width: 14, height: g.type === "band" && opacity < 1 ? 10 : 4, viewBox: "0 0 14 10", preserveAspectRatio: "none" },
    svg("rect", { width: 14, height: 10, rx: 2, fill: colour(i), "fill-opacity": opacity })), text);
  const names = g.type === "band" ? [entry(g.series[0].name, 1), entry("median", 0), entry("25% to 75%", 0, 0.45), entry("5% to 95%", 0, 0.2)]
    : g.series && g.series.length > 1 ? g.series.map((s, i) => entry(s.name, i)) : null;
  const legend = names ? el("div", { class: "legend" }, names) : null;
  const data = el("details", {}, el("summary", {}, "Numbers"));
  data.addEventListener("toggle", () => { if (data.open && data.children.length === 1) data.append(table(...chartTable(g))); });
  return [el("h3", {}, g.title), legend, box, g.note ? el("p", { class: "soft" }, g.note) : null, data];
}
const card = (...kids) => el("div", { class: "card" }, ...kids);
function tiles(d) {
  const m = d.metrics || d.unseen;
  if (!m || m.sharpe === undefined) return null;
  const items = [["Total return", percent(m.return)], ["Per year", percent(m.cagr)], ["Sharpe", fixed(m.sharpe)], ["Max drawdown", percent(m.max_drawdown)], ["Calmar", fixed(m.calmar)]];
  if (d.closed_trades !== undefined) items.push(["Closed trades", String(d.closed_trades)],
    ["Win rate", d.win_rate === null ? "—" : `${(d.win_rate * 100).toFixed(0)}%`], ["Profit factor", fixed(d.profit_factor)]);
  if (d.round_trips !== undefined) items.push(["Closed trades", String(d.round_trips)],
    ["Win rate", d.win_rate === null ? "—" : `${(d.win_rate * 100).toFixed(0)}%`], ["Profit factor", fixed(d.profit_factor)]);
  return el("div", { class: "tiles" }, items.map(([k, v]) => el("div", { class: "tile" }, el("span", {}, k), el("b", {}, v))));
}
function view(r) {
  const d = r.data || {}, graphs = [...(d.charts || [])], parts = [];
  const [kind, about] = label(r.name);
  parts.push(el("div", { class: "title" }, el("h2", {}, d.strategy ? `${kind}: ${d.strategy}` : kind),
    el("span", { class: "soft" }, [d.symbol || about, d.start && `${d.start} to ${d.end}`].filter(Boolean).join(" · "))));
  if (d.verdict) {
    parts.push(el("div", { class: `banner ${d.verdict === "rejected" ? "rejected" : ""}` }, el("strong", {}, d.verdict === "rejected" ? "✕ Rejected" : "Not rejected"),
      el("p", {}, d.verdict === "rejected" ? `Failed: ${d.failed.join(", ").replaceAll("_", " ")}.` : "These checks did not break it. That does not show it will make money.")));
  }
  if (d.valid === false) parts.push(el("div", { class: "banner rejected" }, el("strong", {}, "✕ Invalid"), el("p", {}, d.causality.summary)));
  parts.push(tiles(d));
  if (d.verdict && d.checks) {
    parts.push(el("div", { class: "grid" }, d.checks.map(c => {
      const at = graphs.findIndex(g => g.check === c.check);
      const mine = at < 0 ? [] : graphs.filter(g => g.check === c.check);
      for (const g of mine) graphs.splice(graphs.indexOf(g), 1);
      return card(el("div", { class: "title" }, badge(c.status, { skipped: "SKIPPED", "n/a": "N/A" }[c.status]), el("h3", {}, c.check.replaceAll("_", " "))),
        el("p", {}, c.summary), mine.flatMap(chartBlock));
    })));
  }
  if (d.rules_of_thumb) {
    const answer = (title, found) => card(el("div", { class: "title" }, found.status ? badge(found.status) : null, el("h3", {}, title)), el("p", {}, found.summary));
    parts.push(el("div", { class: "grid" }, answer("Nearby settings", d.settings), answer("Order of the trades", d.trade_order), answer("Market regimes", d.regimes),
      card(el("h3", {}, "Rules of thumb"), d.rules_of_thumb.map(x => el("p", {}, badge(x.met ? "yes" : "no", x.met ? "MET" : "NOT MET"), ` ${x.rule}: ${x.found}`)),
        el("p", { class: "soft" }, "Meeting them proves little. These figures are not a verdict."))));
  }
  if (graphs.length) parts.push(el("div", { class: "grid" }, graphs.map(g => card(chartBlock(g)))));
  const text = markdown(r.text), picture = r.picture ? el("img", { class: "picture", src: `${r.picture}?${Date.now()}`, alt: r.name }) : null;
  if ((d.charts || []).length) parts.push(card(el("details", {}, el("summary", {}, "Full text report"), text)));
  else parts.push(card(text, picture));
  return parts.filter(Boolean);
}
const redraw = () => charts.forEach(([g, box]) => drawChart(g, box));
let current = null, resizing;
async function show(name, scroll = true) {
  const r = await api("/api/report?name=" + encodeURIComponent(name));
  current = name;
  charts = [];
  tip();
  $("#report").replaceChildren(...view(r));
  redraw();
  for (const b of document.querySelectorAll("#reports button")) b.setAttribute("aria-current", String(b.dataset.name === name));
  if (scroll && window.innerWidth <= 820) $("#report").scrollIntoView({ behavior: "smooth" });
}
window.addEventListener("resize", () => { clearTimeout(resizing); resizing = setTimeout(redraw, 150); });
window.addEventListener("scroll", () => tip(), { passive: true });

/* ---------- lists ---------- */
async function refresh() {
  overview = await api("/api/overview");
  $("#dir").textContent = overview.directory;
  $("#dir").hidden = false;
  $("#reports").replaceChildren(...overview.reports.map(n => {
    const [kind, about] = label(n);
    return el("button", { type: "button", "data-name": n, "aria-current": String(n === current), onclick: () => show(n) }, kind, el("small", {}, about));
  }));
  if (!overview.reports.length) {
    $("#reports").replaceChildren(el("p", { class: "soft" }, "No report yet."));
    $("#report").replaceChildren(el("div", { class: "card" }, el("h2", {}, "Nothing to show yet"),
      el("p", {}, "Choose a strategy and a data file, then press Run. Validate is the one that tries to break a result.")));
  }
  const broken = Object.entries(overview.errors).map(([f, why]) => `${f} did not load: ${why}`);
  if (broken.length) $("#error").textContent = broken.join(" · ");
}
let timer, finished = -1, watched = null;
const reportOf = j => j.result && j.result.report ? j.result.report.split(/[\\/]/).pop().replace(/\.(md|json)$/, "") : null;
async function poll() {
  clearTimeout(timer);
  const jobs = await api("/api/jobs");
  $("#runs").hidden = !jobs.length;
  $("#jobs").replaceChildren(...jobs.slice(0, 5).map(j => el("div", { class: "card" },
    el("div", { class: "title" }, badge(j.state === "done" ? "pass" : j.state, j.state.toUpperCase()), reportOf(j) ? el("button", { type: "button", onclick: () => show(reportOf(j)) }, "Open report") : null),
    el("div", { class: "soft" }, j.command), j.result && j.result.error ? el("p", { class: "bad" }, j.result.error) : null,
    Array.isArray(j.result) ? el("p", {}, `${j.result.length} file(s) up to date: ${j.result.map(r => `${r.pair} ${r.timeframe} (+${r.added})`).join(", ")}`) : null)));
  const count = jobs.filter(j => !["waiting", "running"].includes(j.state)).length;
  if (count !== finished) { finished = count; await refresh(); if (overview) rebuild(); }
  const mine = jobs.find(j => j.id === watched);
  if (mine && reportOf(mine)) { watched = null; await show(reportOf(mine)); if (window.go) window.go("results"); }
  if (count !== jobs.length) timer = setTimeout(poll, 1500);
}
window.ready = (async () => {
  await refresh();
  buildForm();
  buildDownload();
  buildSform().catch(e => { $("#sform-error").textContent = e.message; });
  if (overview.reports.length) await show(overview.reports[0], false);
  await poll();
})();
window.ready.catch(e => { $("#error").textContent = e.message; });
