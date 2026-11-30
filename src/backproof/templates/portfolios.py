"""Strategies on several markets: `backproof backtest -s CrossMomentum --symbols DEMO_A DEMO_B DEMO_C`."""
from collections import deque

from backproof.multi import MultiStrategy


class CrossMomentum(MultiStrategy):
    """Holds the market that rose most over `lookback` bars, if it rose at all; re-chosen every `every` bars."""

    params = {"lookback": 60, "every": 20}
    grid = {"lookback": [20, 60, 120], "every": [5, 20]}

    def setup(self):
        self.history = {}
        self.count = 0
        self.choice = {}

    def on_bars(self, date, bars):
        for symbol, bar in bars.items():
            self.history.setdefault(symbol, deque(maxlen=self.p["lookback"] + 1)).append(bar.close)
        self.count += 1
        ready = all(len(h) == h.maxlen for h in self.history.values())
        if ready and self.count % self.p["every"] == 0:
            gains = {s: h[-1] / h[0] - 1 for s, h in self.history.items()}
            best = max(gains, key=gains.get)
            self.choice = {best: 1.0} if gains[best] > 0 else {}
        return self.choice
