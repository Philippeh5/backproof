"""Stress report: what happens to a result when its settings, the order of its trades or the market's mood change.

These figures describe fragility. They are not part of the verdict of `validate`, and none of them was calibrated as a test.
"""
import numpy as np
import pandas as pd

from backproof import charts, engine
from backproof.quant import regimes
from backproof.strategy import Strategy
from backproof.validate import build, costs, gate_beats_hold, gate_return_drawdown, gate_trades, periods_of, split_point
from backproof.workspace import UsageError

STEPS = (0.8, 0.9, 1.1, 1.2)
SHUFFLES = 2000
MIN_TRADES = 20
MIN_BARS = 30
MIN_TRADES_RULE = 50
MAP_CELLS = 400


def neighbours(value):
    """Values close to a numeric setting: 10% and 20% either side; for small whole numbers, one step either side."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not value:
        return []
    if isinstance(value, int):
        near = sorted({int(round(value * s)) for s in STEPS} - {value})
        return near or [value - 1, value + 1]
    return [float(f"{value * s:.10g}") for s in STEPS]


def _sharpe(prices, strategy, config, detail, periods):
    result = engine.run(prices, strategy, detail=detail, **costs(config))
    return engine.metrics(result.equity, periods)


def settings(cls, params, prices, config, detail, base, periods):
    """Change one setting at a time."""
    rows = []
    for name, value in params.items():
        for near in neighbours(value):
            strategy = build(cls, {**params, name: near})
            if strategy is not None:
                m = _sharpe(prices, strategy, config, detail, periods)
                rows.append({"setting": name, "value": near, "sharpe": m["sharpe"], "return": m["return"]})
    if not rows:
        return {"status": "n/a", "summary": "no numeric setting to move", "variants": rows}
    values = np.array([r["sharpe"] for r in rows])
    share, middle = float((values > 0).mean()), float(np.median(values))
    out = {"share_positive": share, "median_sharpe": middle, "worst_sharpe": float(values.min()), "variants": rows}
    if base <= 0:
        return {"status": "n/a", "summary": f"the result is not positive to begin with (Sharpe {base:.2f})", **out}
    fragile = share < 0.8 or middle < base / 2
    text = f"{share:.0%} of {len(rows)} nearby settings keep a positive Sharpe ratio; the median is {middle:.2f} against {base:.2f}"
    if not fragile:  # not praise: most results without any skill look like this too
        text += ". That is not evidence of skill: results obtained by luck usually look stable as well"
    return {"status": "fragile" if fragile else "info", "summary": text, **out}


def parameter_map(cls, params, prices, config, detail, periods):
    """Sharpe ratio over the two first settings of the grid, the others as chosen."""
    names = [n for n, v in cls.grid.items() if len(v) > 1][:2]
    if len(names) < 2 or len(cls.grid[names[0]]) * len(cls.grid[names[1]]) > MAP_CELLS:
        return None
    across, down = names
    table = []
    for y in cls.grid[down]:
        row = []
        for x in cls.grid[across]:
            strategy = build(cls, {**params, across: x, down: y})
            row.append(None if strategy is None else _sharpe(prices, strategy, config, detail, periods)["sharpe"])
        table.append(row)
    return charts.heatmap("Sharpe ratio across the grid", across, cls.grid[across], down, cls.grid[down], table,
                          "Whole period. A single bright cell surrounded by red ones is a warning.")


def trade_order(rounds, seed):
    """The same closed trades in other orders: the end result is identical, the road to it is not."""
    results = np.array([r.result for r in rounds], dtype=float)
    if len(results) < MIN_TRADES:
        return {"status": "n/a", "summary": f"{len(results)} closed trades: at least {MIN_TRADES} are needed"}, None
    rng = np.random.default_rng(seed)

    def deepest(table):
        equity = np.cumprod(1 + table, axis=1)
        peaks = np.maximum(np.maximum.accumulate(equity, axis=1), 1.0)
        return (equity / peaks - 1).min(axis=1)

    tables = [np.stack([rng.permutation(results) for _ in range(500)]) for _ in range(SHUFFLES // 500)]
    others = np.concatenate([deepest(t) for t in tables])
    start = np.ones((SHUFFLES, 1))
    paths = np.hstack([start, np.cumprod(1 + np.vstack(tables), axis=1)])
    seen = float(deepest(results[None, :])[0])
    middle, bad = float(np.median(others)), float(np.quantile(others, 0.05))
    out = {"trades": len(results), "seen": seen, "median": middle, "bad_case": bad, "share_deeper": float((others < seen).mean())}
    summary = (f"measured between closed trades, the drawdown was {seen:.0%}; over {SHUFFLES} other orders the median is {middle:.0%} "
               f"and 1 order in 20 goes beyond {bad:.0%}")
    graph = charts.distribution("Drawdown if the trades had come in another order", charts.histogram(others), seen, "order that happened",
                                "Drawdown between closed trades; the daily one is deeper.", percent=True)
    road = charts.fan("The same trades in other orders", list(range(len(results) + 1)), paths,
                      np.concatenate([[1.0], np.cumprod(1 + results)]), "order that happened",
                      "Account value (start = 1) after each closed trade. Every order ends at the same place; the way there differs.")
    return {"status": "info", "summary": summary, **out}, [road, graph]


def by_regime(prices, equity, config, periods):
    """The result split by calm and turbulent bars. A bar takes the regime known at the close before it."""
    logs = np.log(prices.close).diff().dropna()
    cut = split_point(prices, config)
    train = logs.loc[logs.index < cut].to_numpy()
    fitted = regimes.fit_hmm(train)
    if regimes.collapsed(train, *fitted):
        return {"status": "n/a", "summary": "the two-state model collapsed on this data: no regimes to separate"}, None
    probability = pd.Series(regimes.forward(logs.to_numpy(), *fitted)[0][:, 1], index=logs.index)
    known = probability.shift(1).dropna()
    mine = equity.pct_change().reindex(known.index).fillna(0.0)
    market = prices.close.pct_change().reindex(known.index)
    rows = []
    for name, mask in (("calm", known <= 0.5), ("turbulent", known > 0.5)):
        r, m = mine[mask], market[mask]
        enough = len(r) >= MIN_BARS

        def ratio(x):
            return float(x.mean() / x.std() * np.sqrt(periods)) if enough and x.std() > 1e-12 else None

        rows.append({"regime": name, "bars": int(len(r)), "return": float((1 + r).prod() - 1), "sharpe": ratio(r),
                     "market_return": float((1 + m).prod() - 1), "market_sharpe": ratio(m)})
    summary = "; ".join(f"{r['regime']}: {r['bars']} bars, strategy {r['return']:+.0%}, market {r['market_return']:+.0%}" for r in rows)
    graph = charts.bars("Sharpe ratio by market regime", [r["regime"] for r in rows],
                        {"Strategy": [r["sharpe"] for r in rows], "Market": [r["market_sharpe"] for r in rows]},
                        note=f"Regimes fitted on the data before {cut:%Y-%m-%d}; each bar uses the regime known the bar before.")
    return {"status": "info", "summary": summary, "regimes": rows, "fitted_before": str(cut.date())}, graph


def rules_of_thumb(stats, mine, market):
    """Common minimum requirements. Meeting them proves little; missing one deserves an explanation."""
    enough, _ = gate_trades(stats["round_trips"], MIN_TRADES_RULE)  # the same two rules as the gates of `validate`
    ahead, _ = gate_beats_hold(mine["return"], market["return"])
    return [
        {"rule": "at least 50 closed trades", "met": enough, "found": str(stats["round_trips"])},
        {"rule": "beats buying and holding", "met": ahead,
         "found": f"{mine['return']:+.0%} against {market['return']:+.0%}"},
        {"rule": "return at least twice the worst drawdown", "met": gate_return_drawdown(mine["return"], mine["max_drawdown"], 2.0)[0],
         "found": f"{mine['return']:+.0%} for a drawdown of {mine['max_drawdown']:.0%}"},
    ]


def stress(cls, params, prices, config, detail=None):
    params = {**cls.params, **(params or {})}
    if len(prices) < 100:
        raise UsageError("a stress report needs at least 100 bars")
    periods = periods_of(prices, config)
    result = engine.run(prices, cls(**params), detail=detail, **costs(config))
    hold = engine.run(prices, _Hold(), **costs(config))
    mine, market = engine.metrics(result.equity, periods), engine.metrics(hold.equity, periods)
    stats = engine.trade_stats(result.rounds)
    nearby = settings(cls, params, prices, config, detail, mine["sharpe"], periods)
    order, order_graph = trade_order(result.rounds, config["seed"])
    mood, mood_graph = by_regime(prices, result.equity, config, periods)
    graphs = [charts.candles("Price and trades", prices, result.rounds),
              *charts.curves({cls.__name__: result.equity, "Buy and hold": hold.equity})]
    if nearby["variants"]:
        graphs.append(charts.bars("Sharpe ratio when one setting moves",
                                  [f"{r['setting']}={r['value']:g}" for r in nearby["variants"]],
                                  {"Nearby setting": [r["sharpe"] for r in nearby["variants"]]},
                                  note=f"Chosen settings: {mine['sharpe']:.2f}."))
    surface = parameter_map(cls, params, prices, config, detail, periods)
    graphs += [g for g in (surface, *(order_graph or []), mood_graph) if g] + charts.trade_results(result.rounds)
    out = {"strategy": cls.__name__, "params": params, "start": str(prices.index[0].date()), "end": str(prices.index[-1].date()),
           "metrics": mine, "buy_and_hold": market, **stats, "settings": nearby, "trade_order": order, "regimes": mood,
           "rules_of_thumb": rules_of_thumb(stats, mine, market)}
    return out, graphs


class _Hold(Strategy):
    def on_bar(self, bar):
        return 1.0
