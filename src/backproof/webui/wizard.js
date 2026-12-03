"use strict";
/* Start, Build a strategy, Run (step by step), Guide. Everything shown is inserted as text; nothing here can start a trade. */
const VIEWS = [["start", "Start"], ["build", "Build a strategy"], ["run", "Run"], ["results", "Results"], ["advanced", "All checks"], ["help", "Guide"]];
let settingsInfo = null, here = "start";
function listen(node, type, fn) { node.addEventListener(type, fn); return node; }
function button(text, onclick, cls = "") { return el("button", { type: "button", class: cls, onclick }, text); }
function labelled(text, input, hint) { return el("label", {}, text, input, hint ? el("small", { class: "soft" }, hint) : null); }
function fail(e, target = "#error") { $(target).textContent = e.message || String(e); }
function say(target, text, good = true) { $(target).textContent = text; $(target).className = good ? "soft" : "bad"; }

/* ---------- router ---------- */
function drawNav() {
  $("#nav").replaceChildren(...VIEWS.map(([id, name]) => el("a", { href: `#/${id}`, "aria-current": id === here ? "page" : null }, name)));
}
function go(view, sub) {
  here = VIEWS.some(v => v[0] === view) ? view : "start";
  for (const [id] of VIEWS) $("#v-" + id).hidden = id !== here;
  $("#error").textContent = "";
  drawNav();
  const target = `#/${here}${sub ? "/" + sub : ""}`;
  if (location.hash !== target) history.replaceState(null, "", target);
  if (here === "help") showHelp(sub || "start");
  if (here === "build") drawBuild();
  if (here === "run") drawRun();
  if (here === "start") drawStart();
  window.scrollTo(0, 0);
}
window.go = go;
window.addEventListener("hashchange", () => { const [, view, sub] = location.hash.split("/"); go(view, sub); });
document.addEventListener("click", e => { const b = e.target.closest("[data-go]"); if (b) go(b.dataset.go); });

/* ---------- richer markdown for the guide ---------- */
function inline(text) {
  const out = [];
  for (const part of text.split(/(`[^`]+`|\*\*[^*]+\*\*|\*[^*\s][^*]*\*)/)) {
    if (part.startsWith("`")) out.push(el("code", {}, part.slice(1, -1)));
    else if (part.startsWith("**")) out.push(el("strong", {}, part.slice(2, -2)));
    else if (part.startsWith("*") && part.length > 2) out.push(el("em", {}, part.slice(1, -1)));
    else if (part) out.push(part);
  }
  return out;
}
function prose(text) {
  const box = el("div"), lines = text.split("\n");
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.startsWith("```")) {
      const code = []; i++;
      while (i < lines.length && !lines[i].startsWith("```")) code.push(lines[i++]);
      box.append(el("pre", {}, el("code", {}, code.join("\n"))));
    } else if (line.startsWith("|")) {
      const rows = [];
      while (i < lines.length && lines[i].startsWith("|")) rows.push(lines[i++].split("|").slice(1, -1).map(c => c.trim()));
      i--;
      box.append(el("div", { class: "wrap" }, el("table", {}, el("tr", {}, rows[0].map(c => el("th", {}, inline(c)))), rows.slice(2).map(r => el("tr", {}, r.map(c => el("td", {}, inline(c))))))));
    } else if (/^#{1,3} /.test(line)) {
      const level = line.match(/^#+/)[0].length;
      box.append(el("h" + level, {}, inline(line.replace(/^#+ /, ""))));
    } else if (/^[-*] /.test(line) || /^\d+\. /.test(line)) {
      const ordered = /^\d+\. /.test(line), items = [];
      while (i < lines.length && (ordered ? /^\d+\. /.test(lines[i]) : /^[-*] /.test(lines[i]))) items.push(el("li", {}, inline(lines[i++].replace(/^([-*]|\d+\.) /, ""))));
      i--;
      box.append(el(ordered ? "ol" : "ul", {}, items));
    } else if (line.trim()) box.append(el("p", {}, inline(line)));
  }
  return box;
}
async function showHelp(name) {
  try {
    const page = await api("/api/help?name=" + encodeURIComponent(name));
    $("#help-list").replaceChildren(...page.pages.map(p => el("button", { type: "button", class: "help-link", "aria-current": String(p === page.name), onclick: () => go("help", p) }, p[0].toUpperCase() + p.slice(1))));
    $("#help-text").replaceChildren(prose(page.text));
  } catch (e) { fail(e); }
}

/* ---------- start: settings, candles, keys ---------- */
async function drawStart() {
  try { settingsInfo = await api("/api/settings"); } catch (e) { return fail(e); }
  const s = settingsInfo.settings;
  const exchange = el("select", { id: "st-exchange" }, settingsInfo.exchanges.map(x => el("option", { value: x, selected: x === s["exchange.name"] }, x)));
  const frame = el("select", { id: "st-frame" }, settingsInfo.timeframes.map(x => el("option", { value: x, selected: x === s.timeframe }, x)));
  const form = $("#settings-form");
  form.replaceChildren(labelled("Exchange (where the candles come from)", exchange),
    labelled("Pairs", el("input", { type: "text", id: "st-pairs", value: s["exchange.pair_whitelist"].join(" ") }), "Separated by spaces, written like BTC/USDT."),
    el("div", { class: "row" }, labelled("Bar length", frame), labelled("Money per trade", el("input", { type: "text", id: "st-stake", value: String(s.stake_amount) }), "A number, or unlimited: the free balance shared by the open trades."),
      labelled("Trades open at once", el("input", { type: "number", id: "st-slots", min: 1, max: 1000, value: s.max_open_trades }))),
    el("div", { class: "row" }, labelled("Starting money (backtests)", el("input", { type: "number", id: "st-cash", min: 1, step: "any", value: s.cash })),
      labelled("Fee per trade, percent", el("input", { type: "number", id: "st-fee", min: 0, max: 2, step: "any", value: +(s.fee * 100).toFixed(4) }), "Binance spot: 0.1"),
      labelled("Slippage per trade, percent", el("input", { type: "number", id: "st-slip", min: 0, max: 10, step: "any", value: +(s.slippage * 100).toFixed(4) }), "Typical: 0.05")),
    el("div", { class: "actions" }, el("button", { class: "main", type: "submit" }, "Save settings")));
  form.onsubmit = async e => {
    e.preventDefault();
    const changes = { "exchange.name": $("#st-exchange").value, "exchange.pair_whitelist": $("#st-pairs").value.split(/[\s,]+/).filter(Boolean).map(p => p.toUpperCase()), timeframe: $("#st-frame").value,
      stake_amount: $("#st-stake").value.trim() === "unlimited" ? "unlimited" : Number($("#st-stake").value), max_open_trades: Number($("#st-slots").value), cash: Number($("#st-cash").value),
      fee: Number($("#st-fee").value) / 100, slippage: Number($("#st-slip").value) / 100 };
    try { await api("/api/save-settings", { changes }); say("#settings-msg", "Saved in backproof.json."); await refresh(); drawStart(); } catch (err) { say("#settings-msg", err.message, false); }
  };
  if ($("#dl-pairs") && !$("#dl-pairs").dataset.set) { $("#dl-pairs").value = s["exchange.pair_whitelist"].join(", ") || "BTC/USDT"; $("#dl-pairs").dataset.set = "1"; $("#dl-exchange").value = s["exchange.name"]; }
  drawCoverage();
  drawKeys();
}
async function drawCoverage() {
  const s = settingsInfo.settings;
  if (!s["exchange.pair_whitelist"].length) { $("#coverage").replaceChildren(el("p", { class: "soft" }, "Add pairs above to see which candles you have.")); return; }
  try {
    const c = await api(`/api/coverage?pairs=${encodeURIComponent(s["exchange.pair_whitelist"].join(" "))}&timeframe=${s.timeframe}`);
    $("#coverage").replaceChildren(el("h3", {}, `Stored ${c.timeframe} candles`), ...c.pairs.map(p => el("div", { class: p.rows ? "okline" : "missing" },
      p.rows ? `✓ ${p.pair}: ${p.rows.toLocaleString()} bars, ${p.first} to ${p.last}` : `✗ ${p.pair}: none yet. Download it above (bar length ${c.timeframe}).`)));
  } catch (e) { $("#coverage").replaceChildren(el("p", { class: "bad" }, e.message)); }
}
function drawKeys() {
  const info = settingsInfo, rows = Object.entries(info.keys).map(([k, v]) => el("div", { class: v ? "okline" : "soft" }, `${v ? "✓ set" : "not set"}  ${k}`));
  const box = $("#keys");
  if (!info.keys_enabled) {
    box.replaceChildren(el("p", {}, "Keys are needed only to trade on an exchange. For safety this page does not take them unless it was started with ", el("code", {}, "backproof web --allow-keys"), " on your own machine. In a terminal, ",
      el("code", {}, "backproof setup"), " asks for them without showing what you type."), ...rows);
    return;
  }
  const field = (label, name) => labelled(label, el("input", { type: "password", id: "key-" + name, autocomplete: "off", placeholder: info.keys[name] ? "set (type to replace)" : "" }));
  const form = el("form", {}, el("p", { class: "soft" }, "Written to .env, readable by you alone, and never shown back. Use keys that can trade but not withdraw; start with the test network."),
    el("div", { class: "row" }, field("Binance test network key", "BINANCE_TESTNET_API_KEY"), field("Binance test network secret", "BINANCE_TESTNET_API_SECRET")),
    el("div", { class: "row" }, field("Binance key (real)", "BINANCE_API_KEY"), field("Binance secret (real)", "BINANCE_API_SECRET")),
    el("div", { class: "row" }, field("Telegram bot token", "TELEGRAM_BOT_TOKEN"), labelled("Telegram chat id", el("input", { type: "text", id: "key-TELEGRAM_CHAT_ID", autocomplete: "off" }))),
    el("div", { class: "actions" }, el("button", { class: "main", type: "submit" }, "Save keys")), el("p", { id: "keys-msg", class: "soft", role: "status" }));
  form.onsubmit = async e => {
    e.preventDefault();
    const values = {};
    for (const name of Object.keys(info.keys)) { const input = $("#key-" + name); if (input && input.value.trim()) values[name] = input.value.trim(); }
    if (!Object.keys(values).length) return say("#keys-msg", "Nothing typed.", false);
    try { await api("/api/save-keys", { values }); for (const name of Object.keys(values)) $("#key-" + name).value = ""; say("#keys-msg", "Saved in .env."); settingsInfo = await api("/api/settings"); drawKeys(); } catch (err) { say("#keys-msg", err.message, false); }
  };
  box.replaceChildren(form, ...rows);
}

/* ---------- build a strategy ---------- */
let vocab = null, spec = null, editing = null, previewTimer = null;
const blank = () => ({ name: "", description: "", indicators: [], entry: { match: "all", conditions: [{ left: "close", op: ">", right: "" }] }, exit: null });
async function drawBuild() {
  try { if (!vocab) vocab = await api("/api/builder"); } catch (e) { return fail(e); }
  if (!spec) spec = blank();
  const mine = overview.builder_made || [];
  $("#mine").replaceChildren(...(mine.length ? mine.map(n => el("button", { type: "button", class: "help-link", "aria-current": String(n === editing), onclick: () => openRules(n) }, n)) : [el("p", { class: "soft" }, "None yet.")]));
  $("#new-rules").onclick = () => { spec = blank(); editing = null; drawBuild(); };
  drawEditor();
}
async function openRules(name) { try { spec = (await api("/api/rules?name=" + encodeURIComponent(name))).spec; editing = name; spec.exit = spec.exit || null; drawBuild(); } catch (e) { fail(e); } }
function operands() {
  const names = [...vocab.prices, ...vocab.times];
  for (const ind of spec.indicators) { const outs = vocab.types[ind.type] ? vocab.types[ind.type].outputs : []; if (ind.id) names.push(...(outs.length ? outs.map(o => `${ind.id}.${o}`) : [ind.id])); }
  return names;
}
function conditionRows(side) {
  const block = spec[side];
  const list = el("datalist", { id: "ops-" + side }, operands().map(n => el("option", { value: n })));
  const rows = block.conditions.map((c, i) => el("div", { class: "cond" },
    labelled(i ? (block.match === "all" ? "and" : "or") : "When", listen(el("input", { type: "text", list: "ops-" + side, value: String(c.left) }), "input", e => { c.left = e.target.value; preview(); })),
    labelled("is", el("select", {}, Object.entries(vocab.ops).map(([k, t]) => el("option", { value: k, selected: k === c.op }, t))), null),
    labelled("this", listen(el("input", { type: "text", list: "ops-" + side, value: String(c.right), placeholder: "a price, an indicator or a number" }), "input", e => { c.right = e.target.value; preview(); })),
    button("Remove", () => { block.conditions.splice(i, 1); if (!block.conditions.length && side === "exit") spec.exit = null; drawEditor(); preview(); }, "small danger")));
  rows.forEach((r, i) => { listen(r.querySelector("select"), "change", e => { block.conditions[i].op = e.target.value; preview(); }); });
  return [list, ...rows];
}
function drawEditor() {
  const ed = $("#editor");
  const presets = el("select", {}, el("option", { value: "" }, "Start from an example…"), ...Object.entries(vocab.presets).map(([k, p]) => el("option", { value: k }, `${k.replaceAll("_", " ")}: ${p.description}`)));
  listen(presets, "change", e => { if (e.target.value) { const p = JSON.parse(JSON.stringify(vocab.presets[e.target.value])); spec = { ...blank(), ...p, name: spec.name || "", exit: p.exit || null }; delete spec.description; spec.description = p.description; drawEditor(); preview(); } });
  const indicator = (ind, i) => {
    const t = vocab.types[ind.type];
    return el("div", { class: "ind" },
      labelled("Indicator", listen(el("select", {}, Object.keys(vocab.types).map(k => el("option", { value: k, selected: k === ind.type }, k))), "change", e => { const old = ind.id; spec.indicators[i] = { id: old, type: e.target.value, ...vocab.types[e.target.value].params }; drawEditor(); preview(); }), t.text),
      labelled("Name", listen(el("input", { type: "text", value: ind.id }), "input", e => { ind.id = e.target.value; preview(); })),
      ...Object.keys(t.params).map(k => labelled(k, listen(el("input", { type: "number", step: k === "deviations" ? "any" : 1, min: k === "deviations" ? 0.1 : 1, value: ind[k] }), "input", e => { ind[k] = Number(e.target.value); preview(); }))),
      button("Remove", () => { spec.indicators.splice(i, 1); drawEditor(); preview(); }, "small danger"));
  };
  const risk = el("div", { class: "row" },
    labelled("Stop loss, percent (optional)", listen(el("input", { type: "number", min: 0.1, max: 90, step: "any", value: spec.stoploss ? +(-spec.stoploss * 100).toFixed(3) : "" }), "input", e => { const v = Number(e.target.value); if (v > 0) spec.stoploss = -v / 100; else delete spec.stoploss; preview(); }), "Leave when the price falls this much."),
    labelled("Profit target, percent (optional)", listen(el("input", { type: "number", min: 0.1, step: "any", value: spec.minimal_roi ? +(spec.minimal_roi["0"] * 100).toFixed(3) : "" }), "input", e => { const v = Number(e.target.value); if (v > 0) spec.minimal_roi = { "0": v / 100 }; else delete spec.minimal_roi; preview(); }), "Take the profit at this gain."),
    labelled("Bar length (optional)", listen(el("select", {}, el("option", { value: "" }, "from your settings"), ...vocab.timeframes.map(t => el("option", { value: t, selected: spec.timeframe === t }, t))), "change", e => { if (e.target.value) spec.timeframe = e.target.value; else delete spec.timeframe; preview(); })));
  const side = (key, title, optional) => {
    const block = spec[key];
    if (!block) return el("section", { class: "card" }, el("h3", {}, title), el("p", { class: "soft" }, "Only the stop loss and the profit target close a trade now."), button("Add conditions to leave", () => { spec.exit = { match: "all", conditions: [{ left: "close", op: "<", right: "" }] }; drawEditor(); }, "small"));
    return el("section", { class: "card stack" }, el("h3", {}, title),
      block.conditions.length > 1 ? labelled("Must hold", listen(el("select", {}, [["all", "all of them"], ["any", "any one of them"]].map(([v, t]) => el("option", { value: v, selected: v === block.match }, t))), "change", e => { block.match = e.target.value; drawEditor(); preview(); })) : null,
      ...conditionRows(key), button("Add a condition", () => { block.conditions.push({ left: "close", op: ">", right: "" }); drawEditor(); }, "small"),
      optional ? button("Remove all", () => { spec.exit = null; drawEditor(); preview(); }, "small danger") : null);
  };
  ed.replaceChildren(
    el("section", { class: "card stack" }, el("h3", {}, "1. Name"), presets,
      el("div", { class: "row" }, labelled("Name", listen(el("input", { type: "text", value: spec.name, placeholder: "MyStrategy" }), "input", e => { spec.name = e.target.value; preview(); }), "Letters and digits."),
        labelled("Description (optional)", listen(el("input", { type: "text", value: spec.description || "" }), "input", e => { spec.description = e.target.value; })))),
    el("section", { class: "card stack" }, el("h3", {}, "2. Indicators"), el("p", { class: "soft" }, "The measures your conditions use. A condition can also compare plain prices."),
      ...spec.indicators.map(indicator), button("Add an indicator", () => { const n = spec.indicators.length + 1; spec.indicators.push({ id: `ind${n}`, type: "sma", period: 20 }); drawEditor(); preview(); }, "small")),
    side("entry", "3. When to buy", false), side("exit", "4. When to leave (optional)", true),
    el("section", { class: "card stack" }, el("h3", {}, "5. Limit the damage"), risk),
    el("div", { id: "preview", class: "preview" }, "…"),
    el("div", { class: "actions" }, button("Save", () => save(false), "main"), button("Save and run a backtest", () => save(true)), editing ? button("Delete", remove, "danger") : null),
    el("p", { id: "build-msg", class: "soft", role: "status" }));
  preview();
}
function cleanSpec() {
  const out = JSON.parse(JSON.stringify(spec));
  for (const side of ["entry", "exit"]) if (out[side]) for (const c of out[side].conditions) { for (const k of ["left", "right"]) { const t = String(c[k]).trim(); c[k] = t !== "" && !isNaN(Number(t)) ? Number(t) : t; } }
  if (!out.exit) delete out.exit;
  if (!out.description) delete out.description;
  return out;
}
function preview() {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(async () => {
    const box = $("#preview");
    if (!box) return;
    try {
      const r = await api("/api/describe-rules", { spec: cleanSpec() });
      if (r.error) throw new Error(r.error);
      box.className = "preview"; box.replaceChildren(el("b", {}, "In plain words"), r.text, Object.keys(r.parameters).length ? el("p", { class: "soft" }, "Parameters you can tune: " + Object.entries(r.parameters).map(([k, v]) => `${k} = ${v}`).join(", ")) : null);
    } catch (e) { box.className = "preview error"; box.replaceChildren(el("b", {}, "Not ready yet"), e.message); }
  }, 250);
}
async function save(thenRun) {
  try {
    const r = await api("/api/save-rules", { spec: cleanSpec(), overwrite: true });
    editing = r.saved.replace(".rules.json", "");
    await refresh();
    say("#build-msg", `Saved as ${r.saved}. ${r.text}`);
    if (thenRun) { runState.strategy = editing; runState.step = 1; go("run"); } else drawBuild();
  } catch (e) { say("#build-msg", e.message, false); }
}
async function remove() {
  if (!editing || !confirm(`Delete the strategy ${editing}? This removes its file.`)) return;
  try { await api("/api/delete-rules", { name: editing }); editing = null; spec = blank(); await refresh(); drawBuild(); } catch (e) { say("#build-msg", e.message, false); }
}

/* ---------- run, step by step ---------- */
const runState = { step: 0, goal: "backtest", strategy: "", pairs: "", timeframe: "", from: "", to: "", stake: "", slots: "", epochs: "100" };
const GOALS = [["backtest", "Backtest", "See what the strategy would have done on past prices."], ["validate", "Validate", "Try to break the result: look-ahead, costs, luck, overfitting. Recommended before trusting anything."],
  ["hyperopt", "Search settings", "Hyperopt: look for better settings, keeping part of the data out to check them."]];
async function drawRun() {
  if (!settingsInfo) { try { settingsInfo = await api("/api/settings"); } catch (e) { return fail(e); } }
  if (!runState.pairs) runState.pairs = settingsInfo.settings["exchange.pair_whitelist"].join(" ");
  const steps = ["What", "Strategy and pairs", "Settings", "Check and run"];
  const box = $("#run-steps");
  const body = el("div", { class: "stack" });
  box.replaceChildren(el("div", { class: "stepper" }, steps.map((s, i) => el("span", { class: i === runState.step ? "on" : i < runState.step ? "done" : "" }, `${i + 1}. ${s}`))), body);
  const nav = (back, next, nextText = "Next") => el("div", { class: "actions" }, back ? button("Back", () => { runState.step--; drawRun(); }) : null, next ? button(nextText, next, "main") : null);
  if (runState.step === 0) {
    body.append(el("h3", {}, "What do you want to do?"), el("div", { class: "choices" }, GOALS.map(([k, name, text]) => el("button", { type: "button", "aria-pressed": String(runState.goal === k), onclick: () => { runState.goal = k; drawRun(); } }, name, el("small", {}, text)))), nav(false, () => { runState.step = 1; drawRun(); }));
  } else if (runState.step === 1) {
    const strategies = overview.strategies.filter(s => !s.multi);
    if (!strategies.some(s => s.name === runState.strategy)) runState.strategy = (strategies.find(s => s.name === "SmaCross") || strategies[0] || { name: "" }).name;
    const pick = el("select", { id: "r-strategy" }, strategies.map(s => el("option", { value: s.name, selected: s.name === runState.strategy }, `${s.name}${(overview.builder_made || []).includes(s.name) ? " (no code)" : ""}`)));
    const frame = el("select", { id: "r-frame" }, el("option", { value: "" }, `the strategy's, or ${settingsInfo.settings.timeframe}`), ...settingsInfo.timeframes.map(t => el("option", { value: t, selected: runState.timeframe === t }, t)));
    const about = el("p", { class: "soft", id: "r-about" });
    const info = () => { const s = strategies.find(x => x.name === pick.value); about.textContent = s && s.doc ? s.doc : ""; };
    listen(pick, "change", () => { runState.strategy = pick.value; info(); });
    listen(frame, "change", () => { runState.timeframe = frame.value; check(); });
    const pairs = listen(el("input", { type: "text", id: "r-pairs", value: runState.pairs }), "input", e => { runState.pairs = e.target.value; });
    listen(pairs, "change", () => check());
    const cover = el("div", { class: "stack", id: "r-cover" });
    async function check() {
      const tf = runState.timeframe || settingsInfo.settings.timeframe;
      if (!runState.pairs.trim()) return cover.replaceChildren(el("p", { class: "missing" }, "Name at least one pair."));
      try {
        const c = await api(`/api/coverage?pairs=${encodeURIComponent(runState.pairs)}&timeframe=${tf}`);
        cover.replaceChildren(...c.pairs.map(p => p.rows ? el("div", { class: "okline" }, `✓ ${p.pair}: ${p.rows.toLocaleString()} bars, ${p.first} to ${p.last}`)
          : el("div", { class: "missing" }, `✗ ${p.pair}: no ${c.timeframe} candles stored. `, button("Download a year", () => fetchData(p.pair, c.timeframe, c.exchange), "small"))));
      } catch (e) { cover.replaceChildren(el("p", { class: "bad" }, e.message)); }
    }
    async function fetchData(pair, tf, exchange) {
      try { await api("/api/run", { command: "download-data", exchange, pairs: [pair], timeframes: [tf], days: 365 }); cover.prepend(el("p", { class: "soft" }, `Downloading ${pair}… it appears below when done.`)); poll(); setTimeout(check, 4000); } catch (e) { fail(e); }
    }
    body.append(el("h3", {}, "Which strategy, on which pairs?"), labelled("Strategy", pick, null), about, labelled("Pairs", pairs, "Separated by spaces. The strategy trades each of them."),
      labelled("Bar length", frame), cover, el("p", { class: "soft" }, "No strategy yet? ", el("a", { href: "#/build" }, "Build one without code.")), nav(true, () => { runState.pairs = $("#r-pairs").value; runState.step = 2; drawRun(); }));
    info(); check();
  } else if (runState.step === 2) {
    const s = settingsInfo.settings;
    body.append(el("h3", {}, "Settings"), el("p", { class: "soft" }, "Leave a field empty to use the strategy's value, then your saved settings."),
      el("div", { class: "row" }, labelled("From (date)", listen(el("input", { type: "date", value: runState.from }), "input", e => { runState.from = e.target.value; }), "Empty: all the data."),
        labelled("Until (date, excluded)", listen(el("input", { type: "date", value: runState.to }), "input", e => { runState.to = e.target.value; }))),
      el("div", { class: "row" }, labelled("Money per trade", listen(el("input", { type: "text", value: runState.stake, placeholder: String(s.stake_amount) }), "input", e => { runState.stake = e.target.value; })),
        labelled("Trades open at once", listen(el("input", { type: "number", min: 1, value: runState.slots, placeholder: String(s.max_open_trades) }), "input", e => { runState.slots = e.target.value; })),
        runState.goal === "hyperopt" ? labelled("Candidates to try", listen(el("input", { type: "number", min: 5, max: 500, value: runState.epochs }), "input", e => { runState.epochs = e.target.value; }), "More is slower and risks luck.") : null),
      nav(true, () => { runState.step = 3; drawRun(); }));
  } else {
    const values = formValues();
    let made = null;
    try { made = await api("/api/form-command", { mode: runState.goal, strategy: runState.strategy, values }); } catch (e) { body.append(el("p", { class: "bad" }, e.message), nav(true, null)); return; }
    const goalName = GOALS.find(g => g[0] === runState.goal)[1];
    body.append(el("h3", {}, "Check and run"), el("p", {}, `${goalName} of ${runState.strategy} on ${runState.pairs}${runState.from || runState.to ? `, ${runState.from || "the start"} to ${runState.to || "the end"}` : ""}.`),
      el("p", { class: "soft" }, "The same thing in a terminal:"), el("div", { class: "cmd" }, made.command),
      el("div", { class: "actions" }, button("Back", () => { runState.step = 2; drawRun(); }), button(`Run ${goalName.toLowerCase()}`, runNow, "main")));
  }
}
function formValues() {
  const v = {};
  const compact = d => d.replaceAll("-", "");
  if (runState.pairs.trim()) v.pairs = runState.pairs.trim();
  if (runState.timeframe) v.timeframe = runState.timeframe;
  if (runState.from || runState.to) v.timerange = `${runState.from ? compact(runState.from) : ""}-${runState.to ? compact(runState.to) : ""}`;
  if (runState.stake.trim()) v.stake_amount = runState.stake.trim();
  if (runState.slots) v.max_open_trades = runState.slots;
  if (runState.goal === "hyperopt" && runState.epochs) v.epochs = runState.epochs;
  return v;
}
async function runNow() {
  try {
    const job = await api("/api/run", { command: "form", mode: runState.goal, strategy: runState.strategy, values: formValues() });
    watched = job.id;
    $("#runs").hidden = false;
    poll();
  } catch (e) { fail(e); }
}

/* ---------- start ---------- */
(async () => {
  try { await window.ready; } catch { /* the error is already shown */ }
  const [, view, sub] = location.hash.split("/");
  const first = !overview || !overview.reports.length;
  go(view || (first ? "start" : "results"), sub);
})();
