"""A simple slippage model, off by default: the extra price paid by an order grows with recent volatility and with its size.

    slippage = slippage setting + impact * volatility * sqrt(order value / usual candle value), at most `CAP`

`volatility` is the standard deviation of the last `window` bar returns and the usual candle value is the average of the last
`window` candles' volume times price, both known at the close before the order is placed (never the bar it trades in).
The square root is the common "square-root law" of market impact; it is a rule of thumb, not a measurement.

It is NOT an order-book simulator. Limits, on purpose left out:
- bars hide intraday liquidity: the volume of a candle says nothing about how thin the book was at the moment of the order;
- no bid/ask spread, queue position, partial fill or latency (the `slippage` setting is the only stand-in for the spread);
- the volume of the file must be in the same unit as the order, and it is the volume of one venue: the file of another market
  or a consolidated volume gives other results;
- `impact` is a number you choose: it was not calibrated on any market, and it is shared by all of them;
- a market impact that lasts after the order (your own trades moving the price) is not modelled.
Treat it as a way to see how fast a result melts when orders are not small compared with the market, not as a forecast of costs.
"""
import numpy as np

from backproof.workspace import UsageError

CAP = 0.05  # no order is charged more than this fraction by the model, on top of the slippage setting


class Model:
    def __init__(self, impact=1.0, window=20, cap=CAP):
        if not (np.isfinite(impact) and impact >= 0):
            raise UsageError("slippage_impact is a number from 0")
        if not (isinstance(window, int) and window >= 2):
            raise UsageError("slippage_window is a whole number from 2")
        self.impact, self.window, self.cap = float(impact), window, float(cap)

    def scaled(self, multiplier):
        """The same model with its price impact multiplied (the cost stress multiplies every cost)."""
        return Model(self.impact * multiplier, self.window, self.cap * multiplier)

    def known(self, prices):
        """(volatility, usual candle value), one value per bar, using that bar and the ones before it only."""
        volume = prices.volume.to_numpy(dtype=float)
        if not np.isfinite(volume).all() or volume.max() <= 0 or np.ptp(volume) == 0:
            raise UsageError("the slippage model needs the real traded volume: this data has none (missing, zero or constant volume)")
        close = prices.close
        sigma = np.log(close).diff().rolling(self.window, min_periods=2).std().fillna(0.0).to_numpy()
        value = (close * prices.volume).rolling(self.window, min_periods=1).mean().to_numpy()
        return sigma, value

    def extra(self, sigma, value, order):
        """The model's part of the slippage, a fraction of the price (arrays or numbers)."""
        order = np.abs(order)
        share = np.divide(order, value, out=np.zeros(np.shape(order), dtype=float), where=np.asarray(value) > 0)
        return np.minimum(self.impact * sigma * np.sqrt(share), self.cap)
