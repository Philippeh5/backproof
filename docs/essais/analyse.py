"""The comparison tables of docs/essais-notes-trading.md, printed as Markdown. Usage: python analyse.py WORKSPACE_DIR (see run.sh)."""
import json
import sys
from pathlib import Path

import numpy as np

from backproof import data, engine, ml, optimize, strategy, trials, validate
from backproof.quant import stats
from backproof.workspace import Workspace

ws = Workspace(sys.argv[1])
config = ws.config
found, _ = strategy.load_all(ws)
MARKETS = ["BTCUSDT", "ETHUSDT", "DEMO_A", "DEMO_B"]
OUT = {}


def pct(x):
    return "—" if x is None else f"{x:+.1%}"


def row(name, prices, cls, params, periods, trade_from=None, until=None):
    table = prices if until is None else prices.loc[prices.index < until]
    run = engine.run(table, cls(**params), trade_from=trade_from, **validate.costs(config))
    m = engine.metrics(run.equity, periods)
    held = run.targets.abs()
    return {"name": name, **m, "trades": len(run.rounds), "exposure": float(held.mean()), "fees": run.fees}, run


def show(rows):
    head = "| Strategy | Return | Per year | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Closed trades | Average exposure |\n|---|---|---|---|---|---|---|---|---|---|\n"
    return head + "\n".join(
        f"| {r['name']} | {pct(r['return'])} | {pct(r['cagr'])} | {r['volatility']:.0%} | {r['sharpe']:.2f} | {r['sortino']:.2f} | {r['max_drawdown']:.0%} | "
        f"{'—' if r['calmar'] is None else format(r['calmar'], '.2f')} | {r['trades']} | {r['exposure']:.0%} |" for r in rows)


def part_a(symbol, prices, cut, periods):
    base, overlay, hold, constant = found["Donchian"], found["VolTargetDonchian"], found["BuyAndHold"], found["ConstantDonchian"]
    _, probe = row("probe", prices, overlay, {}, periods)
    in_position = probe.targets[probe.targets > 0]
    size = float(in_position.mean()) if len(in_position) else 0.0
    out = {}
    print(f"\n### {symbol}: volatility targeting (target 10% a year, 20-bar volatility; average size while in a position {size:.0%})\n")
    for label, kwargs in (("Whole period", {}), (f"Before {cut:%Y-%m-%d} (the data the rule was looked at on)", {"until": cut}), (f"From {cut:%Y-%m-%d} (out of sample)", {"trade_from": cut})):
        rows = [row("Buy and hold", prices, hold, {}, periods, **kwargs)[0], row("Donchian 20/10, size 1", prices, base, {}, periods, **kwargs)[0],
                row("Donchian + volatility target", prices, overlay, {}, periods, **kwargs)[0],
                row(f"Donchian at a fixed size of {size:.0%} (control)", prices, constant, {"exposure": size}, periods, **kwargs)[0]]
        print(f"**{label}**\n\n{show(rows)}\n")
        out[label] = rows
    OUT[f"{symbol}_vol_target"] = {"size": size, "tables": out}
    counted(symbol, prices, cut, periods, size)


def counted(symbol, prices, cut, periods, size):
    """The deflated Sharpe ratio when the three variants looked at here (rule alone, with the overlay, at a fixed size) are counted as three trials."""
    train = prices.loc[prices.index < cut]
    costs = validate.costs(config)
    variants = [("Donchian, size 1", found["Donchian"], {}), ("Donchian + volatility target", found["VolTargetDonchian"], {}),
                ("Donchian at a fixed size", found["ConstantDonchian"], {"exposure": size})]
    runs = [engine.run(train, cls(**params), **costs).equity for _, cls, params in variants]
    sharpes = [engine.metrics(e, periods)["sharpe"] / np.sqrt(periods) for e in runs]
    print(f"Deflated Sharpe ratio on the data before {cut:%Y-%m-%d}, counting these 3 variants as trials (spread of their Sharpe ratios):\n")
    print("| Variant | Probability of beating luck over 3 trials |\n|---|---|")
    out = {}
    for (name, _, _), e in zip(variants, runs):
        probability, bar = stats.deflated_sharpe(engine.returns(e), sharpes, 3)
        print(f"| {name} | {probability:.1%} |")
        out[name] = probability
    print()
    OUT[f"{symbol}_deflated_3_variants"] = out


def deflated_ml(symbol, prices, config_):
    cls = found["MLFilteredDonchian"]
    recorded = trials.recorded(ws, "MLFilteredDonchian")
    best = optimize.optimize(cls, prices, config_, "sharpe", 10)["top"][0]["params"]
    alone = validate.deflated(cls, best, prices, config_)
    total = validate.deflated(cls, best, prices, config_, recorded)
    print(f"Deflated Sharpe ratio of the chosen filter ({best['threshold']}): {alone['probability']:.1%} counting the {alone['trials']} thresholds of this market only, "
          f"{total['probability']:.1%} counting all {total['trials']} combinations tried on the markets of this study.\n")
    OUT[f"{symbol}_deflated_ml"] = {"grid_only": alone["probability"], "trials_grid": alone["trials"], "all_markets": total["probability"], "trials_all": total["trials"]}


def part_b(symbol, prices, cut, periods):
    cls = found["MLFilteredDonchian"]
    probability, first, _ = ml.walk_forward(prices, "logistic", 5, 730, 90, 0)
    print(f"\n### {symbol}: machine-learning filter (logistic regression, 5-bar horizon, refitted every 90 bars on the last 730; first probability {first:%Y-%m-%d})\n")
    ranking = optimize.optimize(cls, prices, config, "sharpe", 10)
    chosen = ranking["top"][0]["params"]["threshold"]
    print(f"Threshold chosen on the data before {ranking['split']} only (best Sharpe among {ranking['combinations']} values, 0 = no filter):\n")
    print("| Threshold | Sharpe (chosen on) | Sharpe (unseen) | Return per year (unseen) |\n|---|---|---|---|")
    for r in sorted(ranking["top"], key=lambda r: r["params"]["threshold"]):
        print(f"| {r['params']['threshold']:.2f} | {r['sharpe']:.2f} | {r['out_of_sample']['sharpe']:.2f} | {pct(r['out_of_sample']['cagr'])} |")
    print(f"\nChosen: **{chosen}**.\n")
    hold = found["BuyAndHold"]
    forced = max((r for r in ranking["top"] if r["params"]["threshold"] > 0), key=lambda r: r["sharpe"])["params"]["threshold"]
    print(f"Best threshold **above 0** on the same data: **{forced}** (a second reading, added after seeing that the first one keeps every signal on the real markets).\n")
    out = {"chosen": chosen, "forced": forced, "first_probability": str(first.date()), "ranking": ranking["top"], "tables": {}}
    for label, kwargs in ((f"From the first probability to {cut:%Y-%m-%d} (chosen on)", {"trade_from": first, "until": cut}), (f"From {cut:%Y-%m-%d} (out of sample)", {"trade_from": cut})):
        after = {k: v for k, v in kwargs.items()}
        rows = [row("Buy and hold", prices, hold, {}, periods, **after)[0], row("Donchian, every signal (baseline)", prices, cls, {"threshold": 0.0}, periods, **after)[0],
                row(f"Donchian filtered at {chosen}", prices, cls, {"threshold": chosen}, periods, **after)[0]]
        if forced != chosen:
            rows.append(row(f"Donchian filtered at {forced} (filter forced on)", prices, cls, {"threshold": forced}, periods, **after)[0])
        print(f"**{label}**\n\n{show(rows)}\n")
        out["tables"][label] = rows
    OUT[f"{symbol}_ml_filter"] = out
    deflated_ml(symbol, prices, config)


for symbol in MARKETS:
    prices = data.load(ws, symbol)
    cut, periods = validate.split_point(prices, config), validate.periods_of(prices, config)
    print(f"\n## {symbol}: {len(prices)} daily bars, {prices.index[0]:%Y-%m-%d} to {prices.index[-1]:%Y-%m-%d}; fee {config['fee']:.2%} and slippage {config['slippage']:.2%} per fill; out of sample from {cut:%Y-%m-%d}")
    part_a(symbol, prices, cut, periods)
    part_b(symbol, prices, cut, periods)

# a real negative control: the daily bars of BTCUSDT drawn again independently (block of 1 bar): the same gaps, ranges and volume, but no trend and no memory at all
RUNS = 20
print(f"\n## Control with no edge at all: {RUNS} histories made of the bars of BTCUSDT drawn again one by one (no trend, no memory), same rules, same split\n")
btc = data.load(ws, "BTCUSDT")
cut, periods = validate.split_point(btc, config), validate.periods_of(btc, config)
costs = validate.costs(config)
gap = {"overlay minus rule alone": [], "overlay minus fixed size": [], "filter chosen on the past minus every signal": [], "filter forced on minus every signal": []}
kept_all = 0
for seed in range(RUNS):
    shuffled = stats.block_resample(btc, np.random.default_rng(1000 + seed), block=1)

    def unseen(cls, **params):
        return engine.metrics(engine.run(shuffled, found[cls](**params), trade_from=cut, **costs).equity, periods)["sharpe"]
    probe = engine.run(shuffled, found["VolTargetDonchian"](), **costs).targets
    size = float(probe[probe > 0].mean()) if (probe > 0).any() else 0.0
    base = unseen("Donchian")
    gap["overlay minus rule alone"].append(unseen("VolTargetDonchian") - base)
    gap["overlay minus fixed size"].append(unseen("VolTargetDonchian") - unseen("ConstantDonchian", exposure=size))
    top = optimize.optimize(found["MLFilteredDonchian"], shuffled, config, "sharpe", 10)["top"]
    chosen = top[0]["params"]["threshold"]
    forced = max((r for r in top if r["params"]["threshold"] > 0), key=lambda r: r["sharpe"])["params"]["threshold"]
    every = unseen("MLFilteredDonchian", threshold=0.0)
    kept_all += chosen == 0.0
    gap["filter chosen on the past minus every signal"].append(unseen("MLFilteredDonchian", threshold=chosen) - every)
    gap["filter forced on minus every signal"].append(unseen("MLFilteredDonchian", threshold=forced) - every)
print("Difference in out-of-sample Sharpe ratio (positive = the addition helped):\n")
print("| Comparison | Median | Better in | Worst | Best |\n|---|---|---|---|---|")
for name, values in gap.items():
    values = np.array(values)
    print(f"| {name} | {np.median(values):+.2f} | {(values > 0).sum()} of {RUNS} | {values.min():+.2f} | {values.max():+.2f} |")
print(f"\nOn the past, the search kept every signal (no filter) in {kept_all} of {RUNS} histories.\n")
OUT["no_edge_control"] = {k: list(map(float, v)) for k, v in gap.items()}

# the optional slippage model on an account large enough to matter, on the real market that has volume
prices = data.load(ws, "BTCUSDT")
cut, periods = validate.split_point(prices, config), validate.periods_of(prices, config)
print("\n## Sensitivity: BTCUSDT with the slippage model (impact 1) on a 50 million account, from " + f"{cut:%Y-%m-%d}\n")
rows = []
for cash in (10_000.0, 50_000_000.0):
    for modelled in (False, True):
        costs = validate.costs({**config, "cash": cash, "slippage_model": modelled})
        for name, cls, params in (("Donchian, size 1", found["Donchian"], {}), ("Donchian + volatility target", found["VolTargetDonchian"], {})):
            run = engine.run(prices, cls(**params), trade_from=cut, **costs)
            m = engine.metrics(run.equity, periods)
            rows.append({"name": f"{name}, {cash:,.0f} USD, {'with' if modelled else 'without'} the model", **m, "trades": len(run.rounds), "exposure": float(run.targets.abs().mean())})
print(show(rows) + "\n")
OUT["btc_slippage_model"] = rows
Path(ws.results / "analyse.json").write_text(json.dumps(OUT, indent=1, default=lambda v: v.item() if hasattr(v, "item") else str(v)), "utf-8")
