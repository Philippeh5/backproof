"""European options: Black-Scholes, Monte Carlo, implied volatility, Deribit smile."""
from datetime import datetime, timezone

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm

YEAR = 365 * 24 * 3600


def bs_price(spot, strike, t, rate, vol, kind="call"):
    """European option price. t in years, rate continuously compounded."""
    d1 = (np.log(spot / strike) + (rate + 0.5 * vol**2) * t) / (vol * np.sqrt(t))
    d2 = d1 - vol * np.sqrt(t)
    sign = 1 if kind == "call" else -1
    return sign * (spot * norm.cdf(sign * d1) - strike * np.exp(-rate * t) * norm.cdf(sign * d2))


def mc_price(spot, strike, t, rate, vol, kind="call", n=200_000, seed=0):
    """Monte Carlo price with antithetic draws. Returns (price, standard error)."""
    z = np.random.default_rng(seed).standard_normal(n // 2)
    sign = 1 if kind == "call" else -1

    def payoff(draw):
        end = spot * np.exp((rate - 0.5 * vol**2) * t + vol * np.sqrt(t) * draw)
        return np.exp(-rate * t) * np.maximum(sign * (end - strike), 0)

    pairs = 0.5 * (payoff(z) + payoff(-z))  # each antithetic pair is one independent sample
    return pairs.mean(), pairs.std(ddof=1) / np.sqrt(len(pairs))


def mc_price_control(spot, strike, t, rate, vol, kind="call", n=200_000, seed=0):
    """Antithetic Monte Carlo with a control variate: the discounted end price, whose true mean is today's price.

    Whatever error the simulation makes on that known quantity, it makes a correlated error on the option: subtract it.
    """
    z = np.random.default_rng(seed).standard_normal(n // 2)
    sign = 1 if kind == "call" else -1
    ends = [spot * np.exp((rate - 0.5 * vol**2) * t + vol * np.sqrt(t) * d) for d in (z, -z)]
    payoff = sum(np.maximum(sign * (e - strike), 0) for e in ends) / 2 * np.exp(-rate * t)
    control = sum(ends) / 2 * np.exp(-rate * t)  # expectation = spot
    beta = np.cov(payoff, control)[0, 1] / control.var(ddof=1)
    adjusted = payoff - beta * (control - spot)
    return adjusted.mean(), adjusted.std(ddof=1) / np.sqrt(len(adjusted))


def implied_vol(price, spot, strike, t, rate, kind="call"):
    """Volatility that reproduces the price; None if no volatility between 1% and 500% can."""
    f = lambda v: bs_price(spot, strike, t, rate, v, kind) - price
    if f(0.01) * f(5.0) > 0:
        return None
    return brentq(f, 0.01, 5.0, xtol=1e-8)


def smile_points(chain, min_days=7, max_days=400):
    """Out-of-the-money quotes with a real bid, converted from BTC to USD, with their implied volatility.

    Deribit quotes premiums in BTC and each expiry has its own forward (underlying_price), so we price on that
    forward with a zero rate (Black-76).
    """
    rows = []
    asof = chain.creation_timestamp.max() / 1000  # one clock for the whole snapshot, so an expiry has one maturity
    for q in chain.itertuples():
        _, expiry, strike, cp = q.instrument_name.split("-")
        end = datetime.strptime(expiry, "%d%b%y").replace(hour=8, tzinfo=timezone.utc).timestamp()
        t = (end - asof) / YEAR
        strike, fwd, kind = float(strike), q.underlying_price, "call" if cp == "C" else "put"
        otm = strike >= fwd if kind == "call" else strike < fwd
        if not (otm and q.bid_price > 0 and q.ask_price >= q.bid_price and min_days / 365 <= t <= max_days / 365):
            continue
        if not 0.6 <= strike / fwd <= 1.6:
            continue
        mid_usd = 0.5 * (q.bid_price + q.ask_price) * fwd
        vol = implied_vol(mid_usd, fwd, strike, t, 0.0, kind)
        if vol is not None:
            rows.append((t * 365, strike / fwd, vol * 100, q.mark_iv))
    return np.array(sorted(rows))


def greeks(spot, strike, t, rate, vol, kind="call"):
    """Sensitivities of the Black-Scholes price. vega per 1.00 of volatility, theta per year, rho per 1.00 of rate."""
    d1 = (np.log(spot / strike) + (rate + 0.5 * vol**2) * t) / (vol * np.sqrt(t))
    d2 = d1 - vol * np.sqrt(t)
    sign = 1 if kind == "call" else -1
    discounted = strike * np.exp(-rate * t)
    return {"delta": float(sign * norm.cdf(sign * d1)), "gamma": float(norm.pdf(d1) / (spot * vol * np.sqrt(t))),
            "vega": float(spot * norm.pdf(d1) * np.sqrt(t)),
            "theta": float(-spot * norm.pdf(d1) * vol / (2 * np.sqrt(t)) - sign * rate * discounted * norm.cdf(sign * d2)),
            "rho": float(sign * t * discounted * norm.cdf(sign * d2))}
