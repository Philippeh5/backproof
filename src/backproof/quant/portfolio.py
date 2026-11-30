"""Long-only portfolios, re-weighted from past returns only."""
import numpy as np
import pandas as pd
from scipy.optimize import minimize

METHODS = ("equal", "inverse-vol", "min-variance", "risk-parity")


def weights(past, method):
    """Weights (positive, summing to 1) from a table of past returns."""
    n = past.shape[1]
    if method == "equal":
        return np.full(n, 1 / n)
    covariance = np.cov(past, rowvar=False)
    covariance = 0.95 * covariance + 0.05 * np.diag(np.diag(covariance))  # light shrinkage keeps it invertible
    vol = np.sqrt(np.diag(covariance))
    if np.any(vol <= 0):
        raise ValueError("a market never moved in the window")
    inverse = (1 / vol) / (1 / vol).sum()
    if method == "inverse-vol":
        return inverse
    scaled = covariance / np.mean(np.diag(covariance))
    if method == "min-variance":
        found = minimize(lambda w: w @ scaled @ w, inverse, jac=lambda w: 2 * scaled @ w, method="SLSQP", bounds=[(0, 1)] * n,
                         constraints={"type": "eq", "fun": lambda w: w.sum() - 1}, options={"ftol": 1e-12, "maxiter": 500})
        w = np.clip(found.x, 0, None)
    elif method == "risk-parity":  # minimise 0.5 w'Cw - mean(log w): its optimum gives equal risk contributions
        found = minimize(lambda w: 0.5 * w @ scaled @ w - np.log(w).mean(), inverse, jac=lambda w: scaled @ w - 1 / (n * w),
                         method="L-BFGS-B", bounds=[(1e-9, None)] * n, options={"ftol": 1e-15, "gtol": 1e-10, "maxiter": 1000})
        w = found.x
    else:
        raise ValueError(f"unknown method {method!r}")
    return w / w.sum()


def backtest(closes, method, window=90, rebalance=30, cost=0.0015):
    """Returns of a portfolio re-weighted every `rebalance` bars. Weights decided at a close apply from the next bar and
    drift with prices until the next rebalancing; `cost` is charged on the amount traded."""
    returns = closes.pct_change().iloc[1:]
    values = returns.to_numpy()
    held = np.zeros(values.shape[1])
    out, history = [], []
    for t in range(window, len(values)):
        traded = 0.0
        if (t - window) % rebalance == 0:
            target = weights(values[t - window:t], method)  # strictly earlier bars
            traded = np.abs(target - held).sum()
            held = target
            history.append({"date": str(returns.index[t].date()), "weights": dict(zip(closes.columns, map(float, target.round(4))))})
        gain = float(held @ values[t])
        out.append(gain - cost * traded)
        held = held * (1 + values[t]) / (1 + gain)
    return pd.Series(out, index=returns.index[window:]), history
