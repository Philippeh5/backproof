"""A Kalman filter for a hedge ratio that changes slowly: y = beta x + alpha + noise, with beta and alpha following random walks."""
import numpy as np


def hedge_ratio(y, x, process=1e-5, noise=None, intercept_process=None):
    """Filtered estimates of (beta, alpha) at each date, using only data up to that date.

    `process` is the variance of the change of the ratio at each step; the intercept moves with `intercept_process` (default a hundredth of it); `noise` is the variance of the
    measurement error (default: the variance of the residuals of a regression on the first part of the data). Returns arrays of the
    state, and of the one-step-ahead forecast error of y, which should be small and unpredictable if the filter fits.
    """
    y, x = np.asarray(y, dtype=float), np.asarray(x, dtype=float)
    n = len(y)
    if n != len(x) or n < 30:
        raise ValueError("two series of the same length, at least 30 points")
    if noise is None:
        head = max(n // 5, 20)
        slope, level = np.polyfit(x[:head], y[:head], 1)
        noise = max(float(np.var(y[:head] - slope * x[:head] - level)), 1e-12)
    xc = x
    state = np.zeros(2)
    cov = np.eye(2) * 1e6  # almost no prior belief: the first points decide
    Q = np.diag([process, process * 0.01 if intercept_process is None else intercept_process])  # the intercept moves more slowly than the ratio
    states, errors = np.empty((n, 2)), np.empty(n)
    for t in range(n):
        cov = cov + Q  # predict
        h = np.array([xc[t], 1.0])
        forecast = h @ state
        s = h @ cov @ h + noise
        gain = cov @ h / s
        errors[t] = y[t] - forecast
        state = state + gain * errors[t]  # update
        cov = cov - np.outer(gain, h) @ cov
        states[t] = state
    return states, errors
