"""One function per command: returns (data, markdown text, exit code)."""
import hashlib
import json
import os
import re
import shlex
import sys
import time
import types
from pathlib import Path

import numpy as np
import pandas as pd

from backproof import charts, data, download, engine, hyperopt, ids, trials as trials_ledger, pairs_validate as pairs_checks, paper, trades as trades, ml, mlcv, multi, optimize, report, rules, strategy, stress, validate
from backproof.quant import cointegration, frontier, garch, hedging, options, overfit, pairs, portfolio, regimes, risk, sizing, trees
from backproof.workspace import DEFAULTS, OPTIONAL_LIBRARIES, UsageError, create


MAX_CELLS = 20_000_000  # simulated prices held in memory at once
DEFAULT_OPTIONS = {"quick": False, "blocks": 12, "metric": "sharpe", "train": 730, "test": 180, "jobs": 1, "enable_protections": False, "enable_dynamic_pairlist": False}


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
    changed = {k: getattr(a, k, None) for k in ("param", "start", "end", "detail", "blocks", "metric", "train", "test", *PAIRS_OPTIONS, "epochs", "hyperopt_loss", "min_trades",
                                                                           "random_state", "early_stop", "holdout", "spaces", "jobs", "enable_protections", "enable_dynamic_pairlist", "quick")}
    changed = {k: v for k, v in changed.items() if v not in (None, DEFAULT_OPTIONS.get(k))}
    changed.update({k: ws.config[k] for k in ("fee", "slippage", "cash", "seed") if ws.config[k] != DEFAULTS[k]})
    if not changed:
        return base
    return f"{base[:80]}_{hashlib.sha256(json.dumps(changed, sort_keys=True, default=str).encode()).hexdigest()[:6]}"


def init(a):
    created = create(a.path)
    text = (f"User directory ready in {a.path}\n" + "".join(f"- {c}\n" for c in created) +
            f"\nNext: cd {a.path} && backproof doctor   (then: backproof backtest -s SmaCross)" if created else f"{a.path} was already complete; nothing changed.")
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
    for r in rows:
        if r["name"] == "Cheater" and "cheat" not in r["doc"].lower():  # a directory made by an earlier version has no description of it
            r["doc"] = "A deliberate cheat (reads tomorrow's close): the example that `validate` must reject for look-ahead."
    long = getattr(a, "long", False)
    text = report.table(["Strategy", "Description", *(["Parameters"] if long else [])], [(r["name"], r["doc"] or "—", *([r["params"] or "—"] if long else [])) for r in rows])
    text += "".join(f"\n\n{file} did not load: {why}" for file, why in errors.items())
    text += "\n\nTry one: `backproof validate -s NAME` (`--long` shows the parameters)." if rows and not long else ""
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


PAIRS_OPTIONS = ("pairs", "exchange", "timeframe", "timerange", "max_open_trades", "stake_amount", "fee", "breakdown", "export", "set")


def backtest(a, ws):
    cls = strategy.get(ws, a.strategy)
    params = parameters(cls, a.param)
    if any(getattr(a, k, None) for k in PAIRS_OPTIONS):
        return pairs_backtest(a, ws, cls, params)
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
    has_levels = bool(levels.stop_level() or levels.take_profit)
    out = {"strategy": cls.__name__, "params": {**cls.params, **params}, "symbol": symbol, "start": str(prices.index[0].date()),
           "end": str(prices.index[-1].date()), "metrics": mine, **trades, "trades": result.trades, "fees": result.fees, "buy_and_hold": reference, "plot": picture,
           "stops": result.stops, "targets_reached": result.takes, "ambiguous_bars": result.ambiguous, "detail": a.detail}
    out["figures"] = validate.track_figures(result.equity, periods, hold.equity, result.targets, len(result.rounds))
    out["demo_data"] = bool(report.demo_names(symbol))
    text = (report.demo_banner(symbol) + f"**{cls.__name__} on {symbol}**, {out['start']} to {out['end']}, fee {ws.config['fee']:.2%} and slippage {ws.config['slippage']:.2%}\n\n"
            + report.table(report.METRIC_HEADERS, [report.metric_row(cls.__name__, mine, result.trades), report.metric_row("Buy and hold", reference, hold.trades)])
            + f"\n\nClosed trades: {trades['round_trips']} · won {report.ratio(trades['win_rate'], '.0%')} · "
              f"profit factor {report.ratio(trades['profit_factor'])} (the Trades column counts orders: opening and closing a position is two)"
            + (f"\n\n{result.stops} stops and {result.takes} targets; {result.ambiguous} bars reached both and were counted as stops."
               if has_levels else "")
            + ("\n\nThis strategy has no stop or target: --detail changes nothing." if detail is not None and not has_levels else "")
            + figures_block(out["figures"])
            + f"\n\nA backtest alone proves little: `backproof validate -s {cls.__name__}`")
    out["report"] = report.save(ws, name, out, text, graphs)
    return out, text, 0


def stake_of(text, ws):
    if text is None:
        return ws.config["stake_amount"]
    if text == "unlimited":
        return text
    try:
        value = float(text)
    except ValueError:
        raise UsageError('--stake-amount is "unlimited" or a positive amount') from None
    if not np.isfinite(value) or value <= 0:
        raise UsageError('--stake-amount is "unlimited" or a positive amount')
    return value


def overrides(items):
    """`--set stoploss=-0.1 --set minimal_roi='{"0": 0.05}'`: exit settings of the strategy, for the multi-pair backtest."""
    out = {}
    for item in items or []:
        key, sep, text = item.partition("=")
        if not sep or key not in trades.EXIT_ATTRIBUTES:
            raise UsageError(f"--set {item!r}: expected name=value with a name among {', '.join(trades.EXIT_ATTRIBUTES)}")
        try:
            out[key] = json.loads(text)
        except ValueError:
            raise UsageError(f"--set {item!r}: the value is written as JSON (-0.1, true, {{\"0\": 0.05}})") from None
    return out


def load_pairs(a, ws, cls, params):
    """Everything the multi-pair commands share: the pairs, their bars cut at the end of the period, and the first date to trade."""
    trades.refuse_slippage_model(ws.config)
    fee = getattr(a, "fee", None)
    if fee is not None:  # --fee as in Freqtrade: the fee per trade for this run, a fraction (0.001 is 0.1%)
        if not 0 <= fee <= 0.02:
            raise UsageError("--fee is a fraction per trade from 0 to 0.02 (0.001 means 0.1%)")
        ws.config["fee"] = fee
    for name, value in (("--symbol", a.symbol), ("--symbols", getattr(a, "symbols", None)), ("--detail", getattr(a, "detail", None)), ("--start", a.start),
                        ("--end", a.end)):
        if value:
            raise UsageError(f"{name} is not used with several pairs: " + ("use --timerange for the period" if name in ("--start", "--end") else
                                                                          "name the markets with --pairs"))
    if cls.multi:
        raise UsageError(f"{cls.__name__} trades several markets itself: use --symbols A B C, not --pairs")
    exchange = a.exchange or ws.config["exchange"]["name"]
    pairs = list(dict.fromkeys(a.pairs or ws.config["exchange"]["pair_whitelist"]))
    if not pairs:
        raise UsageError("no pair: use --pairs BTC/USDT ETH/USDT, or set pair_whitelist in backproof.json (`backproof new-config`)")
    if any(download.META.search(p) for p in pairs):
        raise UsageError("name the pairs: patterns are for download-data")
    for p in pairs:
        if "/" not in p and (ws.data / f"{p}.csv").is_file():  # DEMO_A: a price file, not a pair
            raise UsageError(f"{p} is a price file, not a pair: for one market write --symbol {p} (or --symbols A B for several). "
                             "--pairs wants BASE/QUOTE (BTC/USDT) and candles from `backproof download-data`")
    probe = instance(cls, params)
    timeframe = a.timeframe or probe.timeframe or ws.config["timeframe"]
    ids.step(timeframe)
    from backproof import freqtrade_compat
    freqtrade_compat.set_context(lambda p, tf: data.load(ws, ids.stem(exchange, ids.check_pair(p), tf)), timeframe, pairs)
    first, last = download.window(timerange=a.timerange, timeframe=timeframe) if a.timerange else (None, None)
    frames = {}
    for pair in pairs:
        name = ids.stem(exchange, ids.check_pair(pair), timeframe)
        try:
            frame = data.load(ws, name)
        except UsageError as e:
            raise UsageError(f"{e}. To get it: backproof download-data --exchange {exchange} --pairs {pair} --timeframes {timeframe}") from None
        frames[pair] = frame if last is None else frame[frame.index < last]
        if len(frames[pair]) < 2:
            raise UsageError(f"{pair}: no data before {last:%Y-%m-%d}")
    costs = validate.costs(ws.config)
    rules = trades.exit_rules(probe, stake_of(a.stake_amount, ws), a.max_open_trades or ws.config["max_open_trades"], costs["cash"], costs["fee"], costs["slippage"],
                              protect=bool(getattr(a, "enable_protections", False)) or getattr(a, "command", "") == "paper", step=ids.step(timeframe))
    if ws.config.get("pairlists") and (getattr(a, "enable_dynamic_pairlist", False) or getattr(a, "command", "") == "paper"):
        from backproof import pairlists
        rules = rules._replace(pairlist=pairlists.Dynamic(ws.config["pairlists"], frames, ids.step(timeframe), ws.config["seed"]))
    return exchange, pairs, timeframe, frames, first, last, probe, rules


def hole_notes(frames, timeframe):
    """Where a market that trades all the time has missing candles in the stored data: the figures skip over them."""
    notes = []
    for pair, frame in frames.items():
        count, largest = download.gaps(frame, timeframe)
        if count:
            notes.append(f"{pair}: {count} hole(s) in the stored candles, the largest {largest} bar(s) long (`backproof download-data` fills them)")
    return notes


def pairs_backtest(a, ws, cls, params):
    cls = hyperopt.with_exits(cls, {**strategy.stored_exits(ws, cls), **overrides(getattr(a, "set", None))})
    exchange, pairs, timeframe, frames, first, last, probe, rules = load_pairs(a, ws, cls, params)
    result = trades.run(frames, lambda p: instance(cls, params), rules, first)
    judged = trades.causality_all(lambda: instance(cls, params), frames, ws.config)
    periods = validate.periods_of(frames[pairs[0]], ws.config)
    metrics = engine.metrics(result.equity, periods)
    closed = trades.trade_stats(result.trades)
    per_pair, reasons = trades.by_pair(result.trades, frames, first), trades.by_reason(result.trades)
    tagged = trades.by_tag(result.trades)
    more = trades.more_stats(result.trades, result.equity)
    splits = {how: trades.breakdown(result.trades, how) for how in a.breakdown or []}
    shorts = sum(t.side < 0 for t in result.trades) + sum(o["side"] < 0 for o in result.open)
    key = key_for(ws, a, f"backtest_{cls.__name__}_{len(pairs)}pairs_{timeframe}")
    exported = None
    if a.export:
        exported = str(ws.result_path(key + "_trades", "csv"))
        pd.DataFrame([t._asdict() for t in result.trades]).to_csv(exported, index=False)
    graphs = [*charts.curves({cls.__name__: result.equity}, f"{len(pairs)} pairs, {timeframe}: equity"), charts.monthly(result.equity)]
    if result.trades:
        graphs += [charts.bars("Profit by pair", [r["pair"] for r in per_pair], {"Profit": [r["profit"] for r in per_pair]}),
                   charts.bars("Profit by way of leaving", [r["reason"] for r in reasons], {"Profit": [r["profit"] for r in reasons]}),
                   charts.distribution("Result of each closed trade", charts.histogram([t.ratio for t in result.trades]), 0.0, "zero",
                                       f"{len(result.trades)} closed trades, in percent of the stake.", percent=True)]
    out = {"strategy": cls.__name__, "params": {**cls.params, **params}, "exchange": exchange, "timeframe": timeframe, "pairs": pairs,
           "start": str(result.equity.index[1].date()), "end": str(result.equity.index[-1].date()),
           "settings": {"cash": rules.cash, "fee": rules.fee, "slippage": rules.slippage, "max_open_trades": rules.max_open, "stake_amount": rules.stake,
                        "minimal_roi": dict(probe.minimal_roi or {}), "stoploss": probe.stoploss, "trailing_stop": probe.trailing_stop,
                        "trailing_stop_positive": probe.trailing_stop_positive, "trailing_stop_positive_offset": probe.trailing_stop_positive_offset,
                        "trailing_only_offset_is_reached": probe.trailing_only_offset_is_reached},
           "metrics": metrics, **closed, "skipped_entries": result.skipped, "open_trades": result.open, "per_pair": per_pair, "by_reason": reasons,
           "breakdown": splits, "causality": judged, "valid": judged["status"] != "fail", "uses_shorts": bool(shorts),
           "more": more, "tags": tagged, "trades": [t._asdict() for t in result.trades[:5000]], "trades_truncated": len(result.trades) > 5000, "trades_file": exported,
           "plot": charts.picture(ws, key, graphs)}
    out["trades"] = [{k: (str(v) if isinstance(v, pd.Timestamp) else v) for k, v in t.items()} for t in out["trades"]]
    out["open_trades"] = [{k: (str(v) if isinstance(v, pd.Timestamp) else v) for k, v in t.items()} for t in result.open]
    text = (f"**{cls.__name__} on {len(pairs)} pairs**, {exchange}, {timeframe} bars, {out['start']} to {out['end']}; "
            f"{rules.max_open} open trades at most, stake {rules.stake if rules.stake == 'unlimited' else f'{rules.stake:g}'}, fee {rules.fee:.2%}, slippage {rules.slippage:.2%}\n\n"
            + ("" if out["valid"] else "**INVALID: the strategy fails the look-ahead check, so these figures mean nothing.**\n\n")
            + report.table(report.METRIC_HEADERS[:-1], [report.metric_row(cls.__name__, metrics)[:-1]])
            + f"\n\nClosed trades: {closed['closed_trades']} · won {report.ratio(closed['win_rate'], '.0%')} · profit factor "
              f"{report.ratio(closed['profit_factor'])} (money won over money lost) · profit {closed['profit']:+,.2f}"
              f" · {result.skipped['no_slot']} entries without a free slot, {result.skipped['no_cash']} the balance could not pay"
              + (f", {result.skipped['protected']} blocked by a protection" if result.skipped.get("protected") else "")
              + (f", {result.skipped['not_listed']} not in the pairlist of the day" if result.skipped.get("not_listed") else "")
              + (f", {result.skipped['refused']} refused by the strategy" if result.skipped.get("refused") else "")
              + (f", {result.skipped['unfilled']} limit entries the price never reached" if result.skipped.get("unfilled") else "")
            + (f"\n\n{len(result.open)} trade(s) still open at the end are valued in the account but are not closed trades: "
               + ", ".join(f"{o['pair']} ({o['unrealised']:+,.2f})" for o in result.open) if result.open else "")
            + "\n\n" + report.table(["Pair", "Closed", "Won", "Profit", "Market"],
                                      [(r["pair"], r["closed_trades"], report.ratio(r["win_rate"], ".0%"), f"{r['profit']:+,.2f}", report.percent(r["market"]) if r["market"] is not None else "—") for r in per_pair])
            + ("\n\n" + report.table(["Left by", "Trades", "Won", "Profit"], [(r["reason"], r["trades"], f"{r['win_rate']:.0%}", f"{r['profit']:+,.2f}") for r in reasons]) if reasons else "")
            + ("\n\n" + report.table(["More figures", ""], _more_rows(more)) if more else "")
            + ("\n\n" + report.table(["Entry tag", "Exit tag", "Trades", "Won", "Profit"], [(r["enter_tag"], r["exit_tag"], r["trades"], f"{r['win_rate']:.0%}", f"{r['profit']:+,.2f}") for r in tagged]) if tagged else "")
            + "".join(f"\n\nBy {how}:\n\n" + report.table(["Period", "Trades", "Profit"], [(r["period"], r["trades"], f"{r['profit']:+,.2f}") for r in rows])
                      for how, rows in splits.items())
            + f"\n\nLook-ahead check: {judged['summary']}"
            + "".join(f"\n\nWarning, {n}" for n in hole_notes(frames, timeframe))
            + "\n\nEach pair's strategy saw only its own bars. Costs, luck and overfitting are checked by `backproof validate` with the same options: a good result without it proves little."
            + (" Shorts were used: funding and borrowing costs are not counted." if shorts else "")
            + (f"\n\nTrades written to {exported}" if exported else ""))
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 0 if out["valid"] else 1


def run_hyperopt(a, ws):
    trades.refuse_slippage_model(ws.config)
    if a.holdout is not None and not 0 <= a.holdout < 0.9:
        raise UsageError("--holdout is the share of the period kept out of the search, from 0 to 0.9 (default 0.3)")
    cls = strategy.get(ws, a.strategy)
    params = parameters(cls, a.param)
    if cls.multi:
        raise UsageError(f"{cls.__name__} trades several markets itself: hyperopt searches the multi-pair backtest")
    spaces = hyperopt.expand_spaces(a.spaces)
    by_hand = overrides(a.set)
    clash = [k for k in by_hand if (k == "stoploss" and "stoploss" in spaces) or (k == "minimal_roi" and "roi" in spaces)
             or (k.startswith("trailing") and "trailing" in spaces)]
    if clash:
        raise UsageError(f"--set {', '.join(clash)}: also searched by the spaces asked for; fix it by hand or search it, not both")
    cls = hyperopt.with_exits(cls, by_hand)
    custom = {name: klass() for name, klass in strategy.load_classes(ws, hyperopt.HyperOptLoss).items()}
    hyperopt.loss_of(a.hyperopt_loss, trades.Result([], [], pd.Series([1.0, 1.0]), {}, None), None, 365.25, 0, custom)  # refuses an unknown loss at once
    exchange, pairs, timeframe, frames, first, last, probe, rules = load_pairs(a, ws, cls, params)
    judged = trades.causality_all(lambda: instance(cls, params), frames, ws.config)
    if judged["status"] == "fail":
        raise UsageError(f"{cls.__name__} fails the look-ahead check ({judged['summary']}): searching its settings would only find the best way to use the future")
    holdout = 0.3 if a.holdout is None else a.holdout
    union = frames[pairs[0]].index
    for f in frames.values():
        union = union.union(f.index)
    inside = union if first is None else union[union >= first]
    split = inside[int(len(inside) * (1 - holdout))].normalize() if holdout and len(inside) > 100 else None  # a whole day, so that --timerange can say it
    if split is not None and not ((inside < split).sum() > 30 and (inside >= split).sum() > 30):
        split = None
    train = {p: f if split is None else f[f.index < split] for p, f in frames.items()}
    periods = validate.periods_of(frames[pairs[0]], ws.config)
    bar = int(ids.step(timeframe).total_seconds() // 60)

    def build(klass, chosen):
        return klass(**{**cls.params, **params, **chosen})

    def rules_of(s):
        return trades.exit_rules(s, rules.stake, rules.max_open, rules.cash, rules.fee, rules.slippage, protect=bool(rules.protections), step=ids.step(timeframe))._replace(pairlist=rules.pairlist)

    seed = ws.config["seed"] if a.random_state is None else a.random_state
    epochs = a.epochs or 100
    shown = []
    done = hyperopt.search(cls, train, build, rules_of, periods, bar, spaces, epochs, a.hyperopt_loss, a.min_trades or 10, seed, first, a.early_stop or 0, jobs=a.jobs or 1, custom=custom,
                           say=lambda e: shown.append(e) or print(f"epoch {e.number}/{epochs}: loss {e.loss:.4g}, {e.trades} trades", file=sys.stderr, flush=True)
                           if (a.print_all or e.number % 10 == 0) else None)
    ranked = sorted(done, key=lambda e: e.loss)
    enough = [e for e in ranked if e.loss < hyperopt.LARGE / 2]
    unseen = []
    for e in enough[:5]:
        klass = hyperopt.with_exits(cls, e.exits)
        started = split if split is not None else first
        result = trades.run(frames, lambda p: build(klass, e.params), rules_of(build(klass, e.params)), started)
        m, stat = engine.metrics(result.equity, periods), trades.trade_stats(result.trades)
        unseen.append({"epoch": e.number, "trades": stat["closed_trades"], "profit": stat["profit"], "return": m["return"], "sharpe": m["sharpe"],
                       "max_drawdown": m["max_drawdown"]})
    trials_ledger.record(ws, cls.__name__, {trials_ledger.key_of(e.params, e.exits, f"{timeframe}:{','.join(pairs)}"): e.sharpe for e in done}, "hyperopt")  # the count `validate` deflates by
    luck = None
    if enough:
        klass = hyperopt.with_exits(cls, enough[0].exits)
        best_run = trades.run(train, lambda p: build(klass, enough[0].params), rules_of(build(klass, enough[0].params)), first)
        luck = hyperopt.luck_check(done, periods, best_run.equity, trials_ledger.recorded(ws, cls.__name__))
    key = key_for(ws, a, f"hyperopt_{cls.__name__}_{len(pairs)}pairs_{timeframe}")
    path = ws.result_path(key, "json")
    out = {"strategy": cls.__name__, "exchange": exchange, "pairs": pairs, "timeframe": timeframe, "spaces": spaces, "loss": a.hyperopt_loss,
           "epochs": len(done), "seed": seed, "min_trades": a.min_trades or 10, "search_period": [str(first.date()) if first is not None else None,
                                                                                                    str(split.date()) if split is not None else None],
           "holdout_from": str(split.date()) if split is not None else None, "settings": {"max_open_trades": rules.max_open, "stake_amount": rules.stake,
                                                                                         "cash": rules.cash, "fee": rules.fee, "slippage": rules.slippage},
           "set_by_hand": by_hand, "timerange_of_the_search": timerange_text(first, split, a.timerange), "best": None if not enough else enough[0]._asdict(), "unseen": unseen, "luck": luck,
           "all": [e._asdict() for e in done], "charts": hyperopt_charts(done)}
    path.write_text(json.dumps(out, indent=2, default=lambda v: v.item() if hasattr(v, "item") else str(v)) + "\n", "utf-8")
    out["report"] = str(path)
    exported = None
    best_unseen = next((u for u in unseen if enough and u["epoch"] == enough[0].number), None)
    losing = best_unseen is not None and best_unseen["profit"] <= 0
    if enough and not a.disable_param_export and not losing:
        target = strategy.stored_file(ws, cls.__name__)
        if not target.exists() or json.loads(target.read_text("utf-8") or "{}").get(strategy.STORED) == "backproof hyperopt":
            target.write_text(json.dumps({strategy.STORED: "backproof hyperopt", "strategy": cls.__name__, "params": enough[0].params, "exits": enough[0].exits,
                                          "loss": a.hyperopt_loss, "epoch": enough[0].number, "epochs": len(done)}, indent=2) + "\n", "utf-8")
            exported = str(target)
    out["exported_parameters"] = exported
    show = enough[:10] if not a.print_all else ranked
    unseen_by = {u["epoch"]: u for u in unseen}
    rows = [(e.number, e.trades, f"{e.profit:+,.2f}", report.ratio(e.sharpe), report.percent(e.max_drawdown) if e.max_drawdown is not None else "—", f"{e.loss:.4g}",
             json.dumps({**e.params, **e.exits}), (f"{unseen_by[e.number]['profit']:+,.2f} ({unseen_by[e.number]['trades']} trades)" if e.number in unseen_by else "—"))
            for e in show]
    text = (f"**Hyperopt of {cls.__name__}** on {len(pairs)} pairs, {timeframe} bars: {len(done)} epochs, loss {a.hyperopt_loss}, spaces {', '.join(spaces)}, seed {seed}"
            + (f"\n\nEvery epoch ran on the data before {split:%Y-%m-%d}; the best five were then run on the rest, which did not choose them." if split is not None
               else "\n\nNo data was kept out (--holdout 0): every figure below was chosen on the data it is measured on.")
            + "\n\n" + (report.table(["Epoch", "Trades", "Profit", "Sharpe", "Max drawdown", "Loss", "Settings", "Unseen profit"], rows) if rows else
                         "No candidate reached the minimum number of trades.")
            + (f"\n\nThe best of {luck['candidates']} candidates beats what luck alone would give with a probability of {luck['probability']:.0%} "
               f"(deflated Sharpe ratio; luck gives {luck['luck_sharpe']:.2f}). A high figure on the data that chose it proves little: look at the unseen column." if luck else "")
            + (f"\n\nBest, on the period it was searched on: `{best_command(out, enough[0]._asdict())}`" if enough else "")
            + ("\n\nThe best epoch was **not saved**: it lost money on the data it had not seen." if (enough and losing and not a.disable_param_export) else "")
            + (f"\n\nThe parameters of the best epoch were saved in {exported}: the next runs of {cls.__name__} use them (delete the file to go back; `--disable-param-export` to not write it)." if exported else "")
            + f"\n\nAll epochs are in {path}: `backproof hyperopt-list`, `backproof hyperopt-show`.")
    path.with_suffix(".md").write_text(text + "\n", "utf-8")  # so that the web page can show the search like any other report
    return out, text, 0


def hyperopt_charts(done):
    """How the search went, and whether the good settings form a plateau (many neighbours also good) or a lonely spike (luck)."""
    ok = [e for e in done if e.loss < hyperopt.LARGE / 2]
    if len(ok) < 3:
        return []
    best, graphs = float("inf"), []
    so_far = []
    for e in sorted(ok, key=lambda e: e.number):
        best = min(best, e.loss)
        so_far.append((e.number, best))
    graphs.append(charts.scatter("The search: loss of each epoch and the best so far (lower is better)", "epoch", "loss",
                                  {"each epoch": [(e.number, e.loss) for e in ok], "best so far": so_far}))
    columns = {}
    for e in ok:
        for key, value in {**e.params, **{k: v for k, v in e.exits.items() if k in ("stoploss", "max_open_trades")}}.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                columns.setdefault(key, []).append((value, e.loss))
    for key, points in list(columns.items())[:4]:
        if len({p[0] for p in points}) >= 3:
            graphs.append(charts.scatter(f"Loss by {key}: a plateau is more trustworthy than a spike", key, "loss", {"epochs": sorted(points)}))
    return graphs


def timerange_text(first, split, given):
    """The --timerange that makes `backtest` run exactly the period an epoch ran on: the search period, without the data kept out."""
    if split is None:
        return given
    return (f"{first:%Y%m%d}" if first is not None else "") + f"-{split:%Y%m%d}"


def best_command(found, epoch):
    """The `backtest` command that reproduces an epoch from a stored search."""
    parts = ["backproof", "backtest", "-s", found["strategy"], "--exchange", found["exchange"], "--pairs", *found["pairs"], "--timeframe", found["timeframe"],
             "--max-open-trades", str(found["settings"]["max_open_trades"]), "--stake-amount", str(found["settings"]["stake_amount"])]
    if found.get("timerange_of_the_search"):
        parts += ["--timerange", found["timerange_of_the_search"]]
    for k, v in epoch["params"].items():
        parts += ["--param", f"{k}={v}"]
    for k, v in {**found["set_by_hand"], **epoch["exits"]}.items():
        if k == "max_open_trades":
            parts[parts.index("--max-open-trades") + 1] = str(v)
            continue
        parts += ["--set", f"{k}={json.dumps(v)}"]
    return " ".join(shlex.quote(str(p)) for p in parts)


def hyperopt_files(ws):
    return sorted(ws.results.glob("hyperopt_*.json"), key=lambda p: p.stat().st_mtime, reverse=True) if ws.results.is_dir() else []


def hyperopt_list(a, ws):
    rows = []
    for path in hyperopt_files(ws):
        found = json.loads(path.read_text("utf-8"))
        best = found.get("best")
        rows.append({"file": path.stem, "strategy": found["strategy"], "epochs": found["epochs"], "loss": found["loss"], "pairs": found["pairs"],
                     "timeframe": found["timeframe"], "best_epoch": best and best["number"], "best_loss": best and best["loss"],
                     "unseen_profit_of_best": next((u["profit"] for u in found["unseen"] if best and u["epoch"] == best["number"]), None)})
    text = report.table(["Result", "Strategy", "Epochs", "Loss", "Best epoch", "Best loss", "Unseen profit"],
                        [(r["file"], r["strategy"], r["epochs"], r["loss"], r["best_epoch"] or "—", "—" if r["best_loss"] is None else f"{r['best_loss']:.4g}",
                          "—" if r["unseen_profit_of_best"] is None else f"{r['unseen_profit_of_best']:+,.2f}") for r in rows]) if rows else "No hyperopt result yet."
    return rows, text, 0


def hyperopt_show(a, ws):
    files = hyperopt_files(ws)
    path = next((p for p in files if p.stem == a.name), None) if a.name else (files[0] if files else None)
    if path is None:
        raise UsageError("no such hyperopt result: `backproof hyperopt-list`")
    found = json.loads(path.read_text("utf-8"))
    chosen = next((e for e in found["all"] if e["number"] == a.epoch), None) if a.epoch else found["best"]
    if chosen is None:
        raise UsageError("no such epoch" if a.epoch else "this search found no candidate with enough trades")
    epoch = hyperopt.Epoch(**chosen)
    command = best_command(found, chosen)
    text = (f"**{found['strategy']}**, {path.stem}, epoch {epoch.number}: {epoch.trades} trades, profit {epoch.profit:+,.2f}, loss {epoch.loss:.4g}\n\n```json\n"
            + json.dumps({"params": epoch.params, "exits": epoch.exits}, indent=2) + f"\n```\n\nTo run it: `{command}`")
    return {"file": path.stem, "epoch": chosen, "command": command}, text, 0


def list_hyperoptloss(a):
    return [{"loss": k, "means": v} for k, v in hyperopt.LOSSES.items()], report.table(["Loss", "Smaller is better, and it is"], list(hyperopt.LOSSES.items())), 0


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
    out["demo_data"] = bool(report.demo_names(symbol))
    text = report.demo_banner(symbol) + f"**{symbol}**\n\n" + report.table(report.METRIC_HEADERS, [report.metric_row(r["strategy"], r, r["trades"]) for r in rows])
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 0


def run_optimize(a, ws):
    cls = strategy.get(ws, a.strategy)
    symbol, label, prices = market_data(ws, a, cls)
    out = optimize.optimize(cls, prices, ws.config, a.metric, a.top)
    out["symbol"] = symbol
    trials_ledger.record(ws, cls.__name__, {trials_ledger.key_of(p, where=symbol): sharpe for p, sharpe in out.pop("tried")}, "optimize")
    chart = out.pop("parameter_map")
    graphs = [chart] if chart else None
    if graphs:
        charts.picture(ws, key_for(ws, a, f"optimize_{cls.__name__}_{symbol}"), graphs)
    rows = [(r["params"], f"{r['sharpe']:.2f}", report.percent(r["cagr"]), f"{r['out_of_sample']['sharpe']:.2f}", report.percent(r["out_of_sample"]["cagr"])) for r in out["top"]]
    shown = f" (showing {len(out['top'])}; --top for more)" if len(out["top"]) < out["combinations"] else ""
    out["demo_data"] = bool(report.demo_names(a.symbols or [symbol]))
    text = (report.demo_banner(a.symbols or [symbol]) + f"**{cls.__name__} on {label}**: {out['combinations']} combinations ranked by {a.metric} before {out['split']}{shown}; "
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
    out["demo_data"] = bool(report.demo_names(a.symbols or [symbol]))
    text = (report.demo_banner(a.symbols or [symbol]) + f"**{cls.__name__} on {label}**, parameters re-chosen on {a.train} bars, traded on the next {a.test}\n\n"
            + report.table(["From", "To", "Parameters", "Sharpe when chosen", "Return afterwards"],
                           [(w["from"], w["to"], w["params"], f"{w['train_sharpe']:.2f}", report.percent(w["test_return"])) for w in out["windows"]])
            + (f"\n\nThe last {out['unused_bars']} bars (from {out['unused_from']}) are left out: they do not fill a window of {a.test}."
               if out["unused_bars"] else "")
            + "\n\nOnly unseen periods:\n\n" + report.table(report.METRIC_HEADERS, [report.metric_row("Walk-forward", out["unseen"])]))
    out["report"] = report.save(ws, key, out, text, graphs)
    return out, text, 0


def checks_table(checks, mark, explain=False):
    """The table of the checks; `--explain` adds the question each one asks."""
    if not explain:
        return report.table(["Check", "Result", "What was found"], [(c["check"], mark[c["status"]], c["summary"]) for c in checks])
    return report.table(["Check", "What it asks", "Result", "What was found"], [(c["check"], validate.STEPS.get(c["check"], ""), mark[c["status"]], c["summary"]) for c in checks])


def run_start(a):
    """`backproof start`: five minutes, offline, on the demo data: a backtest, a quick validation, what the verdict means, and what to do next."""
    from pathlib import Path
    from backproof import cli
    from backproof.workspace import Workspace
    root = Path(a.path)
    made = [] if (root / "backproof.json").is_file() else create(root)
    ws = Workspace(root)
    parser = cli.build_parser()
    parts, results = [], {}
    for title, argv in (("1. A backtest of the example strategy SmaCross", ["backtest", "-s", "SmaCross"]),
                        ("2. Trying to break it (a quick run: fewer random draws)", ["validate", "-s", "SmaCross", "--quick"])):
        args = parser.parse_args(["--dir", str(root), *argv])
        args.from_start = True
        out, text, _ = args.func(args, ws)
        parts.append(f"## {title}\n\n{text}")
        results[argv[0]] = out
    words = f"cd {root}" if str(root) != "." else "(you are in it)"
    nxt = ("## What now\n\n"
           "- Read what the verdict means: `backproof explain random_timing`, `backproof glossary`, docs/lire-un-verdict.md.\n"
           "- Make a strategy of your own, without code: `backproof build-strategy MyDip --preset rsi_dip`, then `backproof backtest -s MyDip` and `backproof validate -s MyDip`.\n"
           "- See where a result is fragile: `backproof stress -s SmaCross`.\n"
           "- Use real prices (network): `backproof download-data BTC/USDT --start 2019-01-01`, then `backproof validate -s SmaCross --symbol BTCUSDT`.\n"
           f"- Everything is in `{root}` ({words}); `backproof doctor` says what is installed and missing. Nothing here placed an order, and nothing ever does unless you start `trade` yourself.")
    return {"directory": str(root), "created": made, **results}, "\n\n".join(parts) + "\n\n" + nxt, 0


def run_explain(a):
    """`backproof explain random_timing`, `backproof explain sharpe`: one entry; without a word, the list."""
    from backproof import glossary
    if not a.word:
        return run_glossary(a)
    found = glossary.explain(" ".join(a.word))
    return {"entries": found}, "\n\n".join(found.values()), 0


def run_glossary(a):
    from backproof import glossary
    found = glossary.entries()
    return {"entries": found}, "\n".join(f"- **{term}**: {text}" for term, text in found.items()) + "\n\n`backproof explain WORD` shows one entry.", 0


def finish_validation(ws, key, out, text, graphs, quiet=False):
    """Saves the report and ends the text with where it is; a rejection (exit code 1) is said on stderr to be a result, not a crash."""
    path = ws.result_path(key, "md")
    try:
        shown = os.path.relpath(path) if not os.path.relpath(path).startswith("..") else str(path)
    except ValueError:  # another drive (Windows): the full path
        shown = str(path)
    text += (f"\n\nReport written to {shown} (with a .json and a .png beside it); print it again with `backproof show-report {path.stem}`.")
    out["report"] = report.save(ws, key, out, text, graphs)
    if out["failed"] and not quiet:
        print("note: exit code 1 means the verdict is REJECTED, a normal result and not a crash; the failed checks are named above.", file=sys.stderr)
    return out, text, 1 if out["failed"] else 0


def progress_to_stderr():
    """One line per check on stderr, so that a validation that takes a minute is not silent (stdout stays the result)."""
    started = time.monotonic()

    def say(number, total, name, what):
        print(f"[{number}/{total}] {name}: {what} ({time.monotonic() - started:.0f} s)", file=sys.stderr, flush=True)
    return say


def looking_settings(ws, params):
    """What makes two validations the same look: the parameters, and the settings that change the figures."""
    drawn = ("random_runs", "perturbations")  # how many draws: a quick run is not a different look
    return {"params": params, "validate": {k: v for k, v in ws.config["validate"].items() if k not in drawn}, "fee": ws.config["fee"], "slippage": ws.config["slippage"], "seed": ws.config["seed"],
            "model": ws.config["slippage_model"]}


def looks_note(name, looks):
    """A warning from the second validation of a strategy on the same data on: the part after the split is no longer unseen."""
    if looks["distinct"] < 2:
        return ""
    return (f"\n\n**{name} has been validated {looks['distinct']} times on this data with different settings ({looks['runs']} runs since {looks['first']})**: the part after the split "
            "date is no longer unseen, since each change was made after seeing it. Read `out_of_sample` and `positive_after_split` with that in mind; `backproof trials -s " + name + "` shows the journal.")


def run_trials(a, ws):
    """`backproof trials -s NAME`: the combinations tried and the times the later data was looked at, for a strategy."""
    if a.strategy is None:
        raise UsageError("which strategy? `backproof trials -s NAME`")
    strategy.get(ws, a.strategy)  # an unknown name is said to be unknown (with the available ones), not shown as an empty journal
    found = trials_ledger.journal(ws, a.strategy)
    rows = [(k, v["distinct"], v["runs"], v["first"], v["last"]) for k, v in found["looks"].items()]
    text = (f"**{a.strategy}**: {found['trials']} combinations tried by " + (", ".join(f"{n} run(s) of {s}" for s, n in found["sources"].items()) or "no search")
            + " (they raise the bar of the deflated Sharpe ratio).\n\n"
            + (report.table(["Data (fingerprint)", "Different settings validated", "Runs", "First", "Last"], rows) if rows else "Not validated yet.")
            + "\n\nEach validation with different settings on the same data uses up a little of the part after the split date. Delete the strategy's entry in results/trials.json to start counting again.")
    return found, text, 0


def figures_block(figures):
    """What the length of the history allows to say (interval of the Sharpe ratio, alpha and beta), under the gates; empty when there is nothing."""
    text = validate.figures_text(figures or {})
    return f"\n\n**What the history allows**\n\n{text}" if text else ""


def gates_text(gates, mark):
    """The plain gates, below the verdict: they do not change it."""
    return ("\n\n**Gates** (a plain reading of the same run; they do not change the verdict)\n\n"
            + report.table(["Gate", "Result", "Rule", "What was found"], [(g["gate"], mark[g["status"]], g["rule"], g["found"]) for g in gates]))


def pairs_validate(a, ws, cls, params):
    cls = hyperopt.with_exits(cls, {**strategy.stored_exits(ws, cls), **overrides(a.set)})
    instance(cls, params)
    exchange, pairs, timeframe, frames, first, last, probe, rules = load_pairs(a, ws, cls, params)
    out, base = pairs_checks.validate(cls, params, frames, rules, first, ws.config, trials_ledger.recorded(ws, cls.__name__), progress_to_stderr())
    out["symbol"] = f"{len(pairs)}pairs_{timeframe}"
    out["looks"] = trials_ledger.look(ws, cls.__name__, trials_ledger.fingerprint(frames), looking_settings(ws, params))
    graphs = validation_charts(cls.__name__, out["checks"], base.equity)
    mark = {"pass": "PASS", "fail": "FAIL", "warn": "WARN", "skipped": "SKIP", "n/a": "N/A"}
    text = (f"**Validation of {cls.__name__} on {len(pairs)} pairs** ({', '.join(pairs)}), {timeframe} bars, {out['start']} to {out['end']}, "
            f"{rules.max_open} open trades at most, parameters {out['params'] or 'none'}\n\n"
            + report.table(["Check", "Result", "What was found"], [(c["check"], mark[c["status"]], c["summary"]) for c in out["checks"]])
            + f"\n\n**Verdict: {out['verdict'].upper()}**" + (f" (failed: {', '.join(out['failed'])})" if out["failed"] else "")
            + f"\n\n{out['summary']}"
            + gates_text(out["gates"], mark) + figures_block(out.get("figures")) + looks_note(cls.__name__, out["looks"])
            + "\n\nEach pair's strategy saw only its own bars; the checks apply to the whole account.")
    key = key_for(ws, a, f"validate_{cls.__name__}_{out['symbol']}")
    charts.picture(ws, key, graphs)
    return finish_validation(ws, key, out, text, graphs, getattr(a, "from_start", False))


def run_validate(a, ws):
    if getattr(a, "quick", False):  # fewer random draws: a first look, never a basis for a decision
        ws.config["validate"] = {**ws.config["validate"], "random_runs": min(ws.config["validate"]["random_runs"], 60),
                                 "perturbations": min(ws.config["validate"]["perturbations"], 30)}
    cls = strategy.get(ws, a.strategy)
    params = parameters(cls, a.param)
    instance(cls, params)
    if any(getattr(a, k, None) for k in PAIRS_OPTIONS if k not in ("breakdown", "export")):
        return pairs_validate(a, ws, cls, params)
    if a.symbols or cls.multi:
        frames = frames_of(ws, a, cls)
        out = multi.validate(cls, frames, ws.config, params, trials_ledger.recorded(ws, cls.__name__), progress_to_stderr())
        symbol = "_".join(a.symbols)[:60]
        equity = multi.run(frames, cls(**params), **validate.costs(ws.config)).equity
    else:
        symbol, prices = prices_of(ws, a)
        detail = detail_of(ws, a, prices)
        out = validate.validate(cls, prices, ws.config, params, detail, trials_ledger.recorded(ws, cls.__name__), progress_to_stderr())
        equity = engine.run(prices, cls(**params), detail=detail, **validate.costs(ws.config)).equity
    out["symbol"] = symbol
    out["looks"] = trials_ledger.look(ws, cls.__name__, trials_ledger.fingerprint(frames if (a.symbols or cls.multi) else prices),
                                      looking_settings(ws, params))
    graphs = validation_charts(cls.__name__, out["checks"], equity)
    mark = {"pass": "PASS", "fail": "FAIL", "warn": "WARN", "skipped": "SKIP", "n/a": "N/A"}
    shown = a.symbols if a.symbols else [symbol]
    out["demo_data"] = bool(report.demo_names(shown))
    text = (report.demo_banner(shown) + f"**Validation of {cls.__name__} on {', '.join(a.symbols) if a.symbols else symbol}**, {out['start']} to {out['end']}, parameters {out['params'] or 'none'}\n\n"
            + checks_table(out["checks"], mark, getattr(a, "explain", False))
            + f"\n\n**Verdict: {out['verdict'].upper()}**" + (f" (failed: {', '.join(out['failed'])})" if out["failed"] else "")
            + f"\n\n{out['summary']}"
            + (f"\n\n**QUICK RUN**: fewer random draws ({ws.config['validate']['random_runs']} random timings, {ws.config['validate']['perturbations']} noisy histories): "
               "a first look, not a basis for a decision. Run without --quick before relying on it." if getattr(a, "quick", False) else "")
            + gates_text(out["gates"], mark) + figures_block(out.get("figures")) + looks_note(cls.__name__, out["looks"]))
    key = key_for(ws, a, f"validate_{cls.__name__}_{symbol}")
    charts.picture(ws, key, graphs)
    return finish_validation(ws, key, out, text, graphs, getattr(a, "from_start", False))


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
    out["demo_data"] = bool(report.demo_names(symbol))
    text = (report.demo_banner(symbol) + f"**Stress report: {cls.__name__} on {symbol}**, {out['start']} to {out['end']}, parameters {out['params'] or 'none'}\n\n"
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
        httpd = web.server(ws, a.port, tuple(a.allow_host or ()), bool(a.allow_keys))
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
    out["demo_data"] = bool(report.demo_names(a.symbols or [symbol]))
    text = (report.demo_banner(a.symbols or [symbol]) + f"**{cls.__name__} on {label}**: {len(used)} variants, {a.blocks} blocks, {found['splits']} splits\n\n"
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


def run_paper(a, ws):
    """Paper trading: run a strategy forward on real candles, sending no order anywhere (docs/live-trading.md)."""
    trades.refuse_slippage_model(ws.config)
    import time
    cls = strategy.get(ws, a.strategy)
    params = parameters(cls, a.param)
    cls = hyperopt.with_exits(cls, {**strategy.stored_exits(ws, cls), **overrides(a.set)})
    since = download.window(timerange=f"{a.since}-")[0] if a.since else pd.Timestamp(download.now().floor("D"))
    options = hashlib.sha256(json.dumps([a.timeframe, a.stake_amount, a.max_open_trades, a.since, a.param, a.set], default=str).encode()).hexdigest()[:6]
    name = a.name or f"{cls.__name__}_{'_'.join(a.pairs or ['whitelist'])}"[:70].replace("/", "") + (f"_{options}" if any((a.timeframe, a.stake_amount, a.max_open_trades, a.since, a.param, a.set)) else "")
    path = ws.result_path(f"paper_{name}", "json")
    stop = ws.root / "STOP"
    runs = 1 if a.once else a.max_runs
    last = None
    count = 0
    while True:
        count += 1
        shown = argparse_namespace(a)
        probe = instance(cls, params)
        timeframe = a.timeframe or probe.timeframe or ws.config["timeframe"]
        exchange = a.exchange or ws.config["exchange"]["name"]
        pairs = list(dict.fromkeys(a.pairs or ws.config["exchange"]["pair_whitelist"]))
        if not pairs:
            raise UsageError("no pair: use --pairs BTC/USDT ETH/USDT, or set pair_whitelist in backproof.json")
        if not a.no_download:
            download.run(ws, exchange, pairs, [timeframe], first=since - pd.Timedelta(days=a.warmup_days), last=None)
        before = paper.read(path)
        _, pairs, timeframe, frames, _, _, probe, rules = load_pairs(shown, ws, cls, params)
        if rules.stake == "unlimited":
            raise UsageError("paper trading needs a stake amount: --stake-amount 100 (or stake_amount in backproof.json)")
        told = (before or {}).get("closed", [])
        story = paper.cycle(frames, lambda p: instance(cls, params), rules, since, [paper.key(t) for t in told], told)
        judged = trades.causality_all(lambda: instance(cls, params), frames, ws.config)
        story["valid"] = judged["status"] != "fail"
        paper.save(path, story)
        last = story
        if not getattr(a, "json", False):
            print(f"[{story['as_of']}] equity {story['equity']:,.2f}, {len(story['closed'])} closed, {len(story['open'])} open"
                  + "".join(f"\n  new trade: {t['pair']} {'long' if t['side'] > 0 else 'short'} {t['entered']} -> {t['left']} {t['profit']:+,.2f} ({t['reason']})"
                            for t in story["new_closed"])
                  + (f"\n  wanted at the next open: {story['wanted_at_next_open']}" if story["wanted_at_next_open"] else "")
                  + (f"\n  WARNING: {len(story['revised'])} trade(s) told earlier are different now: the stored candles changed since the last cycle "
                     "(a re-download revises history): " + ", ".join(f"{t['pair']} {t['entered']}" for t in story["revised"][:5]) if story["revised"] else "")
                  + "".join(f"\n  warning: only {n} bars before --since for {p}: a strategy with a long window has not started yet (--warmup-days)"
                            for p, n in story["bars_before_since"].items() if n < 100)
                  + ("" if story["valid"] else "\n  INVALID: the strategy fails the look-ahead check"), flush=True)
        if runs and count >= runs or stop.exists():
            break
        time.sleep(a.every if a.every is not None else max(int(ids.step(timeframe).total_seconds()) + 20, 20))
    out = {k: v for k, v in last.items() if k != "result"}
    out["report"] = str(path)
    return out, f"Paper trading of {cls.__name__}: equity {last['equity']:,.2f} as of {last['as_of']}; the story is in {path}. No order was sent anywhere.", 0 if last["valid"] else 1


def run_trade(a, ws):
    """Live trading on Binance spot: the sandbox unless --live; see docs/live-trading.md."""
    trades.refuse_slippage_model(ws.config)
    import time
    from backproof import __version__, live, notify, trade, venues
    if (a.exchange or "binance") != "binance":
        raise UsageError("live trading is only available on binance (spot)")
    stake = stake_of(a.stake_amount, ws)
    max_open = a.max_open_trades or ws.config["max_open_trades"]
    if a.daily_loss_limit is not None and not a.daily_loss_limit > 0:
        raise UsageError("--daily-loss-limit is a positive amount")
    limits = live.Limits(stake, max_open, a.daily_loss_limit)
    live.check_limits(limits)
    sandbox = not a.live
    cls = strategy.get(ws, a.strategy)
    params = parameters(cls, a.param)
    cls = hyperopt.with_exits(cls, {**strategy.stored_exits(ws, cls), **overrides(a.set)})
    probe = instance(cls, params)
    if hasattr(probe, "custom_entry_price"):
        raise UsageError("custom_entry_price is not run by `trade` yet (backtest, validate, hyperopt and paper run it): the live price comes from entry_pricing")
    if getattr(probe, "position_adjustment_enable", False):
        raise UsageError("position_adjustment_enable is not run by `trade` yet (backtest, hyperopt, validate and paper run it): the live bot does not add to or cut a position")
    timeframe = a.timeframe or probe.timeframe or ws.config["timeframe"]
    pairs = list(dict.fromkeys(a.pairs or ws.config["exchange"]["pair_whitelist"]))
    if not pairs or any(download.META.search(p) for p in pairs):
        raise UsageError("name the pairs with --pairs BTC/USDT ETH/USDT (no patterns)")
    mode = "sandbox" if sandbox else "live"
    rules = trades.exit_rules(probe, stake, max_open, ws.config["cash"], ws.config["fee"], ws.config["slippage"], protect=True, step=ids.step(timeframe))
    judged = trades.causality_all(lambda: instance(cls, params), {p: data.load(ws, ids.stem("binance", p, timeframe)) for p in pairs}, ws.config)
    if judged["status"] == "fail":
        raise UsageError(f"{cls.__name__} fails the look-ahead check ({judged['summary']}): it would trade on the future in backtests and on nothing real live")
    venue = venues.get("binance", ws.root, sandbox)
    folder = ws.root / "live"
    journal, state, stop = live.Journal(folder / f"journal-{mode}.jsonl"), folder / f"state-{mode}.json", ws.root / "STOP"
    print(("SANDBOX: the test network, no real money." if sandbox else "REAL MONEY.") + f" {cls.__name__} on {', '.join(pairs)}, {timeframe} bars. "
          "A STOP file in this directory stops all orders.", flush=True)
    runs = 1 if a.once else a.max_runs
    count, last = 0, None
    notices = notify.from_env(ws.root)
    notices.drain()
    control = notify.Control(venue, journal, pairs, limits, stop, __version__)
    with trade.Lock(folder / "lock"):
        while True:
            count += 1
            try:
                last = trade.cycle(ws, cls, params, venue, journal, pairs, timeframe, rules, limits, state, stop, a.max_slippage, a.max_age, control=control, equity_stop=a.equity_stop)
            except (live.Timeout, live.Rejected, OSError) as e:  # the network or the exchange hiccuped: ask again next cycle
                notices.send(f"[{mode}] cycle failed, trying again: {type(e).__name__}: {str(e)[:200]}")
                print(f"cycle failed ({type(e).__name__}): trying again next cycle", flush=True)
                if a.once or (runs and count >= runs):
                    raise
                last = {"failed": True}
                notices.wait(30, control)
                continue
            except Exception as e:
                notices.send(f"[{mode}] the bot stopped: {type(e).__name__}: {str(e)[:300]}")
                raise
            notices.cycle(mode, last)
            if last.get("equity_stop"):
                notices.send(f"[{mode}] EQUITY STOP: profit {last['equity_stop']['now']:+,.2f} from a best of {last['equity_stop']['peak']:+,.2f}. Orders are stopped (STOP file).")
            print(f"[{last.get('bar', 'halted')}] held {last.get('held', {})}, lost today {last.get('lost_today', 0):.2f}"
                  + (f", DIFFERENCES {last['differences']}" if last.get("differences") else ""), flush=True)
            if runs and count >= runs:  # a STOP file only pauses the orders: /start or deleting the file goes on
                break
            width = ids.step(timeframe)
            notices.wait(a.every if a.every is not None else max((trade.now().floor(width) + width + pd.Timedelta(seconds=20) - trade.now()).total_seconds(), 20), control)
    return {"mode": mode, "last": last, "journal": str(journal.path)}, f"{mode} cycle done; journal in {journal.path}. Nothing was sent when a STOP file exists.", 0


def argparse_namespace(a):
    """The options the multi-pair loader reads, without the ones paper trading does not use."""
    import argparse
    return argparse.Namespace(symbol=None, symbols=None, detail=None, start=None, end=None, pairs=a.pairs, exchange=a.exchange, timeframe=a.timeframe,
                              timerange=None, max_open_trades=a.max_open_trades, stake_amount=a.stake_amount)


def run_kelly(a, ws=None):
    """Kelly fraction of a bet, of a strategy's returns or of an asset's returns."""
    if a.win_rate is not None:
        if a.odds is None:
            raise UsageError("a bet needs --win-rate and --odds (what a won unit pays)")
        try:
            full = sizing.kelly_bet(a.win_rate, a.odds)
        except ValueError as e:
            raise UsageError(str(e)) from None
        grid = np.linspace(0, min(2 * max(full, 0.05), 1.0), 41)
        rets = np.array([a.odds, -1.0])
        weights = np.array([a.win_rate, 1 - a.win_rate])
        curve = [float(np.sum(weights * np.log(1 + f * rets))) for f in grid]
        what = f"a bet won {a.win_rate:.0%} of the time paying {a.odds:g} for 1"
    else:
        if ws is None:
            raise UsageError("give --win-rate and --odds, or a data file with --symbol")
        symbol, prices = prices_of(ws, a)
        if a.strategy:
            cls = single(strategy.get(ws, a.strategy))
            equity = engine.run(prices, instance(cls, parameters(cls, a.param)), **validate.costs(ws.config)).equity
            rets, what = equity.pct_change().dropna().to_numpy(), f"{cls.__name__} on {symbol}"
        else:
            rets, what = prices.close.pct_change().dropna().to_numpy(), f"{symbol}, bought and held"
        if not a.cap > 0:
            raise UsageError("--cap is the largest leverage considered: a positive number")
        try:
            full = sizing.kelly_fraction(rets, a.cap)
        except ValueError as e:
            raise UsageError(str(e)) from None
        grid = np.linspace(0, max(min(2 * full, a.cap), 0.5), 41)
        curve = sizing.growth_curve(rets, grid)
    half = full / 2
    out = {"subject": what, "kelly_fraction": full, "half_kelly": half, "growth_at_kelly": (sizing.growth(rets, full) if a.win_rate is None else float(np.sum(weights * np.log(1 + full * rets)))) if full else 0.0,
           "at_the_cap": a.win_rate is None and bool(full >= a.cap * (1 - 1e-6))}
    graphs = [charts.scatter("Long-run growth by fraction invested", "fraction of the account", "mean log growth per period",
                             {"Growth": list(zip(grid, curve))}, "The top of the curve is the Kelly fraction; past twice of it growth turns negative.")]
    text = (f"**Kelly criterion for {what}**: the fraction that maximises long-run growth is {full:.1%}" + (f" (half Kelly {half:.1%})" if full else "")
            + (f"\n\nThis is the cap (--cap {a.cap:g}), not an optimum: the returns have no loss large enough to stop the growth from rising with leverage."
               if out["at_the_cap"] else "")
            + ("\n\nThere is no positive edge here: the best fraction is zero." if not full else "")
            + "\n\nThis fraction assumes the future looks like the sample, which it does not: it is the most that is sensible, and half of it is common practice.")
    out["report"] = report.save(ws, "kelly", out, text, graphs) if ws else None
    return out, text, 0


def run_tree(a):
    if a.steps > 20_000:
        raise UsageError("at most 20000 steps")
    try:
        price, delta, gamma = trees.tree_price(a.spot, a.strike, a.days / 365, a.rate, a.vol, a.type, a.style == "american", a.steps)
    except ValueError as e:
        raise UsageError(str(e)) from None
    option_inputs(spot=a.spot, strike=a.strike, days=a.days, vol=a.vol, rate=a.rate)
    exact = float(options.bs_price(a.spot, a.strike, a.days / 365, a.rate, a.vol, a.type))
    european = trees.tree_price(a.spot, a.strike, a.days / 365, a.rate, a.vol, a.type, False, a.steps)[0] if a.style == "american" else price
    out = {"style": a.style, "type": a.type, "tree_price": price, "delta": delta, "gamma": gamma, "steps": a.steps, "black_scholes": exact,
           "european_tree_price": european, "early_exercise_premium": price - european if a.style == "american" else None}
    rows = [("Tree price", f"{price:.6g}"), ("Delta", f"{delta:.4f}"), ("Gamma", f"{gamma:.5f}"), ("Black-Scholes (European)", f"{exact:.6g}")]
    if a.style == "american":
        rows += [("European price on the same tree", f"{european:.6g}"), ("Early exercise premium (American minus European tree)", f"{price - european:+.6g}")]
    text = f"**{a.style.capitalize()} {a.type}**, {a.steps} steps\n\n" + report.table(["", "Value"], rows)
    return out, text, 0


def run_frontier(a, ws):
    if len(a.symbols) < 2:
        raise UsageError("a frontier needs at least two markets")
    closes = common_closes(ws, a, a.symbols)
    if len(closes) < 250:
        raise UsageError(f"only {len(closes)} common dates: 250 are needed")
    returns = closes.pct_change().dropna().to_numpy()
    periods = validate.periods_of(closes, ws.config)
    mu, cov = frontier.moments(returns, periods)
    long_only = not a.allow_short
    try:
        low = frontier.minimum_variance(cov, long_only)
        best = frontier.tangency(mu, cov, a.risk_free, long_only)
        curve = frontier.frontier(mu, cov, 25, long_only)
    except ValueError as e:
        raise UsageError(str(e)) from None
    def stats_of(w):
        return float(w @ mu), float(np.sqrt(w @ cov @ w))
    rows = [{"portfolio": n, "weights": dict(zip(a.symbols, map(float, w))), "return": stats_of(w)[0], "volatility": stats_of(w)[1],
             "sharpe": (stats_of(w)[0] - a.risk_free) / stats_of(w)[1]} for n, w in (("minimum variance", low), ("maximum Sharpe", best))]
    out = {"symbols": a.symbols, "long_only": long_only, "risk_free": a.risk_free, "periods_per_year": periods, "portfolios": rows,
           "assets": [{"symbol": s, "return": float(mu[i]), "volatility": float(np.sqrt(cov[i, i]))} for i, s in enumerate(a.symbols)],
           "frontier": [{"volatility": v, "return": r} for v, r, _ in curve]}
    graphs = [charts.scatter("Efficient frontier, in hindsight", "volatility per year", "return per year",
                             {"Frontier": [(v, r) for v, r, _ in curve], **{a.symbols[i]: [(out["assets"][i]["volatility"], out["assets"][i]["return"])] for i in range(len(a.symbols))},
                              **{r["portfolio"].capitalize(): [(r["volatility"], r["return"])] for r in rows}}, percent=False),
              charts.bars("Weights", a.symbols, {r["portfolio"].capitalize(): list(r["weights"].values()) for r in rows}, percent=True)]
    text = (f"**Efficient frontier of {', '.join(a.symbols)}**, {closes.index[0]:%Y-%m-%d} to {closes.index[-1]:%Y-%m-%d}, "
            f"{'long only' if long_only else 'shorts allowed'}\n\n"
            + report.table(["Portfolio", "Return per year", "Volatility", "Sharpe"] + a.symbols,
                           [(r["portfolio"], report.percent(r["return"]), f"{r['volatility']:.0%}", f"{r['sharpe']:.2f}", *(f"{w:.0%}" for w in r["weights"].values())) for r in rows])
            + (f"\n\nThe largest position is {max(abs(w) for r in rows for w in r['weights'].values()):.0%} of the account: shorts allowed make weights like these leveraged bets."
               if not long_only and max(abs(w) for r in rows for w in r['weights'].values()) > 2 else "")
            + "\n\nThese weights are the best ones **in hindsight**, on the same data that measured them: expected returns are estimated very badly, and the "
              "maximum Sharpe portfolio mostly bets on whichever asset did best. `portfolio` tests weights chosen from past data on the data after it.")
    out["report"] = report.save(ws, "frontier_" + "_".join(a.symbols)[:60], out, text, graphs)
    return out, text, 0


def run_kalman(a, ws):
    from backproof.quant import kalman as kal
    if not a.process >= 0 or a.window < 5:
        raise UsageError("--process is 0 or more and --window at least 5")
    both = common_closes(ws, a, [a.first, a.second])
    x, y = np.log(both[a.second].to_numpy()), np.log(both[a.first].to_numpy())
    try:
        states, errors = kal.hedge_ratio(y, x, a.process, intercept_process=None)
    except ValueError as e:
        raise UsageError(str(e)) from None
    index = both.index
    window = min(a.window, len(y) // 3)
    ols = pd.Series([np.polyfit(x[max(0, i - window):i], y[max(0, i - window):i], 1)[0] if i >= window else np.nan for i in range(len(y))], index=index)
    spread = pd.Series(errors, index=index)
    z = (spread / spread.rolling(window).std()).dropna()
    out = {"pair": [a.first, a.second], "process": a.process, "hedge_ratio_now": float(states[-1, 0]), "intercept_now": float(states[-1, 1]),
           "hedge_ratio_first": float(states[window, 0]), "forecast_error_std": float(np.std(errors[window:]))}
    graphs = [charts.line("Hedge ratio over time", {"Kalman filter": pd.Series(states[:, 0], index=index), f"Regression on {window} bars": ols.dropna()}),
              {**charts.line("Forecast error of the log price, in standard deviations", {"Error": z}), "levels": [{"value": v, "label": ""} for v in (-2, 0, 2)]}]
    text = (f"**Hedge ratio of log({a.first}) on log({a.second})**: {states[window, 0]:.3f} after {window} bars, {states[-1, 0]:.3f} now (intercept {states[-1, 1]:.3f})\n\n"
            "Each value uses only data up to its date. The Kalman filter lets the ratio move slowly (process noise "
            f"{a.process:g}); a larger value follows changes faster and is noisier. The error series is the signal a pairs strategy would trade.")
    out["report"] = report.save(ws, f"kalman_{a.first}_{a.second}", out, text, graphs)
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


def form_spec(a, ws):
    from backproof import forms
    out = forms.spec(ws, a.mode, a.strategy)
    return out, json.dumps(out, default=str, indent=1), 0


def _is_tty():
    try:
        return bool(sys.stdin.isatty())
    except (AttributeError, ValueError, OSError):  # no usable standard input (a test runner, a service)
        return False


def run_form(a, ws):
    """`backproof form MODE ...`: the command of MODE written from what is typed here, answers to questions, then the strategy and backproof.json."""
    import shlex
    from backproof import cli, forms
    rest = list(a.rest)
    flags = {w for w in rest if w in ("--print", "--all", "--no-ask")}
    rest = [w for w in rest if w not in flags]
    command = "backtest" if a.mode == "ai" else a.mode
    if a.mode == "ai" and "-s" not in rest and "--strategy" not in rest:
        rest = ["-s", "AdaptiveModel", *rest]
    tty = _is_tty()
    if "-s" not in rest and "--strategy" not in rest and not (tty and "--no-ask" not in flags):
        raise UsageError("name the strategy: backproof form " + a.mode + " -s NAME")
    extra = []
    if tty and "--no-ask" not in flags and ("--print" not in flags or "--all" in flags):
        try:
            extra = forms.ask(ws, a.mode, rest, every="--all" in flags)
        except (EOFError, OSError):
            raise UsageError("no terminal to answer the questions: give the options on the command line, or --no-ask") from None
    words = [*rest, *extra]
    line = shlex.join(["backproof", command, *words])
    if "--print" in flags:
        return {"command": line}, line, 0
    print(line, flush=True)
    code = cli.main([command, "--dir", str(ws.root), *words])
    return {"command": line, "exit": code}, "", code


FORMATS = ("csv", "json", "parquet", "feather")


def convert_data(a, ws):
    """Move candle files between csv and json / parquet / feather (the last two need `pip install pyarrow`). The engine reads csv: this is for exchange of files."""
    if a.format_from == a.format_to:
        raise UsageError("--format-from and --format-to are the same")
    done, skipped = [], []
    for path in sorted(ws.data.glob(f"*.{a.format_from}")):
        if path.stem.startswith("deribit_") or path.stem.endswith("_options") or (a.pairs and not any(re.fullmatch(p, path.stem) or p == path.stem for p in a.pairs)):
            continue
        target = path.with_suffix("." + a.format_to)
        if target.exists() and not a.overwrite:
            skipped.append(path.stem)
            continue
        try:
            if a.format_from == "csv":
                frame = pd.read_csv(path, parse_dates=["date"], index_col="date")
            elif a.format_from == "json":
                frame = pd.read_json(path, orient="records", convert_dates=["date"]).set_index("date")
            else:
                frame = (pd.read_parquet if a.format_from == "parquet" else pd.read_feather)(path)
                frame = frame.set_index("date") if "date" in frame.columns else frame
            frame = data.validate_prices(frame, path.name)[data.COLUMNS]
            if a.format_to == "csv":
                frame.to_csv(target, date_format="%Y-%m-%d %H:%M:%S" if (frame.index.normalize() != frame.index).any() else "%Y-%m-%d")
            elif a.format_to == "json":
                frame.reset_index().to_json(target, orient="records", date_format="iso", date_unit="s")
            else:
                (frame.reset_index().to_parquet if a.format_to == "parquet" else frame.reset_index().to_feather)(target)
        except ImportError:
            raise UsageError(f"{a.format_to if a.format_to in ('parquet', 'feather') else a.format_from} needs the pyarrow library: pip install pyarrow") from None
        done.append(path.stem)
        if a.erase:
            path.unlink()
    text = f"{len(done)} file(s) written as {a.format_to}" + (f", {len(skipped)} left as they were (already converted; --overwrite replaces them)" if skipped else "") + "."
    return {"converted": done, "skipped": skipped}, text, 0


def show_trades(a, ws):
    """The trades of the live bot (or of its test network), from its journal."""
    from backproof import live, tradelog
    path = ws.root / "live" / f"journal-{'live' if a.live else 'sandbox'}.jsonl"
    if not path.is_file():
        raise UsageError(f"no journal at {path}: the bot has not run in this mode here")
    closed, open_ = live.Book(live.Journal(path)).trades()
    return {"closed": closed, "open": open_}, tradelog.table(closed, open_), 0


def _directory(a):
    import os
    return Path(getattr(a, "dir", None) or os.environ.get("BACKPROOF_DIR") or ".").resolve()


def run_setup(a):
    """`backproof setup`: the first-run questions (settings, keys, data, a first strategy)."""
    from backproof import wizard
    if getattr(a, "json", False) or not _is_tty():
        raise UsageError("setup asks questions: run it in a terminal, without --json (or use the web page: `backproof web`, or `backproof new-config` with options)")
    root = _directory(a)
    if not (root / "backproof.json").is_file():
        create(root)

    def fetch(exchange, pairs, frame):
        from backproof.workspace import Workspace
        download.run(Workspace(root), exchange, pairs, [frame], first=(download.now() - pd.Timedelta(days=365)).floor("D"), last=None, say=print)
    try:
        done = wizard.setup(root, download=fetch)
    except EOFError:
        raise UsageError("the questions were interrupted (the input ended): nothing was written") from None
    except OSError:
        raise UsageError("no terminal to answer the questions: run `backproof setup` in a terminal window") from None
    text = "Done:\n" + "\n".join(f"- {d}" for d in done) + "\n\nNext: `backproof form backtest` (questions), `backproof web` (the page), `backproof list-strategies`."
    return {"done": done}, text, 0


def run_build_strategy(a):
    """`backproof build-strategy [NAME]`: a strategy without code, from questions or an example."""
    from backproof import wizard
    from backproof.workspace import Workspace
    if (getattr(a, "json", False) or not _is_tty()) and not a.preset:
        raise UsageError("build-strategy asks questions: run it in a terminal (not with --json), or pass --preset (" + ", ".join(rules.PRESETS) + ") and a name")
    root = _directory(a)
    Workspace(root)
    if a.preset and not a.name:
        raise UsageError("give a name for the strategy: build-strategy NAME --preset " + a.preset)
    if a.preset and a.preset not in rules.PRESETS:
        raise UsageError(f"unknown example {a.preset!r}: {', '.join(rules.PRESETS)}")
    if a.preset:
        path = rules.save(Workspace(root), {**rules.PRESETS[a.preset], "name": a.name}, overwrite=bool(a.force))
    else:
        try:
            path = wizard.build_strategy(root, a.name)
        except (EOFError, OSError):
            raise UsageError("no terminal to answer the questions: run it in a terminal window, or pass --preset") from None
    cls = rules.load_file(path)
    return {"file": str(path), "name": cls.__name__}, (f"Saved {path.name}: {rules.describe(cls.rules)}\n"
                                                                    f"Try it on the demo data (works offline): backproof backtest -s {cls.__name__}\n"
                                                                    f"With real prices (backproof download-data BTC/USDT first): backproof form backtest -s {cls.__name__} --pairs BTC/USDT"), 0


def _more_rows(m):
    pct = lambda v: "—" if v is None else f"{v:+.2%}"
    days = lambda v: "—" if v is None else f"{v:.1f} days"
    rows = []
    if "expectancy" in m:
        rows += [("Expectancy per trade", f"{m['expectancy']:+,.2f} ({pct(m['expectancy_ratio'])} of its stake)"), ("SQN", "—" if m["sqn"] is None else f"{m['sqn']:.2f}"),
                 ("Average win / loss", f"{pct(m['average_win'])} / {pct(m['average_loss'])}"), ("Most wins / losses in a row", f"{m['max_consecutive_wins']} / {m['max_consecutive_losses']}"),
                 ("Average time in a trade (won / lost)", f"{days((m['minutes_winners'] or 0) / 1440) if m['minutes_winners'] is not None else '—'} / {days((m['minutes_losers'] or 0) / 1440) if m['minutes_losers'] is not None else '—'}")]
        if m["short_trades"]:
            rows.append(("Long / short", f"{m['long_trades']} trades {m['long_profit']:+,.2f} / {m['short_trades']} trades {m['short_profit']:+,.2f}"))
    if "drawdown_from" in m:
        rows += [("Worst fall", f"from {m['drawdown_from'][:10]} to {m['drawdown_low'][:10]} ({days(m['drawdown_days'])})"), ("Longest time under water (from the last bar at a peak)", days(m["longest_under_water_days"]))]
    if "best_day" in m:
        rows.append(("Best / worst day", f"{pct(m['best_day'])} / {pct(m['worst_day'])}"))
    return rows


def list_reports(a, ws):
    """The reports in results/, newest first (the page shows the same list)."""
    rows = []
    for path in sorted(ws.results.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[: a.limit] if ws.results.is_dir() else []:
        rows.append({"name": path.stem, "when": pd.Timestamp(path.stat().st_mtime, unit="s").strftime("%Y-%m-%d %H:%M"), "has_data": path.with_suffix(".json").is_file()})
    return rows, report.table(["Report", "Written", "Data"], [(r["name"], r["when"], "yes" if r["has_data"] else "—") for r in rows]) if rows else "no report yet: run a backtest", 0


def show_report(a, ws):
    """Print a saved report again (Freqtrade's backtesting-show): the latest one without a name."""
    files = sorted(ws.results.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True) if ws.results.is_dir() else []
    path = next((p for p in files if p.stem == a.name), None) if a.name else (files[0] if files else None)
    if path is None:
        raise UsageError("no such report: `backproof list-reports`" if a.name else "no report yet")
    return {"name": path.stem, "file": str(path)}, path.read_text("utf-8"), 0


def run_recursive(a, ws):
    """Does the strategy answer the same whatever the amount of history it starts with? (Freqtrade's recursive-analysis.) Indicators that carry their past
    (EMA, RSI...) give slightly different values from a different start, and a strategy that sits on that can trade differently live than in a backtest."""
    cls = strategy.get(ws, a.strategy)
    params = parameters(cls, a.param)
    cls = hyperopt.with_exits(cls, {**strategy.stored_exits(ws, cls), **overrides(getattr(a, "set", None))})
    exchange, pairs, timeframe, frames, first, last, probe, rules = load_pairs(a, ws, cls, params)
    rows, worst = [], 0
    for pair, frame in frames.items():
        full = trades.decisions(trades._named(instance(cls, params), pair), frame)
        for cut in [c for c in (50, 150, 300, 600) if c < len(frame) // 2]:
            part = trades.decisions(trades._named(instance(cls, params), pair), frame.iloc[cut:])
            diff = part != full[cut:]
            differing = np.flatnonzero(diff)
            late = float(diff[len(diff) // 2:].mean())
            worst = max(worst, late)
            rows.append({"pair": pair, "history_cut": cut, "bars_differing": int(diff.sum()), "share_differing": float(diff.mean()), "share_differing_in_the_later_half": late,
                         "bars_until_same": int(differing[-1] + 1) if len(differing) else 0})
    stable = worst <= 0.001
    need = max((r["bars_until_same"] for r in rows), default=0)  # bars a run needs after its start before it agrees with the full run
    text = (f"**Recursive analysis of {cls.__name__}**, {', '.join(pairs)}, {timeframe} bars: the same strategy started later (the first N bars removed) is compared with the full run.\n\n"
            + report.table(["Pair", "First bars removed", "Bars that differ", "Share", "In the later half", "Same from bar"],
                           [(r["pair"], r["history_cut"], r["bars_differing"], f"{r['share_differing']:.2%}", f"{r['share_differing_in_the_later_half']:.2%}", r["bars_until_same"]) for r in rows])
            + ("\n\n**Stable**: the decisions do not depend on how much history was loaded." if stable else
               f"\n\n**Recursive**: the decisions still differ in the later half of the data. A run needs about {need} bars after its start before it agrees with the full one: set `startup_candle_count` to at least that, "
               "and do not trust the first bars of a run."))
    return {"stable": stable, "rows": rows, "warm_up_bars": need}, text, 0 if stable else 1


def run_doctor(a):
    """`backproof doctor`: what is installed, what is set, what is missing, with the fix next to each problem."""
    import importlib.metadata as md
    import os
    from backproof import __version__, env
    from backproof.workspace import Workspace
    rows = []

    def add(name, status, note):
        rows.append({"check": name, "status": status, "note": note})
    add("backproof", "ok", __version__)
    add("python", "ok" if sys.version_info >= (3, 10) else "fail", ".".join(map(str, sys.version_info[:3])))
    for lib, why in (("numpy", ""), ("pandas", ""), ("scipy", ""), ("matplotlib", "")):
        try:
            add(lib, "ok", md.version(lib))
        except md.PackageNotFoundError:
            add(lib, "fail", "missing: pip install backproof")
    for lib, why in OPTIONAL_LIBRARIES:
        try:
            add(lib, "ok", md.version(lib))
        except md.PackageNotFoundError:
            add(lib, "optional", f"not installed ({why})")
    root = _directory(a)
    if not (root / "backproof.json").is_file():
        add("directory", "fail", f"no backproof.json in {root}: run `backproof init` here, or pass --dir")
        return _doctor_out(rows)
    try:
        ws = Workspace(root)
    except UsageError as e:
        add("backproof.json", "fail", str(e))
        return _doctor_out(rows)
    add("backproof.json", "ok", f"{ws.config['exchange']['name']}, {ws.config['timeframe']} bars, {len(ws.config['exchange']['pair_whitelist'])} pair(s) in the whitelist")
    found, errors = strategy.load_all(ws)
    add("strategies", "ok" if not errors else "warn", f"{len(found)} loaded" + ("" if not errors else "; did not load: " + ", ".join(f"{f} ({why[:60]})" for f, why in errors.items())))
    files = data.listing(ws)
    add("candle files", "ok" if files else "warn", f"{len(files)} file(s)" if files else "none: `backproof download-data` (or the Start page)")
    stems = {d["symbol"] for d in files}
    missing = [p for p in ws.config["exchange"]["pair_whitelist"] if "/" in p and not any(c in p for c in ".*[]()+?|\\")
               and ids.stem(ws.config["exchange"]["name"], p, ws.config["timeframe"]) not in stems]
    if ws.config["exchange"]["pair_whitelist"]:
        add("candles for your pairs", "ok" if not missing else "warn", "all there" if not missing else f"missing {ws.config['timeframe']} candles for {', '.join(missing)}: `backproof download-data`")
    envfile = root / ".env"
    if envfile.is_file():
        loose = os.name == "posix" and envfile.stat().st_mode & 0o077
        add(".env", "warn" if loose else "ok", "other users can read it: chmod 600 .env" if loose else "readable by you only")
    have = [k for k, v in env.which_are_set(root).items() if v]
    add("keys", "ok", ("set: " + ", ".join(have)) if have else "none set (only needed to trade; `backproof setup`)")
    try:
        (ws.results).mkdir(exist_ok=True)
        probe = ws.results / ".write-test"
        probe.write_text("x")
        probe.unlink()
        add("results folder", "ok", "writable")
    except OSError as e:
        add("results folder", "fail", str(e))
    stop = root / "STOP"
    if stop.exists():
        add("STOP file", "warn", "present: a live bot sends no order until you delete it")
    return _doctor_out(rows)


def _doctor_out(rows):
    mark = {"ok": "ok", "optional": "-", "warn": "WARN", "fail": "FAIL"}
    bad = [r for r in rows if r["status"] == "fail"]
    return {"checks": rows, "problems": len(bad)}, report.table(["Check", "Status", "Note"], [(r["check"], mark[r["status"]], r["note"]) for r in rows]), 1 if bad else 0


def run_signal_test(a, ws):
    """Do the entry signals carry information? Looks only at the signals, not at the trades: the average return in the `horizon` bars after each entry, minus the average of all bars
    (so a rising market does not count), and how often random bars would do as well (a permutation test). It works on the decisions of the strategy: no stops, fees or slots."""
    cls = strategy.get(ws, a.strategy)
    params = parameters(cls, a.param)
    if not a.pairs and not ws.config["exchange"]["pair_whitelist"] and not cls.multi:  # nothing named: the one market of the settings, as every other command does
        symbol, prices = prices_of(ws, a)
        pairs, frames, timeframe = [symbol], {symbol: prices}, ws.config["timeframe"]
    else:
        exchange, pairs, timeframe, frames, first, last, probe, rules_ = load_pairs(a, ws, cls, params)
    horizon = a.horizon
    rng = np.random.default_rng(ws.config["seed"])
    rows, entry_returns, all_returns = [], [], []
    for pair, frame in frames.items():
        wanted = trades.decisions(trades._named(instance(cls, params), pair), frame)
        close = frame["close"].to_numpy()
        forward = np.full(len(close), np.nan)
        forward[: len(close) - horizon - 1] = close[horizon + 1:] / close[1: len(close) - horizon] - 1  # bought at the next open (the close of the bar after is the proxy), held `horizon` bars
        side = np.sign(wanted)
        enters = np.flatnonzero((side != 0) & (np.r_[0.0, side[:-1]] != side))
        got = forward[enters] * side[enters]
        got = got[np.isfinite(got)]
        valid = forward[np.isfinite(forward)]
        if len(got):
            entry_returns.append(got)
        all_returns.append(valid)
        rows.append({"pair": pair, "signals": int(len(got)), "mean_after_signal": float(got.mean()) if len(got) else None, "mean_of_all_bars": float(valid.mean()) if len(valid) else None})
    got, pool = (np.concatenate(entry_returns) if entry_returns else np.array([])), np.concatenate(all_returns)
    if len(got) < 5:
        raise UsageError(f"only {len(got)} entry signals: too few to test (use more pairs or a longer period)")
    excess = float(got.mean() - pool.mean())
    draws = rng.choice(pool, size=(a.runs, len(got)), replace=True).mean(axis=1) - pool.mean()
    p_value = float((np.sum(draws >= excess) + 1) / (a.runs + 1))
    verdict = "the signals show some information" if p_value < 0.05 and excess > 0 else "no information shown: random bars do as well"
    text = (report.demo_banner(pairs) + f"**Signal test of {cls.__name__}**, {', '.join(pairs)}, {timeframe} bars, horizon {horizon} bars\n\n"
            + report.table(["Pair", "Signals", f"Mean over {horizon} bars after a signal", "Mean of all bars"],
                           [(r["pair"], r["signals"], "—" if r["mean_after_signal"] is None else f"{r['mean_after_signal']:+.3%}", "—" if r["mean_of_all_bars"] is None else f"{r['mean_of_all_bars']:+.3%}") for r in rows])
            + f"\n\n{len(got)} signals; their average is {excess:+.3%} above the average bar; random bars do that well in {p_value:.1%} of {a.runs} draws. **{verdict.capitalize()}.**"
            + "\n\nThis looks at the signals only: it says nothing about costs, stops or how many trades fit. Entries of different pairs can be close in time, which makes the p-value a little optimistic.")
    return {"signals": int(len(got)), "excess_return": excess, "p_value": p_value, "horizon": horizon, "verdict": verdict, "rows": rows,
            "demo_data": bool(report.demo_names(pairs))}, text, 0
