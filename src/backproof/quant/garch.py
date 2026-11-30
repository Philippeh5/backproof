"""GARCH(1,1) volatility by maximum likelihood (Gaussian), written out.

variance[t] = omega + alpha * (return[t-1] - mu)^2 + beta * variance[t-1]
"""
import numpy as np
from scipy.optimize import minimize
from scipy.signal import lfilter

SCALE = 100.0  # fit on percentage returns: much better conditioned


def variances(residuals, omega, alpha, beta, start):
    """Conditional variance of each observation, from earlier observations only."""
    shock = omega + alpha * np.concatenate([[start], residuals[:-1] ** 2])
    shock[0] = start  # the first value is the starting variance itself
    return lfilter([1.0], [1.0, -beta], shock)


def backcast(residuals):
    """Starting variance: exponentially weighted squares of the first observations."""
    n = min(75, len(residuals))
    weights = 0.94 ** np.arange(n)
    return float(residuals[:n] ** 2 @ (weights / weights.sum()))


def fit(returns):
    """Parameters in the units of `returns`."""
    r = np.asarray(returns, dtype=float) * SCALE
    if len(r) < 250 or np.std(r) <= 0:
        raise ValueError("GARCH needs at least 250 returns that are not all equal")

    def negative(p):
        mu, omega, alpha, beta = p
        e = r - mu
        v = variances(e, omega, alpha, beta, omega + (alpha + beta) * backcast(e))
        if np.any(v <= 0):
            return 1e12
        return 0.5 * np.sum(np.log(v) + e**2 / v)

    total = np.var(r)
    best = None
    for alpha, beta in ((0.05, 0.90), (0.10, 0.80), (0.15, 0.60)):  # a few starts: the surface can be flat
        found = minimize(negative, [r.mean(), total * (1 - alpha - beta), alpha, beta], method="SLSQP",
                         bounds=[(None, None), (1e-8, 10 * total), (0, 1), (0, 1)],
                         constraints={"type": "ineq", "fun": lambda p: 0.9999 - p[2] - p[3]}, options={"ftol": 1e-12, "maxiter": 500})
        if best is None or found.fun < best.fun:
            best = found
    mu, omega, alpha, beta = best.x
    persistence = alpha + beta
    return {"mu": float(mu / SCALE), "omega": float(omega / SCALE**2), "alpha": float(alpha), "beta": float(beta),
            "persistence": float(persistence), "half_life_bars": float(np.log(0.5) / np.log(persistence)) if 0 < persistence < 1 else None,
            "long_run_variance": float(omega / (1 - persistence) / SCALE**2),
            "log_likelihood": float(-best.fun - 0.5 * len(r) * np.log(2 * np.pi) + len(r) * np.log(SCALE))}


def filtered(returns, params):
    """One-step-ahead variance for every observation, given fitted parameters."""
    e = np.asarray(returns, dtype=float) - params["mu"]
    start = params["omega"] + params["persistence"] * backcast(e)
    return variances(e, params["omega"], params["alpha"], params["beta"], start)


def forecast(returns, params, horizon):
    """Variance expected for each of the next `horizon` bars."""
    e = np.asarray(returns, dtype=float) - params["mu"]
    following = params["omega"] + params["alpha"] * e[-1] ** 2 + params["beta"] * filtered(returns, params)[-1]
    long_run = params["long_run_variance"]
    return long_run + params["persistence"] ** np.arange(horizon) * (following - long_run)


def qlike(realised_squares, predicted):
    """Loss of a variance forecast against squared returns; lower is better and robust to the noise of the squares."""
    predicted = np.asarray(predicted, dtype=float)
    return float(np.mean(np.log(predicted) + np.asarray(realised_squares) / predicted))
