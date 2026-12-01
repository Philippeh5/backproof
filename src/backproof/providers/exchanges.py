"""Every other exchange, through the ccxt library (MIT licence): `pip install 'backproof[exchanges]'`. Public candles need no key."""
import time

from backproof.providers import Provider
from backproof.workspace import UsageError


class Ccxt(Provider):
    def __init__(self, name, root=None):
        try:
            import ccxt
        except ImportError:
            raise UsageError(f"{name} needs the ccxt library: pip install 'backproof[exchanges]'") from None
        if name not in ccxt.exchanges:
            raise UsageError(f"unknown exchange {name!r}: `backproof list-exchanges`")
        self.name, self.root = name, root
        self.api = getattr(ccxt, name)({"enableRateLimit": True})  # no key is given: public data only
        self._markets = None

    def _load(self):
        if self._markets is None:
            try:
                self._markets = self.api.load_markets()
            except Exception as e:  # network, geographic block, maintenance
                raise UsageError(f"{self.name}: cannot read the markets ({type(e).__name__}: {str(e)[:160]}); the exchange may block this country") from None
        return self._markets

    def timeframes(self):
        if not self.api.has.get("fetchOHLCV"):
            raise UsageError(f"{self.name} gives no candles through ccxt")
        return list(self.api.timeframes or {})

    def markets(self, futures=False):
        out = []
        for m in self._load().values():
            if futures != bool(m.get("swap") and m.get("linear")) or (not futures and not m.get("spot")):
                continue
            out.append({"pair": m["symbol"], "base": m["base"], "quote": m["quote"], "active": m.get("active") is not False})
        return out

    def candles(self, pair, timeframe, start_ms, stop_ms):
        self.check_timeframe(timeframe)
        self._load()
        if pair not in self.api.markets:
            raise UsageError(f"{self.name} has no market {pair}: `backproof list-pairs --exchange {self.name}`")
        width = self.api.parse_timeframe(timeframe) * 1000
        rows, t = [], start_ms
        while t < stop_ms:
            try:
                batch = self.api.fetch_ohlcv(pair, timeframe, since=int(t), limit=1000)
            except Exception as e:
                raise UsageError(f"{self.name} {pair} {timeframe}: {type(e).__name__}: {str(e)[:160]}") from None
            batch = [b for b in batch if b[0] >= t]
            if not batch:
                break
            rows += [b[:6] for b in batch if b[0] + width <= stop_ms]
            if batch[-1][0] + width >= stop_ms or len(batch) < 2:
                break
            t = batch[-1][0] + width
            time.sleep(0)  # the library paces the requests itself
        return rows
