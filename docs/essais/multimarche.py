"""The same trials on several markets, and the control with no edge on each. Usage: python multimarche.py WORKSPACE_DIR (see multimarche.sh).

Nothing is chosen here that was not chosen in analyse.py: the same rule, the same overlay, the same filter and grid, the same costs and the same
70/30 split of each market's own bars. Markets: BTC, ETH, and SOL, BNB, XRP, ADA, LINK (liquid Binance spot pairs, daily candles)."""
import json
import sys
from pathlib import Path

import numpy as np

from backproof import data, engine, ml, optimize, strategy, validate
from backproof.quant import stats
from backproof.workspace import Workspace

ws = Workspace(sys.argv[1])
config, costs = ws.config, validate.costs(ws.config)
found, _ = strategy.load_all(ws)
MARKETS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT", "LINKUSDT"]
RUNS = 20
OUT = {}


def sharpe(prices, name, periods, **window):
    params = window.pop("params", {})
    run = engine.run(prices if "until" not in window else prices.loc[prices.index < window.pop("until")], found[name](**params), trade_from=window.get("trade_from"), **costs)
    m = engine.metrics(run.equity, periods)
    return m, run


def fixed_size(prices, periods):
    probe = engine.run(prices, found["VolTargetDonchian"](), **costs).targets
    return float(probe[probe > 0].mean()) if (probe > 0).any() else 0.0


def one(symbol, prices):
    cut, periods = validate.split_point(prices, config), validate.periods_of(prices, config)
    size = fixed_size(prices, periods)
    row = {"bars": len(prices), "from": str(prices.index[0].date()), "cut": str(cut.date()), "size": size}
    for label, window in (("in", {"until": cut}), ("out", {"trade_from": cut})):
        for key, name, params in (("hold", "BuyAndHold", {}), ("rule", "Donchian", {}), ("overlay", "VolTargetDonchian", {}), ("control", "ConstantDonchian", {"exposure": size})):
            m, run = sharpe(prices, name, periods, params=params, **window)
            row[f"{label}_{key}"] = {"sharpe": m["sharpe"], "return": m["return"], "drawdown": m["max_drawdown"], "trades": len(run.rounds)}
    _, first, _ = ml.walk_forward(prices, "logistic", 5, 730, 90, 0)
    top = optimize.optimize(found["MLFilteredDonchian"], prices, config, "sharpe", 10)["top"]
    chosen = top[0]["params"]["threshold"]
    forced = max((r for r in top if r["params"]["threshold"] > 0), key=lambda r: r["sharpe"])["params"]["threshold"]
    row.update(first_probability=str(first.date()), chosen=chosen, forced=forced)
    for key, threshold in (("every", 0.0), ("chosen", chosen), ("forced", forced)):
        for label, window in (("in", {"trade_from": first, "until": cut}), ("out", {"trade_from": cut})):
            m, run = sharpe(prices, "MLFilteredDonchian", periods, params={"threshold": threshold}, **window)
            row[f"ml_{label}_{key}"] = {"sharpe": m["sharpe"], "return": m["return"], "trades": len(run.rounds)}
    return row


def no_edge(symbol, prices):
    """Out-of-sample Sharpe differences on bars drawn again one by one (no trend, no memory)."""
    cut, periods = validate.split_point(prices, config), validate.periods_of(prices, config)
    gap = {"rule_vs_hold": [], "overlay_vs_rule": [], "overlay_vs_control": [], "filter_chosen_vs_every": [], "filter_forced_vs_every": [], "rule_sharpe": []}
    for seed in range(RUNS):
        shuffled = stats.block_resample(prices, np.random.default_rng(1000 + seed), block=1)

        def unseen(name, **params):
            return engine.metrics(engine.run(shuffled, found[name](**params), trade_from=cut, **costs).equity, periods)["sharpe"]
        size = fixed_size(shuffled, periods)
        rule = unseen("Donchian")
        gap["rule_sharpe"].append(rule)
        gap["rule_vs_hold"].append(rule - unseen("BuyAndHold"))
        gap["overlay_vs_rule"].append(unseen("VolTargetDonchian") - rule)
        gap["overlay_vs_control"].append(unseen("VolTargetDonchian") - unseen("ConstantDonchian", exposure=size))
        top = optimize.optimize(found["MLFilteredDonchian"], shuffled, config, "sharpe", 10)["top"]
        chosen = top[0]["params"]["threshold"]
        forced = max((r for r in top if r["params"]["threshold"] > 0), key=lambda r: r["sharpe"])["params"]["threshold"]
        every = unseen("MLFilteredDonchian", threshold=0.0)
        gap["filter_chosen_vs_every"].append(unseen("MLFilteredDonchian", threshold=chosen) - every)
        gap["filter_forced_vs_every"].append(unseen("MLFilteredDonchian", threshold=forced) - every)
    return {k: list(map(float, v)) for k, v in gap.items()}


def pct(x):
    return f"{x:+.0%}"


def summary(out):
    """Markdown tables from the numbers of a run."""
    lines = []
    ok = lambda x: "yes" if x else "no"  # noqa: E731
    lines += ["## The base rule, out of sample (Sharpe ratio after each market's own split)", "",
              "| Market | Bars | Out of sample from | Buy and hold | Rule | Closed trades | Max drawdown | Rule above hold | Rule positive |", "|---|---|---|---|---|---|---|---|---|"]
    for m, v in out.items():
        r = v["real"]
        lines.append(f"| {m} | {r['bars']} | {r['cut']} | {r['out_hold']['sharpe']:+.2f} | {r['out_rule']['sharpe']:+.2f} | {r['out_rule']['trades']} | {pct(r['out_rule']['drawdown'])} | "
                     f"{ok(r['out_rule']['sharpe'] > r['out_hold']['sharpe'])} | {ok(r['out_rule']['sharpe'] > 0)} |")
    lines += ["", "## Volatility targeting against its fixed-size control (Sharpe ratio)", "",
              "| Market | Average size while in a position | Before: rule | Before: overlay | Before: control | After: rule | After: overlay | After: control | Drawdown after: rule | Drawdown after: overlay | Overlay above control, after |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for m, v in out.items():
        r = v["real"]
        lines.append(f"| {m} | {r['size']:.0%} | {r['in_rule']['sharpe']:+.2f} | {r['in_overlay']['sharpe']:+.2f} | {r['in_control']['sharpe']:+.2f} | {r['out_rule']['sharpe']:+.2f} | "
                     f"{r['out_overlay']['sharpe']:+.2f} | {r['out_control']['sharpe']:+.2f} | {pct(r['out_rule']['drawdown'])} | {pct(r['out_overlay']['drawdown'])} | "
                     f"{ok(r['out_overlay']['sharpe'] > r['out_control']['sharpe'])} |")
    lines += ["", "## The ML filter (Sharpe ratio; closed trades after the split in brackets)", "",
              "| Market | Threshold chosen on the past (0 = none) | Best above 0 | Before: every signal | Before: filter forced | After: every signal | After: filter chosen | After: filter forced |", "|---|---|---|---|---|---|---|---|"]
    for m, v in out.items():
        r = v["real"]
        lines.append(f"| {m} | {r['chosen']} | {r['forced']} | {r['ml_in_every']['sharpe']:+.2f} | {r['ml_in_forced']['sharpe']:+.2f} | {r['ml_out_every']['sharpe']:+.2f} ({r['ml_out_every']['trades']}) | "
                     f"{r['ml_out_chosen']['sharpe']:+.2f} ({r['ml_out_chosen']['trades']}) | {r['ml_out_forced']['sharpe']:+.2f} ({r['ml_out_forced']['trades']}) |")
    lines += ["", f"## Control with no timing information: {RUNS} histories per market, bars drawn again one by one (so {RUNS * len(out)} in all)", "",
              "| Out-of-sample Sharpe ratio | Median, all | Above 0 in | Median, per market (" + ", ".join(out) + ") |", "|---|---|---|---|"]
    names = {"rule_sharpe": "Rule alone", "rule_vs_hold": "Rule minus buy and hold", "overlay_vs_rule": "Overlay minus rule", "overlay_vs_control": "Overlay minus fixed-size control",
             "filter_chosen_vs_every": "Filter chosen on the past minus every signal", "filter_forced_vs_every": "Filter forced on minus every signal"}
    for key, name in names.items():
        pooled = np.concatenate([v["no_edge"][key] for v in out.values()])
        lines.append(f"| {name} | {np.median(pooled):+.2f} | {(pooled > 0).sum()} of {len(pooled)} | " + ", ".join(f"{np.median(v['no_edge'][key]):+.2f}" for v in out.values()) + " |")
    return "\n".join(lines) + "\n"


if len(sys.argv) > 2 and sys.argv[2] == "--summary":  # only the tables, from a finished run
    print(summary(json.load(open(ws.results / "multimarche.json"))))
    sys.exit(0)
for symbol in MARKETS:
    prices = data.load(ws, symbol)
    OUT[symbol] = {"real": one(symbol, prices), "no_edge": no_edge(symbol, prices)}
    print(f"{symbol} done", file=sys.stderr, flush=True)
Path(ws.results / "multimarche.json").write_text(json.dumps(OUT, indent=1), "utf-8")
print(summary(OUT))
