"""One-day Value at Risk forecasts and their backtest."""
import numpy as np
import pandas as pd
from scipy.stats import chi2, norm


def var_forecasts(returns, level, window=365, decay=0.94):
    """One-day-ahead Value at Risk (a negative return), each computed only from earlier days."""
    past = returns.shift(1)
    return {
        "Historical, 365 days": past.rolling(window).quantile(1 - level),
        "Normal, 365 days": past.rolling(window).mean() + past.rolling(window).std() * norm.ppf(1 - level),
        "EWMA (RiskMetrics)": np.sqrt((past**2).ewm(alpha=1 - decay, adjust=False).mean()) * norm.ppf(1 - level),
    }


def kupiec(breaches, days, level):
    """p-value of the Kupiec test: is the breach rate compatible with the promised one?"""
    p, rate = 1 - level, breaches / days
    ll = lambda q: (days - breaches) * np.log(1 - q) + (breaches * np.log(q) if breaches else 0)
    return float(chi2.sf(-2 * (ll(p) - ll(min(max(rate, 1e-12), 1 - 1e-12))), 1))
