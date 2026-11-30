"""Parameter search that keeps the later data out of the choice."""
import numpy as np
import pandas as pd

from backproof import engine
from backproof.validate import build, combinations, costs, periods_of, split_point
from backproof.workspace import UsageError


def rank(cls, prices, config, grid=None, metric="sharpe"):
    rows = []
    for params in combinations(grid or cls.grid, cls.params):
        strategy = build(cls, params)
        if strategy is not None:
            m = engine.metrics(engine.run(prices, strategy, **costs(config)).equity, periods_of(prices, config))
            rows.append({"params": params, **m})
    if not rows:
        raise UsageError("no valid parameter combination")
    return sorted(rows, key=lambda r: r[metric], reverse=True)


def optimize(cls, prices, config, metric="sharpe", top=10):
    """Choose on the first part of the data, then show how the choice did on the rest."""
    if not cls.grid:
        raise UsageError(f"{cls.__name__} declares no grid of parameters")
    cut = split_point(prices, config)
    rows = rank(cls, prices.loc[prices.index < cut], config, metric=metric)
    for row in rows[:top]:
        later = engine.run(prices, cls(**row["params"]), trade_from=cut, **costs(config))
        row["out_of_sample"] = engine.metrics(later.equity, periods_of(prices, config))
    return {"strategy": cls.__name__, "split": str(cut.date()), "metric": metric, "combinations": len(rows), "top": rows[:top]}


def walk_forward(cls, prices, config, train=730, test=180, metric="sharpe"):
    """Re-choose the parameters on a rolling window, trade the following period, stitch the unseen periods together."""
    if not cls.grid:
        raise UsageError(f"{cls.__name__} declares no grid of parameters")
    if train < 60 or test < 10 or len(prices) < train + test:
        raise UsageError(f"need at least {train + test} bars (train {train} >= 60, test {test} >= 10)")
    windows, pieces = [], []
    for start in range(train, len(prices) - test + 1, test):
        history = prices.iloc[start - train:start + test]
        best = rank(cls, history.iloc[:train], config, metric=metric)[0]
        first = history.index[train]
        # the run starts flat on the first test day; each window is traded on its own
        result = engine.run(history, cls(**best["params"]), trade_from=first, **costs(config))
        pieces.append(engine.returns(result.equity))
        windows.append({"from": str(first.date()), "to": str(history.index[-1].date()), "params": best["params"],
                        "train_sharpe": best["sharpe"], "test_return": float(result.equity.iloc[-1] / result.equity.iloc[0] - 1)})
    joined = pd.concat(pieces)
    equity = config["cash"] * (1 + joined).cumprod()
    return {"strategy": cls.__name__, "train_bars": train, "test_bars": test, "windows": windows,
            "unseen": engine.metrics(equity, periods_of(prices, config))}, equity
