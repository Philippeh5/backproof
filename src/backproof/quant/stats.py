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


def expected_max_sharpe(trials, variance):
    """Best Sharpe ratio (per period) that `trials` strategies with no skill at all would show, just by luck."""
    gamma = 0.5772156649015329  # Euler-Mascheroni
    return np.sqrt(variance) * ((1 - gamma) * norm.ppf(1 - 1 / trials) + gamma * norm.ppf(1 - 1 / (trials * np.e)))


def deflated_sharpe(returns, trial_sharpes):
    """Deflated Sharpe ratio (Bailey and Lopez de Prado, 2014).

    Probability that the chosen strategy's true Sharpe ratio is above what luck alone would give after trying this many
    variants, allowing for skewed and fat-tailed returns. Sharpe ratios here are per period, not annualised.
    Returns (probability, luck threshold per period).
    """
    r = np.asarray(returns, dtype=float)
    sharpe = r.mean() / r.std(ddof=1)
    bar = expected_max_sharpe(len(trial_sharpes), np.var(trial_sharpes, ddof=1))
    spread = np.sqrt(1 - skew(r) * sharpe + (kurtosis(r, fisher=False) - 1) / 4 * sharpe**2)
    return float(norm.cdf((sharpe - bar) * np.sqrt(len(r) - 1) / spread)), float(bar)
