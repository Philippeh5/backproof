"""Parameter search that keeps the later data out of the choice.

`prices` is one price table, or for a strategy on several markets a {symbol: table} dictionary with common dates.
"""
import numpy as np
import pandas as pd

from backproof import charts, engine, multi
from backproof.validate import build, combinations, costs, periods_of, split_point
from backproof.workspace import UsageError


def clock(prices):
    """The table that gives the dates."""
    return next(iter(prices.values())) if isinstance(prices, dict) else prices


def cut_out(prices, take):
    return {s: take(f) for s, f in prices.items()} if isinstance(prices, dict) else take(prices)


def run(prices, strategy, **options):
    return (multi.run if isinstance(prices, dict) else engine.run)(prices, strategy, **options)


def rank(cls, prices, config, grid=None, metric="sharpe"):
    rows = []
    for params in combinations(grid or cls.grid, cls.params):
        strategy = build(cls, params)
        if strategy is not None:
            m = engine.metrics(run(prices, strategy, **costs(config)).equity, periods_of(clock(prices), config))
            rows.append({"params": params, **m})
    if not rows:
        raise UsageError("no valid parameter combination")
    return sorted(rows, key=lambda r: r[metric], reverse=True)


def optimize(cls, prices, config, metric="sharpe", top=10):
    """Choose on the first part of the data, then show how the choice did on the rest."""
    if not cls.grid:
        raise UsageError(f"{cls.__name__} declares no grid of parameters")
    cut = split_point(clock(prices), config)
    rows = rank(cls, cut_out(prices, lambda f: f.loc[f.index < cut]), config, metric=metric)
    for row in rows[:top]:
        later = run(prices, cls(**row["params"]), trade_from=cut, **costs(config))
        row["out_of_sample"] = engine.metrics(later.equity, periods_of(clock(prices), config))
    return {"strategy": cls.__name__, "split": str(cut.date()), "metric": metric, "combinations": len(rows), "top": rows[:top],
            "parameter_map": parameter_map(cls, rows, metric), "tried": [(r["params"], r["sharpe"]) for r in rows]}


def parameter_map(cls, rows, metric):
    """The chosen metric over the two first settings of the grid, averaged over any others; None with a single setting."""
    names = [n for n, v in cls.grid.items() if len(v) > 1][:2]
    if len(names) < 2:
        return None
    across, down = names

    def cell(x, y):
        found = [r[metric] for r in rows if r["params"][across] == x and r["params"][down] == y]
        return float(np.mean(found)) if found else None

    return charts.heatmap(f"{metric} on the data used to choose", across, cls.grid[across], down, cls.grid[down],
                          [[cell(x, y) for x in cls.grid[across]] for y in cls.grid[down]],
                          "A good region is more believable than a single good cell." + (" Averaged over the other settings." if len(cls.grid) > 2 else ""))


def walk_forward(cls, prices, config, train=730, test=180, metric="sharpe"):
    """Re-choose the parameters on a rolling window, trade the following period, stitch the unseen periods together."""
    if not cls.grid:
        raise UsageError(f"{cls.__name__} declares no grid of parameters")
    dates = clock(prices).index
    if train < 60 or test < 10 or len(dates) < train + test:
        raise UsageError(f"need at least {train + test} bars (train {train} >= 60, test {test} >= 10), got {len(dates)}")
    windows, pieces = [], []
    for start in range(train, len(dates) - test + 1, test):
        history = cut_out(prices, lambda f: f.iloc[start - train:start + test])
        best = rank(cls, cut_out(history, lambda f: f.iloc[:train]), config, metric=metric)[0]
        first = clock(history).index[train]
        # the run starts flat on the first test day; each window is traded on its own
        result = run(history, cls(**best["params"]), trade_from=first, **costs(config))
        pieces.append(engine.returns(result.equity))
        windows.append({"from": str(first.date()), "to": str(clock(history).index[-1].date()), "params": best["params"],
                        "train_sharpe": best["sharpe"], "test_return": float(result.equity.iloc[-1] / result.equity.iloc[0] - 1)})
    joined = pd.concat(pieces)
    equity = engine.compound(config["cash"], joined, dates[train])
    unused = len(dates) - train - len(windows) * test
    return {"strategy": cls.__name__, "train_bars": train, "test_bars": test, "windows": windows, "unused_bars": unused, "unused_from": str(dates[-unused].date()) if unused else None,
            "unseen": engine.metrics(equity, periods_of(clock(prices), config))}, equity
