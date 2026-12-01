"""One function per command: returns (data, markdown text, exit code)."""
import hashlib
import json
import sys

import numpy as np
import pandas as pd

from backproof import charts, data, download, engine, ids, ml, mlcv, multi, optimize, report, strategy, stress, validate
from backproof.quant import cointegration, garch, hedging, options, overfit, pairs, portfolio, regimes, risk
from backproof.workspace import DEFAULTS, UsageError, create


MAX_CELLS = 20_000_000  # simulated prices held in memory at once
DEFAULT_OPTIONS = {"blocks": 12, "metric": "sharpe", "train": 730, "test": 180}


def parameters(cls, pairs_):
    """--param fast=10 --param slow=50, converted to the type of the default value."""
    out = {}
    for item in pairs_ or []:
        key, sep, value = item.partition("=")
        if not sep or key not in cls.params:
            raise UsageError(f"--param {item!r}: expected name=value with a name among {', '.join(cls.params) or 'none'}")
        kind = type(cls.params[key])
        try:
            out[key] = value.lower() in ("1", "true", "yes") if kind is bool else kind(value)
        except (TypeError, ValueError):
            raise UsageError(f"--param {item!r}: {key} must be {kind.__name__}") from None
    return out


def instance(cls, params):
    try:
        return cls(**params)
    except (ValueError, AssertionError) as e:
        raise UsageError(f"{cls.__name__}: {e or 'parameters refused'}") from None


def prices_of(ws, a):
    symbol = a.symbol or ws.config["symbol"]
    return symbol, data.load(ws, symbol, a.start, a.end)


def single(cls):
    if cls.multi:
        raise UsageError(f"{cls.__name__} trades several markets and this command takes one; for several markets use backtest, "
                         "validate, optimize, walk-forward or overfit with --symbols A B C")
    return cls


def market_data(ws, a, cls):
    """(name, label, data) for one market or several, according to the strategy."""
    if a.symbols or cls.multi:
        frames = frames_of(ws, a, cls)
        return "_".join(a.symbols)[:60], ", ".join(a.symbols), frames
    symbol, prices = prices_of(ws, a)
    return symbol, symbol, prices


def frames_of(ws, a, cls):
    if not cls.multi:
        raise UsageError(f"{cls.__name__} trades one market: use --symbol")
    if not a.symbols:
        raise UsageError(f"{cls.__name__} trades several markets: pass --symbols A B C")
    if a.symbol or getattr(a, "detail", None):
        raise UsageError("--symbols cannot be combined with --symbol or --detail")
    if len(set(a.symbols)) != len(a.symbols) or len(a.symbols) < 2:
        raise UsageError("--symbols needs at least two different markets")
    return multi.align({s: data.load(ws, s, a.start, a.end) for s in a.symbols})


def multi_backtest(a, ws, cls, params):
    frames = frames_of(ws, a, cls)
    costs = validate.costs(ws.config)
    first = frames[a.symbols[0]]
    periods = validate.periods_of(first, ws.config)
    result = multi.run(frames, instance(cls, params), **costs)
    import pandas as pd_
    equal = pd_.DataFrame(1 / len(frames), index=first.index, columns=a.symbols)
    hold = multi.run(frames, multi.Replay(equal), **costs)
    mine, reference = engine.metrics(result.equity, periods), engine.metrics(hold.equity, periods)
    name = key_for(ws, a, f"backtest_{cls.__name__}_{'_'.join(a.symbols)}")
    graphs = [*charts.curves({cls.__name__: result.equity, "Equal weights, held": hold.equity}),
              charts.line("Share held in each market", {s: result.targets[s] for s in a.symbols[:8]}, percent=True),
              charts.correlation(pd_.DataFrame({s: f.close for s, f in frames.items()})), charts.monthly(result.equity),
              *charts.rolling(result.equity, periods)]
    picture = charts.picture(ws, name, graphs)
    out = {"strategy": cls.__name__, "params": {**cls.params, **params}, "markets": a.symbols, "metrics": mine, "trades": result.trades,
           "fees": result.fees, "equal_weights": reference, "plot": picture}
    text = (f"**{cls.__name__} on {', '.join(a.symbols)}**, {first.index[0]:%Y-%m-%d} to {first.index[-1]:%Y-%m-%d}\n\n"
            + report.table(report.METRIC_HEADERS, [report.metric_row(cls.__name__, mine, result.trades),
                                                   report.metric_row("Equal weights, held", reference, hold.trades)]))
    out["report"] = report.save(ws, name, out, text, graphs)
    return out, text, 0


def detail_of(ws, a, prices):
    if not getattr(a, "detail", None):
        return None
    detail = data.load(ws, a.detail)
    data.check_detail(prices, detail, a.detail)
    return detail


def key_for(ws, a, base):
    """Report name. A run with other settings gets its own file instead of replacing the standard one."""
    changed = {k: getattr(a, k, None) for k in ("param", "start", "end", "detail", "blocks", "metric", "train", "test")}
    changed = {k: v for k, v in changed.items() if v not in (None, DEFAULT_OPTIONS.get(k))}
    changed.update({k: ws.config[k] for k in ("fee", "slippage", "cash", "seed") if ws.config[k] != DEFAULTS[k]})
    if not changed:
        return base
    return f"{base[:80]}_{hashlib.sha256(json.dumps(changed, sort_keys=True, default=str).encode()).hexdigest()[:6]}"


def init(a):
    created = create(a.path)
    text = (f"User directory ready in {a.path}\n" + "".join(f"- {c}\n" for c in created) +
            f"\nNext: backproof --dir {a.path} backtest -s SmaCross" if created else f"{a.path} was already complete; nothing changed.")
    return {"directory": str(a.path), "created": created}, text, 0


def show_config(a, ws):
    import json
    return ws.config, "```json\n" + json.dumps(ws.config, indent=2) + "\n```", 0


def new_strategy(a, ws):
    path = strategy.new(ws, a.name)
    return {"file": str(path)}, f"Created {path}\nNext: backproof validate -s {a.name}", 0


def list_strategies(a, ws):
    found, errors = strategy.load_all(ws)
    rows = [{"name": n, "multi": c.multi, "params": c.params, "grid": c.grid, "doc": (c.__doc__ or "").strip().split("\n")[0]} for n, c in sorted(found.items())]
    text = report.table(["Strategy", "Parameters", "Description"], [(r["name"], r["params"] or "—", r["doc"]) for r in rows])
    text += "".join(f"\n\n{file} did not load: {why}" for file, why in errors.items())
    return {"strategies": rows, "errors": errors}, text, 0


def list_data(a, ws):
    errors = {}
    rows = data.listing(ws, errors)
    text = report.table(["File", "Bars", "First", "Last", "Exchange", "Pair", "Bar"],
                        [(r["symbol"], r["rows"], r["first"][:16], r["last"][:16], r["exchange"] or "—", r["pair"] or "—", r["timeframe"] or "—") for r in rows])
    for name, why in errors.items():
        print(f"warning: {name} could not be read: {why}", file=sys.stderr)
    return rows, text, 0


def exchange_of(ws, a):
    return a.exchange or ws.config["exchange"]["name"]


def download_data(a, ws):
    if a.data_format != "csv":
        raise UsageError(f"--data-format {a.data_format}: only csv is supported; price files are plain CSV")
    exchange = exchange_of(ws, a)
    pairs = [*(ids.legacy_pair(s) if exchange == "binance" else ids.check_pair(s) for s in a.symbols), *a.pairs]
    pairs = pairs or ws.config["exchange"]["pair_whitelist"]
    if not pairs:
        raise UsageError("no pair: name some (BTC/USDT, or a pattern such as '.*/USDT'), or set pair_whitelist in backproof.json (`backproof new-config`)")
    frames = a.timeframes or ws.config["timeframes"]
    first, last = download.window(a.days, a.timerange, a.start, a.end, frames[0])
    rows = download.run(ws, exchange, pairs, frames, first, last, a.prepend, a.erase, a.trading_mode == "futures", a.include_inactive_pairs,
                        a.max_pairs, a.max_bars, new_days=a.new_pairs_days)
    text = report.table(["Pair", "Bars", "New", "Total", "First", "Last", "Gaps"],
                        [(r["pair"], r["timeframe"], r["added"], r["rows"], r["first"][:16], r["last"][:16], r["gaps"]) for r in rows])
    return rows, text, 0


def list_exchanges(a):
    from backproof import providers
    found = providers.names()
    return [{"exchange": n, "note": t} for n, t in found], report.table(["Exchange", ""], found), 0


def market_rows(a, ws):
    from backproof import providers
    rows = providers.get(exchange_of(ws, a), ws.root).markets(a.trading_mode == "futures")
    return [m for m in rows if (a.all or m["active"]) and (not a.quote or m["quote"] == a.quote) and (not a.base or m["base"] == a.base)]


def list_markets(a, ws):
    rows = market_rows(a, ws)
    return rows, f"{len(rows)} markets\n\n" + report.table(["Pair", "Base", "Quote", "Active"], [(m["pair"], m["base"], m["quote"], m["active"]) for m in rows]), 0


def list_pairs(a, ws):
    rows = sorted(m["pair"] for m in market_rows(a, ws))
    return rows, f"{len(rows)} pairs\n\n" + ", ".join(rows), 0


def list_timeframes(a, ws):
    from backproof import providers
    frames = providers.get(exchange_of(ws, a), ws.root).timeframes()
    return frames, ", ".join(frames), 0


def new_config(a, ws):
    import json
    config = json.loads((ws.root / "backproof.json").read_text("utf-8"))
    if a.exchange:
        config["exchange"] = {**config.get("exchange", {}), "name": a.exchange}
    if a.pairs:
        config["exchange"] = {**config.get("exchange", {}), "pair_whitelist": a.pairs}
    if a.timeframes:
        config["timeframes"] = a.timeframes
    path = ws.root / "backproof.json"
    before = path.read_text("utf-8")
    path.write_text(json.dumps(config, indent=2) + "\n", "utf-8")
    from backproof.workspace import Workspace
    try:
        made = Workspace(ws.root)  # refuses what the rules do not allow
    except UsageError:
        path.write_text(before, "utf-8")  # the file is left as it was
        raise
    return made.config, "backproof.json now says:\n```json\n" + json.dumps({k: made.config[k] for k in ("exchange", "timeframes")}, indent=2) + "\n```", 0


def download_options(a, ws):
    out = data.download_options(ws, a.currency)
    return out, f"{out['quotes']} option quotes written to {out['file']}", 0


def backtest(a, ws):
    cls = strategy.get(ws, a.strategy)
    params = parameters(cls, a.param)
    if a.symbols or cls.multi:
        return multi_backtest(a, ws, cls, params)
    single(cls)
    symbol, prices = prices_of(ws, a)
    costs, periods = validate.costs(ws.config), validate.periods_of(prices, ws.config)
    detail = detail_of(ws, a, prices)
    result = engine.run(prices, instance(cls, params), detail=detail, **costs)
    hold = engine.run(prices, validate.Replay([1.0] * len(prices)), **costs)
    mine, reference = engine.metrics(result.equity, periods), engine.metrics(hold.equity, periods)
    name = key_for(ws, a, f"backtest_{cls.__name__}_{symbol}")
    graphs = [charts.candles(f"{symbol}: price and trades", prices, result.rounds),
              *charts.curves({cls.__name__: result.equity, "Buy and hold": hold.equity}, f"{symbol}: equity"),
              charts.monthly(result.equity), *charts.rolling(result.equity, periods), *charts.trade_results(result.rounds)]
    picture = charts.picture(ws, name, graphs)
    trades = engine.trade_stats(result.rounds)
    levels = instance(cls, params)
    has_levels = bool(levels.stop_loss or levels.take_profit)
    out = {"strategy": cls.__name__, "params": {**cls.params, **params}, "symbol": symbol, "start": str(prices.index[0].date()),
           "end": str(prices.index[-1].date()), "metrics": mine, **trades, "trades": result.trades, "fees": result.fees, "buy_and_hold": reference, "plot": picture,
           "stops": result.stops, "targets_reached": result.takes, "ambiguous_bars": result.ambiguous, "detail": a.detail}
    text = (f"**{cls.__name__} on {symbol}**, {out['start']} to {out['end']}, fee {ws.config['fee']:.2%} and slippage {ws.config['slippage']:.2%}\n\n"
            + report.table(report.METRIC_HEADERS, [report.metric_row(cls.__name__, mine, result.trades), report.metric_row("Buy and hold", reference, hold.trades)])
            + f"\n\nClosed trades: {trades['round_trips']} · won {report.ratio(trades['win_rate'], '.0%')} · "
              f"profit factor {report.ratio(trades['profit_factor'])}"
            + (f"\n\n{result.stops} stops and {result.takes} targets; {result.ambiguous} bars reached both and were counted as stops."
               if has_levels else "")
            + ("\n\nThis strategy has no stop or target: --detail changes nothing." if detail is not None and not has_levels else "")
            + f"\n\nA backtest alone proves little: `backproof validate -s {cls.__name__}`")
    out["report"] = report.save(ws, name, out, text, graphs)
    return out, text, 0


def compare(a, ws):
    symbol, prices = prices_of(ws, a)
    rows, curves = [], {}
    for name in a.strategy:
        cls = single(strategy.get(ws, name))
        result = engine.run(prices, instance(cls, {}), **validate.costs(ws.config))
        rows.append({"strategy": name, "trades": result.trades, **engine.metrics(result.equity, validate.periods_of(prices, ws.config))})
        curves[name] = result.equity
    rows.sort(key=lambda r: r["sharpe"], reverse=True)
    key = f"compare_{symbol}"
    graphs = [*charts.curves(curves, f"{symbol}: equity"),
              charts.bars("Sharpe ratio", [r["strategy"] for r in rows], {"Sharpe": [r["sharpe"] for r in rows]})]
    out = {"symbol": symbol, "results": rows, "plot": charts.picture(ws, key, graphs)}
    text = f"**{symbol}**\n\n" + report.table(report.METRIC_HEADERS, [report.metric_row(r["strategy"], r, r["trades"]) for r in rows])
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 0


def run_optimize(a, ws):
    cls = strategy.get(ws, a.strategy)
    symbol, label, prices = market_data(ws, a, cls)
    out = optimize.optimize(cls, prices, ws.config, a.metric, a.top)
    out["symbol"] = symbol
    chart = out.pop("parameter_map")
    graphs = [chart] if chart else None
    if graphs:
        charts.picture(ws, key_for(ws, a, f"optimize_{cls.__name__}_{symbol}"), graphs)
    rows = [(r["params"], f"{r['sharpe']:.2f}", report.percent(r["cagr"]), f"{r['out_of_sample']['sharpe']:.2f}", report.percent(r["out_of_sample"]["cagr"])) for r in out["top"]]
    shown = f" (showing {len(out['top'])}; --top for more)" if len(out["top"]) < out["combinations"] else ""
    text = (f"**{cls.__name__} on {label}**: {out['combinations']} combinations ranked by {a.metric} before {out['split']}{shown}; "
            "the right columns were not used to choose.\n\n"
            + report.table(["Parameters", "Sharpe (chosen on)", "Per year", "Sharpe (unseen)", "Per year (unseen)"], rows))
    out["report"] = report.save(ws, key_for(ws, a, f"optimize_{cls.__name__}_{symbol}"), out, text, graphs)
    return out, text, 0


def run_walk_forward(a, ws):
    cls = strategy.get(ws, a.strategy)
    symbol, label, prices = market_data(ws, a, cls)
    out, equity = optimize.walk_forward(cls, prices, ws.config, a.train, a.test, a.metric)
    out["symbol"] = symbol
    key = key_for(ws, a, f"walkforward_{cls.__name__}_{symbol}")
    graphs = charts.curves({"Unseen periods, stitched": equity}, f"{cls.__name__} on {label}: walk-forward")
    graphs.append(charts.bars("Return of each unseen window", [w["from"] for w in out["windows"]],
                              {"Return": [w["test_return"] for w in out["windows"]]}, percent=True))
    out["plot"] = charts.picture(ws, key, graphs)
    text = (f"**{cls.__name__} on {label}**, parameters re-chosen on {a.train} bars, traded on the next {a.test}\n\n"
            + report.table(["From", "To", "Parameters", "Sharpe when chosen", "Return afterwards"],
                           [(w["from"], w["to"], w["params"], f"{w['train_sharpe']:.2f}", report.percent(w["test_return"])) for w in out["windows"]])
            + (f"\n\nThe last {out['unused_bars']} bars (from {out['unused_from']}) are left out: they do not fill a window of {a.test}."
               if out["unused_bars"] else "")
            + "\n\nOnly unseen periods:\n\n" + report.table(report.METRIC_HEADERS, [report.metric_row("Walk-forward", out["unseen"])]))
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 0


def run_validate(a, ws):
    cls = strategy.get(ws, a.strategy)
    params = parameters(cls, a.param)
    instance(cls, params)
    if a.symbols or cls.multi:
        frames = frames_of(ws, a, cls)
        out = multi.validate(cls, frames, ws.config, params)
        symbol = "_".join(a.symbols)[:60]
        equity = multi.run(frames, cls(**params), **validate.costs(ws.config)).equity
    else:
        symbol, prices = prices_of(ws, a)
        detail = detail_of(ws, a, prices)
        out = validate.validate(cls, prices, ws.config, params, detail)
        equity = engine.run(prices, cls(**params), detail=detail, **validate.costs(ws.config)).equity
    out["symbol"] = symbol
    graphs = validation_charts(cls.__name__, out["checks"], equity)
    mark = {"pass": "PASS", "fail": "FAIL", "warn": "WARN", "skipped": "SKIP", "n/a": "N/A"}
    text = (f"**Validation of {cls.__name__} on {', '.join(a.symbols) if a.symbols else symbol}**, {out['start']} to {out['end']}, parameters {out['params'] or 'none'}\n\n"
            + report.table(["Check", "Result", "What was found"], [(c["check"], mark[c["status"]], c["summary"]) for c in out["checks"]])
            + f"\n\n**Verdict: {out['verdict'].upper()}**" + (f" (failed: {', '.join(out['failed'])})" if out["failed"] else "")
            + ("" if out["failed"] else "\n\nNot being rejected does not show that the strategy will make money."))
    key = key_for(ws, a, f"validate_{cls.__name__}_{symbol}")
    charts.picture(ws, key, graphs)
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 1 if out["failed"] else 0


def option_inputs(**values):
    for name, value in values.items():
        if not np.isfinite(value) or (value <= 0 and name != "rate"):
            raise UsageError(f"--{name} must be a {'finite' if name == 'rate' else 'positive'} number")


def validation_charts(name, checks, equity):
    graphs = [*charts.curves({name: equity}), charts.monthly(equity)]
    found = {c["check"]: c for c in checks}
    costs = found.get("costs", {}).get("returns")
    if costs:
        graphs.append({**charts.bars("Total return as costs grow", list(costs), {"Return": list(costs.values())}, percent=True), "check": "costs"})
    timing = found.get("random_timing", {})
    if "distribution" in timing:
        graphs.append({**charts.distribution("Sharpe ratio of the same positions at random times", timing["distribution"], timing["sharpe"],
                                             "the strategy", "A result worth believing stands far to the right."), "check": "random_timing"})
    noisy = found.get("perturbed_prices", {})
    fan = noisy.pop("fan", None)
    if fan is not None:
        graphs.append({**fan, "check": "perturbed_prices"})
    if "distribution" in noisy:
        graphs.append({**charts.distribution("Sharpe ratio on noisy price histories", noisy["distribution"], 0.0, "zero",
                                             "Share to the right of zero is what the check measures."), "check": "perturbed_prices"})
    trials = found.get("deflated_sharpe", {})
    if "distribution" in trials:
        graphs.append({**charts.distribution("Sharpe ratio of every variant tried", trials["distribution"], trials["luck_sharpe"],
                                             "what luck alone would give", "Before the split date."), "check": "deflated_sharpe"})
    ranks = found.get("overfitting", {}).get("rank_counts")
    if ranks:
        graphs.append({**rank_chart(ranks), "check": "overfitting"})
    return graphs


def rank_chart(counts):
    found = {"edges": [i / 10 for i in range(11)], "counts": counts}
    return charts.distribution("Rank of the chosen variant on the data that did not choose it", found, 0.5, "middle",
                               "0% is the worst variant, 100% the best. Piling up on the left means the choice does not carry over.", percent=True)


def run_stress(a, ws):
    cls = single(strategy.get(ws, a.strategy))
    params = parameters(cls, a.param)
    instance(cls, params)
    symbol, prices = prices_of(ws, a)
    out, graphs = stress.stress(cls, params, prices, ws.config, detail_of(ws, a, prices))
    out["symbol"] = symbol
    key = key_for(ws, a, f"stress_{cls.__name__}_{symbol}")
    out["plot"] = charts.picture(ws, key, graphs)
    parts = [("closed trades", f"won {report.ratio(out['win_rate'], '.0%')}, profit factor {report.ratio(out['profit_factor'])}, "
                               f"{out['round_trips']} closed"),
             ("nearby settings", f"{out['settings']['status'].upper()}: {out['settings']['summary']}"),
             ("order of trades", out["trade_order"]["summary"]), ("market regimes", out["regimes"]["summary"])]
    text = (f"**Stress report: {cls.__name__} on {symbol}**, {out['start']} to {out['end']}, parameters {out['params'] or 'none'}\n\n"
            + report.table(report.METRIC_HEADERS, [report.metric_row(cls.__name__, out["metrics"]),
                                                   report.metric_row("Buy and hold", out["buy_and_hold"])])
            + "\n\n" + report.table(["Question", "What was found"], parts)
            + "\n\n" + report.table(["Rule of thumb", "Met", "Found"],
                                     [(r["rule"], "yes" if r["met"] else "no", r["found"]) for r in out["rules_of_thumb"]])
            + "\n\nThese figures describe how fragile a result is. They are not a verdict and were not calibrated as tests: "
              f"`backproof validate -s {cls.__name__}` gives the verdict.")
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 0


def price(a):
    option_inputs(spot=a.spot, strike=a.strike, days=a.days, vol=a.vol, rate=a.rate)
    if a.vol > 20:
        raise UsageError(f"--vol {a.vol:g} means {a.vol:.0%}: write 0.6 for 60% (at most 20)")
    t = a.days / 365
    exact = float(options.bs_price(a.spot, a.strike, t, a.rate, a.vol, a.type))
    simulated, error = options.mc_price_control(a.spot, a.strike, t, a.rate, a.vol, a.type)
    out = {"type": a.type, "black_scholes": exact, "monte_carlo": float(simulated), "monte_carlo_error": float(error),
           "greeks": options.greeks(a.spot, a.strike, t, a.rate, a.vol, a.type)}
    text = (f"{a.type}: Black-Scholes {exact:.6g} · Monte Carlo {simulated:.6g} ± {error:.2g}\n\n"
            + report.table(["Greek", "Value"], [(k, f"{v:.6g}") for k, v in out["greeks"].items()]))
    return out, text, 0


def implied(a):
    option_inputs(premium=a.premium, spot=a.spot, strike=a.strike, days=a.days, rate=a.rate)
    discounted = a.strike * np.exp(-a.rate * a.days / 365)
    floor = max((a.spot - discounted) if a.type == "call" else (discounted - a.spot), 0)
    if a.premium <= floor * (1 + 1e-9):
        raise UsageError(f"a premium of {a.premium:g} is not above the value without any volatility ({floor:g}): it determines none")
    vol = options.implied_vol(a.premium, a.spot, a.strike, a.days / 365, a.rate, a.type)
    if vol is None:
        raise UsageError("no volatility between 1% and 500% gives this premium")
    return {"implied_vol": float(vol)}, f"Implied volatility: {vol:.2%}", 0


def surface(a, ws):
    path = ws.data / a.file
    if path.parent != ws.data or not path.is_file():
        raise UsageError(f"no file {a.file} in {ws.data}: `backproof download-options`")
    try:
        chain = pd.read_csv(path)
    except ValueError as e:
        raise UsageError(f"{a.file}: {e}") from None
    needed = ["instrument_name", "bid_price", "ask_price", "mark_iv", "underlying_price", "creation_timestamp"]
    if any(c not in chain.columns for c in needed):
        raise UsageError(f"{a.file} is not a file of option quotes: it needs the columns {', '.join(needed)}")
    points = options.smile_points(chain)
    if not len(points):
        raise UsageError("no usable out-of-the-money quote in this file")
    key = f"surface_{path.stem}"
    days, money, vol, mark = points.T
    out = {"quotes": len(points), "expiries": len(set(days)), "median_gap_to_exchange_iv": float(np.median(np.abs(vol - mark))),
           "plot": report.surface(ws, key, points),
           "points": [{"days": round(float(d), 2), "moneyness": round(float(m), 4), "iv": round(float(v), 2)} for d, m, v, _ in points]}
    text = (f"{out['quotes']} quotes, {out['expiries']} expiries. Median gap to the exchange's own implied volatility: "
            f"{out['median_gap_to_exchange_iv']:.2f} points.\n\nPicture: {out['plot']}")
    expiries = sorted(set(days))
    shown = [expiries[i] for i in np.unique(np.linspace(0, len(expiries) - 1, min(len(expiries), 6)).astype(int))]
    graphs = [charts.scatter("Smile by expiry", "strike / forward", "implied volatility",
                             {f"{e:.0f} days": sorted(zip(money[days == e], vol[days == e] / 100)) for e in shown}, percent=True)]
    edges = np.linspace(money.min(), money.max() + 1e-9, 9)
    cells = [[float(np.median(vol[m]) / 100) if (m := (days == e) & (money >= lo) & (money < hi)).any() else None
              for lo, hi in zip(edges[:-1], edges[1:])] for e in expiries]
    graphs.append({**charts.heatmap("Implied volatility surface", "strike / forward", [f"{(lo + hi) / 2:.2f}" for lo, hi in zip(edges[:-1], edges[1:])],
                                    "days", [f"{e:.0f}" for e in expiries], cells, "Median of the quotes in each cell."),
                   "percent": True, "sequential": True})
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 0


def run_pairs(a, ws):
    both = common_closes(ws, a, [a.first, a.second], at_least=2)
    if a.window < 20 or len(both) < a.window + 30:
        raise UsageError(f"need a window of at least 20 and {a.window + 30} common dates ({len(both)} available)")
    if not 0 <= a.exit < a.entry < a.stop:
        raise UsageError("expected 0 <= exit < entry < stop")
    x, y = both.iloc[:, 0], both.iloc[:, 1]
    daily, entries, z = pairs.backtest(x, y, window=a.window, fee=ws.config["fee"] + ws.config["slippage"], entry=a.entry, exit=a.exit, stop=a.stop)
    equity = engine.compound(ws.config["cash"], daily, both.index[0])
    m = engine.metrics(equity, validate.periods_of(both, ws.config))
    key = f"pairs_{a.first}_{a.second}"
    tie = cointegration.engle_granger(x, y) if len(x) >= 60 else None
    graphs = charts.curves({"Pairs strategy": equity}, f"{a.first} against {a.second}")
    gap = pd.Series(z, index=both.index).dropna()
    graphs.append({**charts.line("Gap between the two, in standard deviations", {"Gap": gap}),
                   "levels": [{"value": v, "label": n} for v, n in ((a.entry, "enter"), (-a.entry, "enter"), (0, "zero"))]})
    out = {"pair": [a.first, a.second], "window": a.window, "entries": entries, "metrics": m, "cointegration": tie,
           "plot": charts.picture(ws, key, graphs)}
    text = (report.table(report.METRIC_HEADERS, [report.metric_row(f"{a.first}/{a.second}", m, entries)])
            + (f"\n\nCointegration over the whole period: statistic {tie['statistic']:.2f} against {tie['critical']['5%']:.2f} at 5%: "
               + ("the two series are tied together." if tie["cointegrated_at_5%"] else "no evidence that the gap tends to close.") if tie else "")
            + "\n\nBorrowing and funding costs of the short side are not counted. The test above looks at the whole period, which the "
            "strategy could not have known in advance.")
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 0


def value_at_risk(a, ws):
    symbol, prices = prices_of(ws, a)
    daily = prices.close.pct_change().dropna()
    if len(daily) < a.window + 100:
        raise UsageError(f"need at least {a.window + 101} bars")
    rows, limits = [], {}
    ahead = pd.concat([daily, pd.Series([np.nan], index=[daily.index[-1] + daily.index.to_series().diff().median()])])  # one bar to forecast
    for level in (0.95, 0.99):
        for name, forecast in risk.var_forecasts(ahead, level, window=a.window).items():
            r, f = daily.iloc[a.window:], forecast.iloc[a.window:len(daily)]
            hits = int((r < f).sum())
            if level == 0.99 and not name.startswith("Normal"):
                limits[name.replace("365 days", f"{a.window} bars")] = f
            rows.append({"level": level, "method": name.replace("365 days", f"{a.window} bars"), "next_day": float(forecast.iloc[-1]), "expected": (1 - level) * len(r),
                         "breaches": hits, "kupiec_p": risk.kupiec(hits, len(r), level)})
    text = (f"**{symbol}**: one-bar Value at Risk, tested on {len(daily) - a.window} bars. A method is doubtful when the p-value is below 0.05.\n\n"
            + report.table(["Level", "Method", "Next bar", "Expected breaches", "Observed", "Kupiec p-value"],
                           [(f"{r['level']:.0%}", r["method"], f"{r['next_day']:.2%}", f"{r['expected']:.0f}", r["breaches"], f"{r['kupiec_p']:.3f}") for r in rows]))
    out = {"symbol": symbol, "results": rows}
    recent = daily.iloc[a.window:].iloc[-600:]
    graphs = [charts.line("Returns against the 99% limit (latest bars)", {"Return": recent, **{n: f.reindex(recent.index) for n, f in limits.items()}},
                          percent=True),
              charts.distribution("Distribution of returns", charts.histogram(daily, 50), rows[3]["next_day"], "99% limit for the next bar",
                                  f"All {len(daily)} bars.", percent=True)]
    out["plot"] = charts.picture(ws, f"var_{symbol}", graphs)
    out["report"] = report.save(ws, f"var_{symbol}", out, text, graphs)
    return out, text, 0


def run_regimes(a, ws):
    symbol, prices = prices_of(ws, a)
    logs = np.log(prices.close).diff().dropna()
    cut = validate.split_point(prices, ws.config)
    train = logs.loc[logs.index < cut]
    start, trans, mean, std = regimes.fit_hmm(train.to_numpy())
    calm = pd.Series(regimes.forward(logs.to_numpy(), start, trans, mean, std)[0][:, 0], index=logs.index)
    stay, periods = regimes.mean_stay(trans), validate.periods_of(prices, ws.config)
    states = [{"regime": n, "mean_per_year": float(mean[i] * periods), "volatility_per_year": float(std[i] * np.sqrt(periods)),
               "stay_probability": float(trans[i, i]), "mean_stay_bars": float(stay[i])} for i, n in enumerate(("calm", "turbulent"))]
    key = f"regimes_{symbol}"
    broken = regimes.collapsed(train.to_numpy(), start, trans, mean, std)
    graphs = [charts.line("Probability of the turbulent regime", {"Turbulent": 1 - calm}, percent=True),
              charts.line(f"{symbol}: price", {symbol: prices.close}, log=True)]
    out = {"symbol": symbol, "fitted_before": str(cut.date()), "states": states, "collapsed": broken,
           "turbulent_probability_now": None if broken else float(1 - calm.iloc[-1]),
           "plot": charts.picture(ws, key, graphs)}
    text = (f"**{symbol}**: two states fitted on the returns before {cut:%Y-%m-%d}. Each probability uses returns up to its date, but the "
            "states themselves were fitted on that whole first part.\n\n"
            + report.table(["Regime", "Mean per year", "Volatility per year", "Chance of staying", "Mean stay (bars)"],
                           [(s["regime"], f"{s['mean_per_year']:+.0%}", f"{s['volatility_per_year']:.0%}", f"{s['stay_probability']:.3f}", f"{s['mean_stay_bars']:.0f}") for s in states])
            + ("\n\nThe fit collapsed: one state covers only a few bars or identical returns (unchanged closes, an extreme bar). These "
               "figures do not describe market regimes." if broken else f"\n\nTurbulent regime today: {out['turbulent_probability_now']:.0%}"))
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 0


def run_ml(a, ws):
    symbol, prices = prices_of(ws, a)
    rows, curves = [], {}
    for name in a.models:
        row, equity = ml.evaluate(prices, name, ws.config, a.horizon, a.train, a.test, a.threshold, a.short)
        rows.append(row)
        curves[name] = equity
    start = curves[a.models[0]].index[0]
    tail = prices.loc[start:]
    hold = engine.run(tail, validate.Replay([1.0] * len(tail)), **validate.costs(ws.config))
    reference = engine.metrics(hold.equity, validate.periods_of(prices, ws.config))
    curves["Buy and hold"] = hold.equity
    key = f"ml_{symbol}"
    graphs = [*charts.curves(curves, f"{symbol}: walk-forward models"),
              charts.bars("Sharpe ratio on unseen periods", [r["model"] for r in rows] + ["buy and hold"],
                          {"Sharpe": [r["sharpe"] for r in rows] + [reference["sharpe"]]})]
    out = {"symbol": symbol, "horizon": a.horizon, "train": a.train, "test": a.test, "results": rows, "buy_and_hold": reference,
           "plot": charts.picture(ws, key, graphs)}
    limit = ws.config["validate"]["max_p_value"]
    text = (f"**{symbol}**, unseen periods from {start:%Y-%m-%d}: {a.train} bars of training, next {a.test} predicted, target {a.horizon} bars ahead\n\n"
            + report.table(["Model", "Return", "Sharpe", "Max drawdown", "Trades", "Accuracy", "Majority guess", "Random timings as good"],
                           [(r["model"], report.percent(r["return"]), f"{r['sharpe']:.2f}", f"{r['max_drawdown']:.0%}", r["trades"], f"{r['accuracy']:.1%}",
                             f"{r['accuracy_of_always_guessing_the_majority']:.1%}", "never traded" if r["p_value"] is None else f"{r['p_value']:.1%}") for r in rows])
            + f"\n\nBuy and hold: {report.percent(reference['return'])}, Sharpe {reference['sharpe']:.2f}. A model whose last column is above {limit:.0%} "
            f"has not shown timing skill. With {len(rows)} model(s) tried, one passing by luck becomes more likely with each extra model.")
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 0


def run_web(a, ws):
    from backproof import web
    try:
        httpd = web.server(ws, a.port, tuple(a.allow_host or ()))
    except OSError as e:
        raise UsageError(f"cannot listen on port {a.port}: {e.strerror}") from None
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    print(f"backproof web on {url} (Ctrl+C to stop)", flush=True)
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()
    return {"url": url}, "stopped", 0


def common_closes(ws, a, symbols, at_least=60):
    if len(set(symbols)) != len(symbols):
        raise UsageError("each market once")
    frames = {s: data.load(ws, s, a.start, a.end) for s in symbols}
    data.check_together(frames)
    both = pd.concat([f.close.rename(s) for s, f in frames.items()], axis=1, join="inner").dropna()
    if len(both) < at_least:
        raise UsageError(f"only {len(both)} common dates: {at_least} are needed")
    return both


def run_cointegration(a, ws):
    both = common_closes(ws, a, [a.first, a.second])
    try:
        out = {"pair": [a.first, a.second], **cointegration.engle_granger(both[a.first], both[a.second])}
    except ValueError as e:
        raise UsageError(str(e)) from None
    half = f"{out['half_life_bars']:.0f} bars" if out["half_life_bars"] else "none (the gap does not pull back)"
    text = (f"**log({a.first}) against log({a.second})**, {out['observations']} common bars, hedge ratio {out['hedge_ratio']:.3f}\n\n"
            + report.table(["Statistic", "1%", "5%", "10%", "Lags", "Half-life of the gap"],
                           [(f"{out['statistic']:.2f}", *(f"{out['critical'][k]:.2f}" for k in ("1%", "5%", "10%")), out["lags"], half)])
            + "\n\n" + ("Cointegrated at 5%: the statistic is below the critical value." if out["cointegrated_at_5%"]
                         else "No evidence of cointegration at 5%.")
            + " The result depends on which series is on the left and on the period; testing many pairs will find some by luck.")
    spread = np.log(both[a.first]) - out["hedge_ratio"] * np.log(both[a.second])
    graphs = [{**charts.line("The gap over the whole period, in standard deviations", {"Gap": (spread - spread.mean()) / spread.std()}),
               "levels": [{"value": v, "label": ""} for v in (-2, 0, 2)]},
              charts.line("Prices, both starting at 1", {s: both[s] / both[s].iloc[0] for s in (a.first, a.second)}, log=True)]
    key = f"cointegration_{a.first}_{a.second}"
    out["plot"] = charts.picture(ws, key, graphs)
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 0


def run_portfolio(a, ws):
    if len(a.symbols) < 2:
        raise UsageError("a portfolio needs at least two markets")
    closes = common_closes(ws, a, a.symbols)
    if a.window < max(20, 2 * len(a.symbols)) or len(closes) < a.window + 60:
        raise UsageError(f"need a window of at least {max(20, 2 * len(a.symbols))} and {a.window + 60} common dates")
    rows, curves, history = [], {}, {}
    methods = list(dict.fromkeys(["equal", *a.methods]))
    for method in methods:
        try:
            daily, steps = portfolio.backtest(closes, method, a.window, a.rebalance, ws.config["fee"] + ws.config["slippage"])
        except ValueError as e:
            raise UsageError(str(e)) from None
        equity = engine.compound(ws.config["cash"], daily, closes.index[a.window])
        rows.append({"method": method, **engine.metrics(equity, validate.periods_of(closes, ws.config)), "last_weights": steps[-1]["weights"]})
        curves[method], history[method] = equity, steps
    key = "portfolio_" + "_".join(a.symbols)[:60]
    graphs = [*charts.curves(curves, "Portfolios"), charts.correlation(closes)]
    for method in [m for m in methods if m != "equal"][:3]:
        held = pd.DataFrame([s["weights"] for s in history[method]], index=pd.to_datetime([s["date"] for s in history[method]]))
        if len(held) > 1:
            graphs.append(charts.line(f"Weights chosen by {method}", {c: held[c] for c in held.columns[:8]}, percent=True))
    out = {"symbols": a.symbols, "window": a.window, "rebalance": a.rebalance, "results": rows, "plot": charts.picture(ws, key, graphs)}
    text = (f"**{', '.join(a.symbols)}**: weights from the previous {a.window} bars, every {a.rebalance} bars, long only, costs on every trade\n\n"
            + report.table(["Method", "Total return", "Per year", "Volatility", "Sharpe", "Max drawdown", "Last weights"],
                           [(r["method"], report.percent(r["return"]), report.percent(r["cagr"]), f"{r['volatility']:.0%}", f"{r['sharpe']:.2f}",
                             f"{r['max_drawdown']:.0%}", ", ".join(f"{k} {v:.0%}" for k, v in r["last_weights"].items())) for r in rows])
            + "\n\nEqual weights are the reference: a method that does not beat them after costs has not earned its complexity.")
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 0


def run_overfit(a, ws):
    cls = strategy.get(ws, a.strategy)
    symbol, label, prices = market_data(ws, a, cls)
    returns, used = validate.variant_returns(cls, prices, ws.config)
    try:
        found = overfit.pbo(returns, a.blocks)
    except ValueError as e:
        raise UsageError(str(e)) from None
    year = np.sqrt(validate.periods_of(optimize.clock(prices), ws.config))
    found = {**found, "chosen_sharpe_seen": found["chosen_sharpe_seen"] * year, "chosen_sharpe_unseen": found["chosen_sharpe_unseen"] * year}
    out = {"strategy": cls.__name__, "symbol": symbol, "variants": len(used), **found}
    text = (f"**{cls.__name__} on {label}**: {len(used)} variants, {a.blocks} blocks, {found['splits']} splits\n\n"
            + report.table(["Probability of overfitting", "Sharpe of the chosen variant, seen", "Same, unseen", "Splits where it then loses"],
                           [(f"{found['pbo']:.0%}", f"{found['chosen_sharpe_seen']:.2f}", f"{found['chosen_sharpe_unseen']:.2f}",
                             f"{found['share_unseen_loss']:.0%}")])
            + "\n\nNear 50% or above, picking the best variant tells nothing about the data it was not picked on.")
    key = key_for(ws, a, f"overfit_{cls.__name__}_{symbol}")
    graphs = [rank_chart(found["rank_counts"])]
    out["plot"] = charts.picture(ws, key, graphs)
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 0


def run_ml_cv(a, ws):
    symbol, prices = prices_of(ws, a)
    rows = [mlcv.evaluate(prices, m, ws.config, a.horizon, a.groups, a.test_groups, a.embargo, a.threshold, a.short) for m in a.models]
    out = {"symbol": symbol, "horizon": a.horizon, "groups": a.groups, "test_groups": a.test_groups, "embargo": a.embargo, "results": rows}
    text = (f"**{symbol}**: {a.groups} groups, {a.test_groups} held out at a time, purged, embargo {a.embargo} bars, target {a.horizon} bars ahead\n\n"
            + report.table(["Model", "Splits", "Histories", "Sharpe: worst", "median", "best", "Histories with a negative return"],
                           [(r["model"], r["splits"], r["paths"], f"{r['sharpe_worst']:.2f}", f"{r['sharpe_median']:.2f}", f"{r['sharpe_best']:.2f}",
                             f"{r['share_of_paths_losing']:.0%}") for r in rows])
            + "\n\nTraining here may use bars that come after a test group, so this measures stability, not what trading would have earned: "
            "use `ml` for that.")
    graphs = [charts.bars("Sharpe ratio across the histories", [r["model"] for r in rows],
                          {"Worst": [r["sharpe_worst"] for r in rows], "Median": [r["sharpe_median"] for r in rows],
                           "Best": [r["sharpe_best"] for r in rows]})]
    out["plot"] = charts.picture(ws, f"mlcv_{symbol}", graphs)
    out["report"] = report.save(ws, f"mlcv_{symbol}", out, text, graphs)
    return out, text, 0


def run_garch(a, ws):
    symbol, prices = prices_of(ws, a)
    if a.horizon > 10_000:
        raise UsageError("horizon of 10000 bars at most")
    logs = np.log(prices.close).diff().dropna()
    cut = validate.split_point(prices, ws.config)
    train, later = logs.loc[logs.index < cut], logs.loc[logs.index >= cut]
    try:
        params = garch.fit(train)
    except ValueError as e:
        raise UsageError(str(e)) from None
    predicted = pd.Series(garch.filtered(logs.to_numpy(), params), index=logs.index)
    rolling = (logs**2).shift(1).rolling(a.window).mean()
    kept = later.index[rolling.loc[later.index].notna()]
    squares = (logs.loc[kept] - params["mu"]) ** 2
    losses = {"GARCH(1,1)": garch.qlike(squares, predicted.loc[kept]), f"Rolling {a.window} bars": garch.qlike(squares, rolling.loc[kept])}
    periods = validate.periods_of(prices, ws.config)
    ahead = np.sqrt(garch.forecast(logs.to_numpy(), params, a.horizon) * periods)
    key = f"garch_{symbol}"
    graphs = [charts.line(f"{symbol}: volatility per year", {"GARCH": np.sqrt(predicted * periods),
                                                             f"Rolling {a.window}": np.sqrt(rolling * periods).dropna()}, percent=True)]
    out = {"symbol": symbol, "fitted_before": str(cut.date()), "parameters": params, "qlike_unseen": losses,
           "annualised_volatility_forecast": [float(v) for v in ahead], "plot": charts.picture(ws, key, graphs)}
    half = f"{params['half_life_bars']:.0f} bars" if params["half_life_bars"] else "none"
    text = (f"**{symbol}**: fitted before {cut:%Y-%m-%d}\n\n"
            + report.table(["omega", "alpha", "beta", "Persistence", "Half-life of a shock", "Long-run volatility"],
                           [(f"{params['omega']:.2e}", f"{params['alpha']:.3f}", f"{params['beta']:.3f}", f"{params['persistence']:.3f}", half,
                             f"{np.sqrt(params['long_run_variance'] * periods):.0%}")])
            + f"\n\nForecast quality on {len(kept)} later bars (QLIKE, lower is better): "
            + ", ".join(f"{k} {v:.4f}" for k, v in losses.items())
            + f"\n\nExpected volatility, next bar: {ahead[0]:.0%}; in {a.horizon} bars: {ahead[-1]:.0%}")
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 0


def run_hedge(a, ws):
    if min(a.days, a.implied, a.realised) <= 0 or a.cost < 0 or not 100 <= a.scenarios <= 200_000:
        raise UsageError("days and volatilities must be positive, cost not negative, scenarios between 100 and 200000")
    if not 0.01 <= a.moneyness <= 100 or max(a.implied, a.realised) > 20 or a.days > 36500:
        raise UsageError("moneyness between 0.01 and 100, volatilities up to 20 (2000%), days up to 36500")
    if any(not 1 <= s <= 5000 for s in a.steps) or max(a.steps) * a.scenarios > MAX_CELLS:
        raise UsageError(f"steps between 1 and 5000, and steps x scenarios at most {MAX_CELLS:,} (memory)")
    t, spot = a.days / 365, 100.0
    strike = spot * a.moneyness
    premium = float(options.bs_price(spot, strike, t, a.rate, a.implied, a.type))
    rows, spread = [], {}
    for steps in sorted(set(a.steps)):
        paths = hedging.simulate(spot, t, a.rate, a.realised, steps, a.scenarios, ws.config["seed"])
        pnl = hedging.hedge_paths(paths, strike, t, a.rate, a.implied, a.type, a.cost)
        rows.append({"rebalancings": steps, "mean": float(pnl.mean()), "std": float(pnl.std(ddof=1)), "worst_1%": float(np.quantile(pnl, 0.01)),
                     "share_losing": float((pnl < 0).mean())})
        spread[steps] = pnl
    out = {"premium": premium, "implied": a.implied, "realised": a.realised, "days": a.days, "type": a.type, "results": rows}
    text = (f"**Selling one {a.type}** (spot 100, strike {strike:g}, {a.days:g} days) for {premium:.3f}, hedged with its delta. Priced at "
            f"{a.implied:.0%} volatility, the market moves at {a.realised:.0%}; cost {a.cost:.2%} per trade; {a.scenarios} simulated paths.\n\n"
            + report.table(["Rebalancings", "Mean profit", "Standard deviation", "1% worst", "Paths losing"],
                           [(r["rebalancings"], f"{r['mean']:+.3f}", f"{r['std']:.3f}", f"{r['worst_1%']:+.3f}", f"{r['share_losing']:.0%}") for r in rows])
            + "\n\nHedging more often narrows the spread but pays more costs; the mean follows the gap between the two volatilities.")
    graphs = [charts.distribution(f"Profit when hedging {steps} times", charts.histogram(pnl, 40), 0.0, "break even",
                                  f"Premium received: {premium:.3f}.") for steps, pnl in list(spread.items())[:4]]
    graphs.insert(0, charts.bars("Spread of the result", [str(r["rebalancings"]) for r in rows], {"Standard deviation": [r["std"] for r in rows]},
                                 note="By number of rebalancings."))
    out["plot"] = charts.picture(ws, "hedge", graphs)
    out["report"] = report.save(ws, "hedge", out, text, graphs)
    return out, text, 0
