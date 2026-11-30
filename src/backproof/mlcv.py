"""Combinatorial purged cross-validation for the built-in models (Lopez de Prado, 2018).

The data is cut into groups; every way of holding out `test_groups` of them is trained on the others, after removing the rows
whose label overlaps a held-out group (purging) and the rows after it whose features still look back into it (embargo). The held-out predictions are then assembled
into several complete histories. Unlike walk-forward, training may use data that comes after a test group: it measures how
stable a model is, not what trading it would have earned.
"""
from itertools import combinations
from math import comb

import numpy as np
import pandas as pd

from backproof import engine, ml
from backproof.validate import Replay, costs, periods_of
from backproof.workspace import UsageError


def training_rows(n, held_out, horizon, embargo):
    """Row numbers usable for training when the groups `held_out` (arrays of row numbers) are the test set."""
    keep = np.ones(n, dtype=bool)
    for group in held_out:
        first, last = group[0], group[-1]
        # remove the test rows, earlier rows whose label reaches into the group, and the embargo after it
        keep[max(first - horizon, 0):min(last + 1 + horizon + embargo, n)] = False
    return np.flatnonzero(keep)


def evaluate(prices, name, config, horizon=5, groups=6, test_groups=2, embargo=ml.MEMORY, threshold=0.55, allow_short=False):
    if not (3 <= groups <= 12 and 1 <= test_groups < groups and horizon >= 1 and embargo >= 0):
        raise UsageError("need 3 to 12 groups, at least one test group and one training group, horizon >= 1, embargo >= 0")
    if comb(groups, test_groups) > 200:
        raise UsageError("too many combinations (200 at most)")
    x, y = ml.features(prices), ml.labels(prices, horizon)
    usable = np.flatnonzero(x.notna().all(axis=1).to_numpy())
    if len(usable) < groups * 50:
        raise UsageError(f"need at least {groups * 50} usable bars")
    parts = np.array_split(np.arange(usable[0], len(prices)), groups)
    predictions = {g: [] for g in range(groups)}
    for held in combinations(range(groups), test_groups):
        rows = training_rows(len(prices), [parts[g] for g in held], horizon, embargo)
        rows = rows[np.isin(rows, usable) & y.iloc[rows].notna().to_numpy()]
        target = y.iloc[rows].to_numpy()
        if len(rows) < 50 or len(np.unique(target)) < 2:
            raise UsageError("a split leaves too little training data: use fewer test groups or a shorter embargo")
        train_x = x.iloc[rows].to_numpy()
        mean, std = train_x.mean(axis=0), train_x.std(axis=0)
        std[std == 0] = 1
        model = ml.make(name, config["seed"])
        model.fit((train_x - mean) / std, target)
        for g in held:
            block = parts[g]
            p = np.full(len(block), 0.5)
            ok = np.isin(block, usable)
            p[ok] = model.predict((x.iloc[block[ok]].to_numpy() - mean) / std)
            predictions[g].append(p)
    paths = len(predictions[0])  # each group is held out the same number of times
    tail = prices.iloc[parts[0][0]:]
    periods = periods_of(prices, config)
    sharpes, returns = [], []
    for path in range(paths):
        p = pd.Series(np.concatenate([predictions[g][path] for g in range(groups)]), index=tail.index)
        positions = (p > threshold).astype(float) - float(allow_short) * (p < 1 - threshold)
        m = engine.metrics(engine.run(tail, Replay(positions), **costs(config)).equity, periods)
        sharpes.append(m["sharpe"])
        returns.append(m["return"])
    return {"model": name, "splits": comb(groups, test_groups), "paths": paths, "sharpe_median": float(np.median(sharpes)),
            "sharpe_worst": float(min(sharpes)), "sharpe_best": float(max(sharpes)), "return_median": float(np.median(returns)),
            "share_of_paths_losing": float(np.mean(np.array(returns) <= 0))}
