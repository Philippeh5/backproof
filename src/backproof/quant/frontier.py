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
    return _qp(np.asarray(cov, dtype=float), np.zeros(n), np.ones(n), True)


def tangency(mu, cov, risk_free=0.0, long_only=True):
    """Weights that maximise the Sharpe ratio (excess return over volatility)."""
    mu, cov = np.asarray(mu, dtype=float), np.asarray(cov, dtype=float)
    excess = mu - risk_free
    if not long_only:
        w = np.linalg.solve(cov, excess)
        if w.sum() <= 1e-12:
            raise ValueError("with shorts allowed there is no maximum Sharpe portfolio whose weights sum to 1 here: no combination of these assets "
                             "beats the risk-free rate on balance, so the Sharpe ratio keeps rising with ever larger bets")
        return w / w.sum()
    if not (excess > 0).any():
        raise ValueError("no asset returns more than the risk-free rate")
    w = _qp(cov, np.zeros(len(mu)), excess, True)  # minimise the variance for an excess return of 1, then scale to sum to 1
    return w / w.sum()


def frontier(mu, cov, points=25, long_only=True):
    """[(volatility, return, weights)] from the minimum-variance portfolio towards the best single asset, each the least risky for its return.

    The points come from trading return against variance, minimise w'Sw - lambda m'w, with lambda growing from 0: a target return
    fixed in advance has no feasible interior at the very top of the range (the best asset alone)."""
    mu, cov = np.asarray(mu, dtype=float), np.asarray(cov, dtype=float)
    n = len(mu)
    scale = float(np.mean(np.diag(cov)) / max(np.mean(np.abs(mu)), 1e-12))
    out = []
    for lam in np.concatenate([[0.0], np.geomspace(0.003 * scale, 300 * scale, 120)]):
        w = _qp(cov, lam * mu, np.ones(n), long_only)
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


def _qp(cov, linear, a, long_only):
    """Minimise w'Sw - linear'w subject to a'w = 1 and, if `long_only`, w >= 0, by an active-set method: solve for the assets that
    are held, drop one that goes negative, and bring back one whose optimality condition is violated. Exact, and the same on every
    platform (the iterative solvers it replaces failed on some)."""
    n = len(cov)
    free = set(range(n))
    for _ in range(10 * n + 20):
        idx = sorted(free)
        m = len(idx)
        kkt = np.zeros((m + 1, m + 1))
        kkt[:m, :m] = 2 * cov[np.ix_(idx, idx)]
        kkt[:m, m] = a[idx]
        kkt[m, :m] = a[idx]
        rhs = np.concatenate([linear[idx], [1.0]])
        solution = np.linalg.lstsq(kkt, rhs, rcond=None)[0]
        held, nu = solution[:m], solution[m]
        if long_only and (held < -1e-12).any():
            free.discard(idx[int(np.argmin(held))])
            if not free:
                raise ValueError("no solution")
            continue
        w = np.zeros(n)
        w[idx] = held
        if not long_only:
            return w
        slope = 2 * cov @ w - linear + nu * a  # must not be negative for an asset that is left out
        out = [j for j in range(n) if j not in free and slope[j] < -1e-10]
        if not out:
            return np.where(w < 0, 0.0, w)
        free.add(min(out, key=lambda j: slope[j]))
    raise ValueError("no solution")
