"""Delta hedging an option sold at one volatility while the market moves at another, rebalancing at discrete steps."""
import numpy as np
from scipy.stats import norm

from backproof.quant import options


def hedge_paths(paths, strike, t, rate, implied, kind="call", cost=0.0):
    """Profit of selling one option and holding its Black-Scholes delta along each price path.

    `paths`: array (scenarios, steps + 1) of prices; the option expires at the last column. The premium is received and the
    delta computed at `implied` volatility. `cost` is charged on the value of every share traded, including the final unwind.
    """
    paths = np.asarray(paths, dtype=float)
    steps = paths.shape[1] - 1
    dt = t / steps
    sign = 1 if kind == "call" else -1

    def delta(spot, left):
        d1 = (np.log(spot / strike) + (rate + 0.5 * implied**2) * left) / (implied * np.sqrt(left))
        return sign * norm.cdf(sign * d1)

    cash = np.full(len(paths), float(options.bs_price(paths[0, 0], strike, t, rate, implied, kind)))
    cash = cash if np.allclose(paths[:, 0], paths[0, 0]) else np.asarray(options.bs_price(paths[:, 0], strike, t, rate, implied, kind))
    held = np.zeros(len(paths))
    for i in range(steps):
        wanted = delta(paths[:, i], t - i * dt)
        trade = wanted - held
        cash -= trade * paths[:, i] + cost * np.abs(trade) * paths[:, i]
        held = wanted
        cash *= np.exp(rate * dt)
    final = paths[:, -1]
    cash += held * final - cost * np.abs(held) * final
    return cash - np.maximum(sign * (final - strike), 0)


def simulate(spot, t, drift, vol, steps, scenarios, seed=0):
    z = np.random.default_rng(seed).standard_normal((scenarios, steps))
    dt = t / steps
    moves = np.cumsum((drift - 0.5 * vol**2) * dt + vol * np.sqrt(dt) * z, axis=1)
    return spot * np.exp(np.column_stack([np.zeros(scenarios), moves]))
