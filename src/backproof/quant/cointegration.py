"""Engle-Granger cointegration test, written out: do two price series stay tied together?

1. Regress one log price on the other. 2. Test whether the residual returns to zero (augmented Dickey-Fuller, number of lags
chosen by AIC). Critical values: MacKinnon (2010), two variables with a constant.
"""
import numpy as np

CRITICAL = {"1%": (-3.89644, -10.9519, -22.527), "5%": (-3.33613, -6.1101, -6.823), "10%": (-3.04445, -4.2412, -2.720)}


def _ols(x, y):
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    residual = y - x @ beta
    return beta, residual


def adf(series, max_lag=None):
    """t statistic of the augmented Dickey-Fuller regression without constant (for regression residuals)."""
    e = np.asarray(series, dtype=float)
    n = len(e)
    max_lag = int(np.ceil(12 * (n / 100) ** 0.25)) if max_lag is None else max_lag
    max_lag = min(max_lag, n // 2 - 2)
    delta = np.diff(e)

    def regression(lags, start):
        x = np.column_stack([e[start:-1]] + [delta[start - k:len(delta) - k] for k in range(1, lags + 1)])
        return x, delta[start:]

    scores = []
    for lags in range(max_lag + 1):  # same sample for every candidate, so that AIC values compare
        x, y = regression(lags, max_lag)
        _, residual = _ols(x, y)
        scores.append(len(y) * np.log(residual @ residual / len(y)) + 2 * (lags + 1))
    lags = int(np.argmin(scores))
    x, y = regression(lags, lags)
    beta, residual = _ols(x, y)
    variance = residual @ residual / (len(y) - x.shape[1])
    covariance = variance * np.linalg.inv(x.T @ x)
    return float(beta[0] / np.sqrt(covariance[0, 0])), lags


def engle_granger(a, b):
    """Test of log(a) against log(b). Cointegration is accepted when the statistic is below the critical value."""
    y, x = np.log(np.asarray(a, dtype=float)), np.log(np.asarray(b, dtype=float))
    if len(y) != len(x) or len(y) < 60:
        raise ValueError("two series of the same length, 60 observations at least")
    design = np.column_stack([x, np.ones(len(x))])
    (slope, level), residual = _ols(design, y)
    if np.std(residual) < 1e-10:
        raise ValueError("the two series are an exact multiple of each other")
    statistic, lags = adf(residual)
    t = len(y) - 1
    critical = {name: c0 + c1 / t + c2 / t**2 for name, (c0, c1, c2) in CRITICAL.items()}
    pull = np.polyfit(residual[:-1], np.diff(residual), 1)[0]
    half_life = float(np.log(0.5) / np.log1p(pull)) if -1 < pull < 0 else None
    return {"statistic": statistic, "lags": lags, "critical": critical, "cointegrated_at_5%": bool(statistic < critical["5%"]),
            "hedge_ratio": float(slope), "level": float(level), "half_life_bars": half_life, "observations": len(y)}
