"""A strategy that cheats on purpose: `backproof validate -s Cheater` must reject it.

It prepares an indicator that looks one day into the future, the most common mistake in vectorised backtests.
"""
from backproof.strategy import Strategy


class Cheater(Strategy):
    """A deliberate cheat (reads tomorrow's close): the example that `validate` must reject for look-ahead."""

    def prepare(self, prices):
        self.tomorrow_up = (prices.close.shift(-1) > prices.close).to_dict()

    def on_bar(self, bar):
        return 1.0 if self.tomorrow_up.get(bar.date) else 0.0
