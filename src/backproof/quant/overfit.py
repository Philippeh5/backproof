"""Probability of backtest overfitting, by combinatorially symmetric cross-validation (Bailey, Borwein, Lopez de Prado
and Zhu, 2017).

Cut the returns of every variant into blocks; for each way of using half the blocks to choose, look where the chosen variant
ranks on the other half. PBO is the share of cases where it falls to the median or below.
"""
from itertools import combinations
from math import comb

import numpy as np

from scipy.stats import rankdata

MAX_SPLITS = 20_000


def sharpe(returns):
    """Per-period Sharpe ratio of each column; 0 where a variant never moves."""
    std = returns.std(axis=0, ddof=1)
    return np.divide(returns.mean(axis=0), std, out=np.zeros_like(std), where=std > 1e-12)


def pbo(returns, blocks=12):
    """`returns`: array (periods, variants). Returns the probability and the figures behind it."""
    returns = np.asarray(returns, dtype=float)
    if returns.ndim != 2 or returns.shape[1] < 2:
        raise ValueError("at least two variants are needed")
    if blocks < 4 or blocks % 2 or len(returns) < blocks * 10:
        raise ValueError("use an even number of blocks (4 or more) with at least 10 periods each")
    if comb(blocks, blocks // 2) > MAX_SPLITS:
        raise ValueError(f"{blocks} blocks give too many splits; use 16 or fewer")
    parts = np.array_split(np.arange(len(returns)), blocks)
    chosen_in, chosen_out, ranks = [], [], []
    for picked in combinations(range(blocks), blocks // 2):
        inside = np.concatenate([parts[i] for i in picked])
        outside = np.concatenate([parts[i] for i in range(blocks) if i not in picked])
        train, test = sharpe(returns[inside]), sharpe(returns[outside])
        best = int(np.argmax(train))
        ranks.append(rankdata(test)[best] / (returns.shape[1] + 1))  # 0 = worst unseen, 1 = best
        chosen_in.append(train[best])
        chosen_out.append(test[best])
    ranks, chosen_in, chosen_out = map(np.array, (ranks, chosen_in, chosen_out))
    counts, _ = np.histogram(ranks, bins=10, range=(0, 1))
    return {"rank_counts": [int(c) for c in counts], "pbo": float((ranks <= 0.5).mean()), "splits": len(ranks), "median_relative_rank": float(np.median(ranks)),
            "chosen_sharpe_seen": float(chosen_in.mean()), "chosen_sharpe_unseen": float(chosen_out.mean()),
            "share_unseen_loss": float((chosen_out < 0).mean())}  # a variant that never moves loses nothing
