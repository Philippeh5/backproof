"""Where price candles come from. Every provider gives the same thing.

A provider returns completed candles only, as rows `[open time in ms (UTC), open, high, low, close, volume]`, oldest first, and says
what it cannot give: it refuses a bar length or a period it does not have rather than answering with something else. Nothing here
places an order or needs an account: public candles need no key.
"""
from backproof.workspace import UsageError


class Provider:
    name = ""
    needs_key = False
    note = ""  # what is different about this source, shown by `list-exchanges`

    def timeframes(self):
        raise NotImplementedError

    def markets(self, futures=False):
        """[{"pair": "BTC/USDT", "base": "BTC", "quote": "USDT", "active": True}, ...]"""
        raise NotImplementedError

    def candles(self, pair, timeframe, start_ms, stop_ms):
        """Completed candles opening in [start_ms, stop_ms)."""
        raise NotImplementedError

    def check_timeframe(self, timeframe):
        if timeframe not in self.timeframes():
            raise UsageError(f"{self.name} has no {timeframe} candles: it has {', '.join(self.timeframes())}")


BUILTIN = ("binance", "coingecko", "twelvedata")


def get(name, root=None, http=None):
    """The provider of an exchange. `binance` and `coingecko` need nothing installed; every other name goes through ccxt."""
    from backproof import ids
    ids.check_exchange(name)
    if name == "binance":
        from backproof.providers.binance import Binance
        return Binance(http)
    if name == "coingecko":
        from backproof.providers.coingecko import CoinGecko
        return CoinGecko(root, http)
    if name == "twelvedata":
        from backproof.providers.twelvedata import TwelveData
        return TwelveData(root, http)
    from backproof.providers.exchanges import Ccxt
    return Ccxt(name, root)


def names():
    """[(name, what it is)] of every exchange that can be used on this machine."""
    out = [("binance", "built in, no installation (spot)"), ("coingecko", "built in; paid key needed, no volume (see docs/data.md)"),
           ("twelvedata", "built in; your own key; stocks, ETFs, indices, forex, crypto (see docs/data.md)")]
    try:
        import ccxt
        out += [(n, "through ccxt") for n in sorted(ccxt.exchanges) if n not in ("binance",)]
    except ImportError:
        out.append(("...", "about 100 more with `pip install 'backproof[exchanges]'`"))
    return out
