"""Statistics against self-deception."""
import numpy as np
from scipy.stats import kurtosis, norm, skew


def perturb(prices, noise, rng):
    """Same history with random noise on each day's return, sized as a fraction of the daily volatility.

    The whole bar is rescaled, so high >= open, close >= low stays true.
    """
    sigma = np.log(prices.close).diff().std()
    factor = np.exp(np.cumsum(rng.normal(0, noise * sigma, len(prices))))
    out = prices.copy()
    for col in ("open", "high", "low", "close"):
        out[col] = prices[col] * factor
    return out


RESAMPLE_BLOCK = 20


def block_indices(n, block, rng):
    """`n` bar numbers made of runs of `block` consecutive bars started at random places (a moving-block bootstrap)."""
    block = max(1, min(block, n))
    starts = rng.integers(0, n - block + 1, -(-n // block))
    return (starts[:, None] + np.arange(block)).ravel()[:n]


def block_resample(prices, rng, block=RESAMPLE_BLOCK, indices=None):
    """A history made of blocks of the real bars in another order: the same bars, their gaps and ranges, but no lasting trend or timing.

    Each bar is kept as ratios to the close before it, so the highs and lows stay valid; the dates and the first price are the real ones.
    Pass the same `indices` for several markets to keep the links between them.
    """
    if indices is None:
        indices = block_indices(len(prices), block, rng)
    close = prices.close.to_numpy(dtype=float)
    before = np.r_[prices.open.iloc[0], close[:-1]]
    out = prices.copy()
    ratios = {c: (prices[c].to_numpy(dtype=float) / before)[indices] for c in ("open", "high", "low", "close")}
    level = np.r_[prices.open.iloc[0], prices.open.iloc[0] * np.cumprod(ratios["close"])[:-1]]
    for c, r in ratios.items():
        out[c] = level * r
    out["volume"] = prices.volume.to_numpy()[indices]
    return out


def expected_max_sharpe(trials, variance):
    """Best Sharpe ratio (per period) that `trials` strategies with no skill at all would show, just by luck."""
    gamma = 0.5772156649015329  # Euler-Mascheroni
    return np.sqrt(variance) * ((1 - gamma) * norm.ppf(1 - 1 / trials) + gamma * norm.ppf(1 - 1 / (trials * np.e)))


def deflated_sharpe(returns, trial_sharpes, trials=None):
    """Deflated Sharpe ratio (Bailey and Lopez de Prado, 2014).

    Probability that the chosen strategy's true Sharpe ratio is above what luck alone would give after trying this many
    variants, allowing for skewed and fat-tailed returns. Sharpe ratios here are per period, not annualised.
    `trials`: how many were really tried, when more than the Sharpe ratios given (some were not measured, or were run elsewhere);
    the spread of those given is then taken as the spread of all. Returns (probability, luck threshold per period).
    """
    r = np.asarray(returns, dtype=float)
    sharpe = r.mean() / r.std(ddof=1)
    bar = expected_max_sharpe(max(trials or 0, len(trial_sharpes)), np.var(trial_sharpes, ddof=1))
    spread = np.sqrt(1 - skew(r) * sharpe + (kurtosis(r, fisher=False) - 1) / 4 * sharpe**2)
    return float(norm.cdf((sharpe - bar) * np.sqrt(len(r) - 1) / spread)), float(bar)


def _spread(r, sharpe):
    """Variance factor of the Sharpe ratio estimate for returns with this skewness and kurtosis (Mertens, Bailey and Lopez de Prado)."""
    return 1 - skew(r) * sharpe + (kurtosis(r, fisher=False) - 1) / 4 * sharpe**2


def sharpe_interval(returns, periods, level=0.95):
    """The Sharpe ratio (yearly) with its confidence interval, and the years of data behind it, or None when it cannot be told.

    The interval assumes independent returns, which positions that last for days make too optimistic: read it as the narrowest the data allows."""
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) < 30 or r.std(ddof=1) < 1e-12:
        return None
    sharpe = r.mean() / r.std(ddof=1)
    error = np.sqrt(max(_spread(r, sharpe), 1e-12) / (len(r) - 1))
    z = norm.ppf(0.5 + level / 2)
    year = np.sqrt(periods)
    return {"sharpe": float(sharpe * year), "low": float((sharpe - z * error) * year), "high": float((sharpe + z * error) * year), "years": float(len(r) / periods), "level": level}


def min_track_record(returns, periods, benchmark=0.0, level=0.95):
    """Years of data needed for this Sharpe ratio to be above `benchmark` (yearly) with probability `level` (Bailey and Lopez de Prado's MinTRL); None when it is not above it."""
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) < 30 or r.std(ddof=1) < 1e-12:
        return None
    sharpe, ref = r.mean() / r.std(ddof=1), benchmark / np.sqrt(periods)
    if sharpe <= ref:
        return None
    z = norm.ppf(level)
    needed = 1 + max(_spread(r, sharpe), 1e-12) * (z / (sharpe - ref)) ** 2
    return float(needed / periods)


def alpha_beta(returns, market, periods):
    """Regression of the strategy's returns on the asset's: beta, yearly alpha, its t statistic and the share of variance explained.

    Indicative: returns are not normal and are autocorrelated, so the t statistic is only a rough guide."""
    r, m = np.asarray(returns, dtype=float), np.asarray(market, dtype=float)
    keep = np.isfinite(r) & np.isfinite(m)
    r, m = r[keep], m[keep]
    if len(r) < 30 or m.std() < 1e-12:
        return None
    beta = float(np.cov(r, m, ddof=1)[0, 1] / m.var(ddof=1))
    alpha = float(r.mean() - beta * m.mean())
    resid = r - alpha - beta * m
    error = float(np.sqrt(resid.var(ddof=2) / len(r)))
    explained = float(1 - resid.var() / r.var()) if r.var() > 1e-24 else 0.0
    return {"beta": beta, "alpha_year": alpha * periods, "t_alpha": alpha / error if error > 1e-15 else None, "explained": explained}
