"""Binance spot, from its public market data servers: no account, no key, nothing to install."""
import json
import urllib.error
import urllib.request

from backproof.providers import Provider
from backproof.workspace import UsageError

HOST = "https://data-api.binance.vision/api/v3"
BARS = ("1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w")


def get(url, headers=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "backproof", **(headers or {})}), timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise UsageError(f"download failed: HTTP {e.code} from {url.split('?')[0]}") from None
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise UsageError(f"download failed: {e}") from None


class Binance(Provider):
    name = "binance"

    def __init__(self, http=None):
        self.http = http

    def _get(self, url):
        if self.http:
            return self.http(url)
        from backproof import data  # looked up at each call, so that tests can replace it
        return data._get(url)

    def timeframes(self):
        return list(BARS)

    def markets(self, futures=False):
        if futures:
            raise UsageError("the built-in Binance source has spot markets only: for futures use `--exchange binanceusdm` (needs `pip install 'backproof[exchanges]'`)")
        found = self._get(f"{HOST}/exchangeInfo")["symbols"]
        return [{"pair": f"{s['baseAsset']}/{s['quoteAsset']}", "base": s["baseAsset"], "quote": s["quoteAsset"], "active": s["status"] == "TRADING"}
                for s in found if s.get("isSpotTradingAllowed", True)]

    def candles(self, pair, timeframe, start_ms, stop_ms):
        self.check_timeframe(timeframe)
        symbol = pair.replace("/", "").upper()
        rows, t = [], start_ms
        while t < stop_ms:
            batch = self._get(f"{HOST}/klines?symbol={symbol}&interval={timeframe}&limit=1000&startTime={t}")
            if not isinstance(batch, list):
                raise UsageError(f"unexpected answer for {pair}")
            rows += [[k[0], k[1], k[2], k[3], k[4], k[5]] for k in batch if k[6] < stop_ms]  # k[6]: close time; completed candles only
            if len(batch) < 1000:
                break
            t = batch[-1][0] + 1
        return rows
