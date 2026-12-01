"""CoinGecko, with the key of the user (`COINGECKO_API_KEY` in .env).

Only the paid `ohlc/range` endpoint gives real daily and hourly candles (plan Analyst and above). The free key gives candles whose
length depends on how far back you ask, down to four days, which are not usable for a backtest, so this source refuses it.
CoinGecko sends no volume: the column is written as 0. Its timestamp is the close of the candle; the open is one bar earlier.
A pair is `coin-id/currency`, for example `bitcoin/usd`.
"""
import time

from backproof import env
from backproof.providers import Provider
from backproof.workspace import UsageError

HOST = "https://pro-api.coingecko.com/api/v3"
LIMITS = {"1d": (86400, 180), "1h": (3600, 31)}  # seconds, days per request


class CoinGecko(Provider):
    name = "coingecko"
    needs_key = True
    note = "needs a paid key (Analyst plan or above); no volume"

    def __init__(self, root=None, http=None):
        self.root, self.http = root, http

    def _key(self):
        key = env.get(self.root, "COINGECKO_API_KEY") if self.root else None
        if not key:
            raise UsageError("coingecko needs your own key: put COINGECKO_API_KEY=... in the .env file next to backproof.json "
                             "(a paid plan: the free key gives no usable candles)")
        return key

    def _get(self, url):
        headers = {"x-cg-pro-api-key": self._key()}
        if self.http:
            return self.http(url, headers)
        from backproof.providers.binance import get
        return get(url, headers)

    def timeframes(self):
        return list(LIMITS)

    def markets(self, futures=False):
        if futures:
            raise UsageError("coingecko has no futures markets")
        coins = self._get(f"{HOST}/coins/list")
        return [{"pair": f"{c['id']}/usd", "base": c["id"], "quote": "usd", "active": True} for c in coins]

    def candles(self, pair, timeframe, start_ms, stop_ms):
        self.check_timeframe(timeframe)
        coin, _, currency = pair.partition("/")
        seconds, days = LIMITS[timeframe]
        rows, t = [], start_ms
        while t < stop_ms:
            end = min(t + days * 86400 * 1000, stop_ms)
            answer = self._get(f"{HOST}/coins/{coin}/ohlc/range?vs_currency={currency}&from={t // 1000}&to={end // 1000}&interval="
                               + {"1d": "daily", "1h": "hourly"}[timeframe])
            if not isinstance(answer, list):
                raise UsageError(f"coingecko answered something unexpected for {pair}: {str(answer)[:160]}")
            for stamp, o, h, low, c in answer:
                opened = int(stamp) - seconds * 1000  # their timestamp is the close
                if start_ms <= opened and opened + seconds * 1000 <= stop_ms:
                    rows.append([opened, o, h, low, c, 0.0])
            t = end
            time.sleep(2.1)
        return rows
