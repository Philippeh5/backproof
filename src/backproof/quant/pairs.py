"""Pairs trading on two price series, using past data only."""
import numpy as np
import pandas as pd


def zscores(a, b, window):
    """Hedge ratio (least squares on log prices) and z-score of today's gap, both estimated on the previous `window` days."""
    x, y = np.log(b), np.log(a)
    beta, z = np.full(len(a), np.nan), np.full(len(a), np.nan)
    for t in range(window, len(a)):
        past_x, past_y = x[t - window:t], y[t - window:t]
        slope, level = np.polyfit(past_x, past_y, 1)
        gap = past_y - slope * past_x - level
        beta[t] = slope
        z[t] = (y[t] - slope * x[t] - level) / gap.std(ddof=2)
    return beta, z


def positions(z, entry=2.0, exit=0.5, stop=4.0):
    """+1 long the gap, -1 short, 0 out. A trade is cut if the gap keeps widening, and waits to re-enter."""
    state, blocked, out = 0, False, []
    for value in z:
        if np.isnan(value):
            state = 0
        else:
            if blocked and abs(value) < exit:
                blocked = False
            if state == 0 and not blocked and entry < abs(value) < stop:
                state = -1 if value > 0 else 1
            elif state and abs(value) >= stop:
                state, blocked = 0, True
            elif state and (abs(value) < exit or np.sign(value) == state):
                state = 0
        out.append(state)
    return np.array(out)


def backtest(prices_a, prices_b, window=90, fee=0.001, **rules):
    """Daily returns of the strategy, half of the capital on each side at most."""
    a, b = prices_a.to_numpy(), prices_b.to_numpy()
    beta, z = zscores(a, b, window)
    state = positions(z, **rules)
    scale = 1 / (1 + np.abs(np.nan_to_num(beta)))  # gross exposure stays at 1
    weight_a, weight_b = state * scale, -state * scale * np.nan_to_num(beta)
    ret_a, ret_b = np.diff(a) / a[:-1], np.diff(b) / b[:-1]
    held_a, held_b = weight_a[:-1], weight_b[:-1]  # decided yesterday
    traded = np.abs(np.diff(weight_a, prepend=0))[:-1] + np.abs(np.diff(weight_b, prepend=0))[:-1]
    returns = held_a * ret_a + held_b * ret_b - fee * traded
    entries = int(((state[1:] != 0) & (state[1:] != state[:-1])).sum())
    return pd.Series(returns, index=prices_a.index[1:]), entries, z
