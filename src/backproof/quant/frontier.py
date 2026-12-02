"""Mean-variance portfolios: the minimum-variance portfolio, the maximum Sharpe ratio portfolio and the efficient frontier."""
import numpy as np
from scipy.optimize import minimize


def moments(returns, periods):
    """Annual mean returns and covariance matrix from a table of periodic simple returns."""
    r = np.asarray(returns, dtype=float)
    return r.mean(axis=0) * periods, np.cov(r, rowvar=False, ddof=1) * periods


def minimum_variance(cov, long_only=True):
    """Weights that minimise the variance and sum to 1. Without the long-only rule the answer is analytic: inv(S) 1 / (1' inv(S) 1)."""
    n = len(cov)
    if not long_only:
        w = np.linalg.solve(cov, np.ones(n))
        return w / w.sum()
    return _solve(lambda w: w @ cov @ w, n, [])


def tangency(mu, cov, risk_free=0.0, long_only=True):
    """Weights that maximise the Sharpe ratio (excess return over volatility)."""
    n = len(mu)
    if not long_only:
        w = np.linalg.solve(cov, mu - risk_free)
        return w / w.sum()
    return _solve(lambda w: -(w @ mu - risk_free) / np.sqrt(w @ cov @ w), n, [])


def frontier(mu, cov, points=25, long_only=True):
    """[(volatility, return, weights)] from the minimum-variance portfolio towards the best single asset, each the least risky for its return.

    The points come from trading return against variance, minimise w'Sw - lambda m'w, with lambda growing from 0: a target return
    fixed in advance has no feasible interior at the very top of the range (the best asset alone), which made the solver fail."""
    n = len(mu)
    scale = float(np.mean(np.diag(cov)) / max(np.mean(np.abs(mu)), 1e-12))
    out = []
    for lam in np.concatenate([[0.0], np.geomspace(0.003 * scale, 300 * scale, 120)]):
        w = _solve(lambda w, l=lam: w @ cov @ w - l * (w @ mu), n, [], long_only)
        out.append((float(np.sqrt(w @ cov @ w)), float(w @ mu), w))
    out.sort(key=lambda p: p[1])
    kept = [out[0]]
    for point in out[1:]:  # keep each step that moves along the curve, at most `points` of them
        if point[1] > kept[-1][1] + 1e-9 and point[0] >= kept[-1][0] - 1e-9:
            kept.append(point)
    if len(kept) > points:  # evenly spaced in return along the curve
        wanted = np.linspace(kept[0][1], kept[-1][1], points)
        chosen = sorted({int(np.argmin([abs(k[1] - w) for k in kept])) for w in wanted})
        kept = [kept[i] for i in chosen]
    return kept


def _solve(objective, n, constraints, long_only=True):
    start = np.full(n, 1 / n)
    found = minimize(objective, start, method="SLSQP", bounds=[(0, 1)] * n if long_only else None,
                     constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1}, *constraints], options={"maxiter": 500, "ftol": 1e-14})
    if not found.success:
        raise ValueError(f"no solution: {found.message}")
    return found.x
