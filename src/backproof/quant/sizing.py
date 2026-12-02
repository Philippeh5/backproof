"""Position sizing by the Kelly criterion: the fraction of the account that maximises the long-run growth rate."""
import numpy as np
from scipy.optimize import minimize_scalar


def kelly_bet(p, odds):
    """A bet won with probability `p` that pays `odds` times the stake and loses the stake otherwise: f = p - (1 - p) / odds."""
    if not 0 < p < 1 or odds <= 0:
        raise ValueError("p is between 0 and 1 and the odds are positive")
    return max(p - (1 - p) / odds, 0.0)


def growth(returns, fraction):
    """Mean log growth per period when `fraction` of the account is invested in each return."""
    r = np.asarray(returns, dtype=float)
    stake = 1 + fraction * r
    return float(np.mean(np.log(stake))) if (stake > 0).all() else -np.inf


def kelly_fraction(returns, cap=5.0):
    """The leverage that maximises the mean log growth of a series of simple returns, between 0 and `cap`; 0 when the mean is not positive."""
    r = np.asarray(returns, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) < 30:
        raise ValueError("at least 30 returns are needed")
    if r.mean() <= 0:
        return 0.0
    worst = r.min()
    limit = cap if worst >= 0 else min(cap, -1 / worst * (1 - 1e-9))  # leverage beyond this wipes the account out on the worst period
    found = minimize_scalar(lambda f: -growth(r, f), bounds=(0.0, limit), method="bounded", options={"xatol": 1e-10})
    return float(found.x)


def growth_curve(returns, fractions):
    return [growth(returns, f) for f in fractions]
