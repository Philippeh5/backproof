"""Cox-Ross-Rubinstein binomial tree for European and American options."""
import numpy as np


def tree_price(spot, strike, t, rate, vol, kind="call", american=False, steps=500):
    """Price of an option on a recombining tree with `steps` steps, no dividends. Returns (price, delta, gamma) read at the first steps."""
    if min(spot, strike, t, vol) <= 0 or steps < 3:
        raise ValueError("spot, strike, time and volatility must be positive, and there are at least 3 steps")
    dt = t / steps
    up = np.exp(vol * np.sqrt(dt))
    down = 1 / up
    growth = np.exp(rate * dt)
    q = (growth - down) / (up - down)
    if not 0 < q < 1:
        raise ValueError("the tree has an arbitrage: use more steps")
    sign = 1 if kind == "call" else -1
    discount = 1 / growth

    def prices(level, count):
        return spot * up ** (np.arange(count + 1) * 2 - level) * down ** level * 0 + spot * up ** (np.arange(count + 1)) * down ** (level - np.arange(count + 1))

    values = np.maximum(sign * (prices(steps, steps) - strike), 0.0)
    kept = {}
    for level in range(steps - 1, -1, -1):
        values = discount * (q * values[1:] + (1 - q) * values[:-1])
        if american:
            values = np.maximum(values, np.maximum(sign * (prices(level, level) - strike), 0.0))
        if level in (1, 2):
            kept[level] = values.copy()
    delta = (kept[1][1] - kept[1][0]) / (spot * up - spot * down)
    s_uu, s_ud, s_dd = spot * up * up, spot, spot * down * down
    d_up = (kept[2][2] - kept[2][1]) / (s_uu - s_ud)
    d_down = (kept[2][1] - kept[2][0]) / (s_ud - s_dd)
    gamma = (d_up - d_down) / (0.5 * (s_uu - s_dd))
    return float(values[0]), float(delta), float(gamma)
