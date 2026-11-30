"""Example strategies. They illustrate the interface; none of them is advice or a proven edge."""
from collections import deque

from backproof.strategy import Strategy


class BuyAndHold(Strategy):
    def on_bar(self, bar):
        return 1.0


class SmaCross(Strategy):
    """Long while the fast moving average of closes is above the slow one."""

    params = {"fast": 20, "slow": 100}
    grid = {"fast": [5, 10, 20, 30, 50], "slow": [60, 100, 150, 200]}

    def setup(self):
        if not 0 < self.p["fast"] < self.p["slow"]:
            raise ValueError("fast must be below slow")
        self.closes = deque(maxlen=self.p["slow"])

    def on_bar(self, bar):
        self.closes.append(bar.close)
        if len(self.closes) < self.closes.maxlen:
            return 0.0
        window = list(self.closes)
        fast = sum(window[-self.p["fast"]:]) / self.p["fast"]
        return 1.0 if fast > sum(window) / len(window) else 0.0


class Momentum(Strategy):
    """Long above the close of `lookback` days ago, optionally short below it."""

    params = {"lookback": 60, "short": 0}
    grid = {"lookback": [20, 40, 60, 90, 120]}

    def setup(self):
        self.closes = deque(maxlen=self.p["lookback"] + 1)

    def on_bar(self, bar):
        self.closes.append(bar.close)
        if len(self.closes) < self.closes.maxlen:
            return 0.0
        if self.closes[-1] > self.closes[0]:
            return 1.0
        return -1.0 if self.p["short"] else 0.0
