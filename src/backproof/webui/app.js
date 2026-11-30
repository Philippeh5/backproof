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
function markdown(text) {
  const box = el("div"), lines = text.split("\n");
  for (let i = 0; i < lines.length; i++) {
    if (lines[i].startsWith("|")) {
      const rows = [];
      while (i < lines.length && lines[i].startsWith("|")) rows.push(lines[i++].split("|").slice(1, -1).map(c => c.trim()));
      i--;
      box.append(el("div", { class: "wrap" }, el("table", {}, el("tr", {}, rows[0].map(c => el("th", {}, plain(c)))),
        rows.slice(2).map(r => el("tr", {}, r.map(c => el("td", { class: c === "FAIL" ? "bad" : c === "PASS" ? "good" : null }, plain(c))))))));
    } else if (lines[i].trim()) box.append(el("p", {}, plain(lines[i])));
  }
  return box;
}
const COMMANDS = [["validate", "Validate"], ["backtest", "Backtest"], ["compare", "Compare"], ["optimize", "Optimize"], ["walk-forward", "Walk-forward"], ["overfit", "Overfitting probability"], ["ml", "ML walk-forward"], ["ml-cv", "ML cross-validation"]];
let overview;
function field(label, id, options, multiple = false, selected = []) {
  return el("label", {}, label, el("select", { id, multiple, size: multiple ? Math.min(options.length, 5) : null },
    options.map(([v, t]) => el("option", { value: v, selected: selected.includes(v) }, t))));
}
function buildForm(keep = {}) {
  const command = keep.command || "validate";
  const multiOk = ["validate", "backtest", "optimize", "walk-forward", "overfit"].includes(command);
  const names = overview.strategies.filter(s => multiOk || !s.multi).map(s => [s.name, s.multi ? `${s.name} (several markets)` : s.name]);
  const picked = names.some(n => n[0] === keep.strategy) ? keep.strategy : "SmaCross";
  const several = multiOk && overview.strategies.some(s => s.name === picked && s.multi);
  const symbols = overview.data.map(d => [d.symbol, `${d.symbol} (${d.rows} bars)`]);
  const parts = [field("Command", "command", COMMANDS, false, [command])];
  if (command === "ml" || command === "ml-cv") parts.push(field("Models", "models", overview.models.map(m => [m, m]), true, ["ridge", "logistic"]));
  else if (command === "compare") parts.push(field("Strategies", "strategies", names, true, names.slice(0, 2).map(n => n[0])));
  else parts.push(field("Strategy", "strategy", names, false, [picked]));
  if (several) parts.push(field("Markets (choose at least two)", "symbols", symbols, true, symbols.filter(s => /^DEMO_/.test(s[0])).map(s => s[0])));
  else parts.push(field("Data", "symbol", symbols, false, [keep.symbol || overview.default_symbol]));
  if (!several && (command === "validate" || command === "backtest")) parts.push(field("Finer data (optional)", "detail", [["", "none"], ...symbols], false, [keep.detail || ""]));
  parts.push(el("button", { class: "main", type: "submit" }, "Run"));
  $("#form").replaceChildren(...parts);
  const again = () => buildForm({ command: $("#command").value, symbol: $("#symbol") ? $("#symbol").value : undefined,
    strategy: $("#strategy") ? $("#strategy").value : undefined });
  $("#command").addEventListener("change", again);
  if ($("#strategy")) $("#strategy").addEventListener("change", again);
}
const chosen = id => [...$("#" + id).selectedOptions].map(o => o.value);
$("#form").addEventListener("submit", async e => {
  e.preventDefault();
  const body = { command: $("#command").value };
  if ($("#symbol")) body.symbol = $("#symbol").value;
  if ($("#symbols")) body.symbols = chosen("symbols");
  if ($("#strategy")) body.strategy = $("#strategy").value;
  if ($("#strategies")) body.strategies = chosen("strategies");
  if ($("#models")) body.models = chosen("models");
  if ($("#detail") && $("#detail").value) body.detail = $("#detail").value;
  try { $("#error").textContent = ""; await api("/api/run", body); poll(); } catch (err) { $("#error").textContent = err.message; }
});
async function show(name) {
  const r = await api("/api/report?name=" + encodeURIComponent(name));
  $("#report").replaceChildren(el("h2", {}, r.name), markdown(r.text), r.picture ? el("img", { src: r.picture + "?" + Date.now(), alt: r.name }) : "");
  $("#report").hidden = false;
  $("#report").scrollIntoView({ behavior: "smooth" });
}
async function refresh() {
  overview = await api("/api/overview");
  $("#dir").textContent = overview.directory;
  $("#reports").replaceChildren(...overview.reports.map(n => el("button", { onclick: () => show(n) }, n)));
  const broken = Object.entries(overview.errors).map(([f, why]) => `${f} did not load: ${why}`);
  if (broken.length) $("#error").textContent = broken.join(" · ");
}
let timer, finished = -1;
async function poll() {
  clearTimeout(timer);
  const jobs = await api("/api/jobs");
  $("#jobs").replaceChildren(...jobs.map(j => el("div", { class: "card" }, el("strong", { class: j.state === "done" ? "good" : j.state === "failed" || j.state === "rejected" ? "bad" : null }, j.state),
    el("div", { class: "soft" }, j.command),
    j.result && j.result.error ? el("p", { class: "bad" }, j.result.error) : null,
    j.result && j.result.verdict ? el("p", {}, `${j.result.verdict}${j.result.failed.length ? ": " + j.result.failed.join(", ") : ""}`) : null,
    j.result && j.result.report ? el("button", { onclick: () => show(j.result.report.split(/[\\/]/).pop().replace(/\.md$/, "")) }, "Open report") : null)));
  const count = jobs.filter(j => !["waiting", "running"].includes(j.state)).length;
  if (count !== finished) { finished = count; await refresh(); }
  if (count !== jobs.length) timer = setTimeout(poll, 1500);
}
(async () => { await refresh(); buildForm(); await poll(); })().catch(e => { $("#error").textContent = e.message; });
