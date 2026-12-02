"""Twelve Data (stocks, ETFs, indices, forex, crypto), with the key of the user (`TWELVEDATA_API_KEY` in .env).

A pair is `SYMBOL/STOCK` for a stock, an ETF or an index (`AAPL/STOCK`), and the usual `EUR/USD` or `BTC/USD` for forex and crypto.
Daily bars carry the date of the exchange's day; shorter ones are asked in UTC. The free plan has limits on calls per minute and per
day that backproof does not know: it waits between calls and reports the message of the service when it refuses.
"""
import time
import urllib.parse

import pandas as pd

from backproof import env
from backproof.providers import Provider
from backproof.workspace import UsageError

HOST = "https://api.twelvedata.com/time_series"
FRAMES = {"1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min", "1h": "1h", "2h": "2h", "4h": "4h", "1d": "1day", "1w": "1week"}
SECONDS = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "2h": 7200, "4h": 14400, "1d": 86400, "1w": 604800}


class TwelveData(Provider):
    name = "twelvedata"
    needs_key = True
    note = "needs your own key; stocks, ETFs, indices, forex, crypto"

    def __init__(self, root=None, http=None, pause=7.5):
        self.root, self.http, self.pause = root, http, pause

    def _key(self):
        key = env.get(self.root, "TWELVEDATA_API_KEY") if self.root else None
        if not key:
            raise UsageError("twelvedata needs your own key: put TWELVEDATA_API_KEY=... in the .env file next to backproof.json")
        return key

    def _get(self, url):
        headers = {"Authorization": f"apikey {self._key()}"}
        if self.http:
            return self.http(url, headers)
        from backproof.providers.binance import get
        return get(url, headers)

    def timeframes(self):
        return list(FRAMES)

    def markets(self, futures=False):
        raise UsageError("twelvedata gives no list of markets here: name the symbols (AAPL/STOCK, EUR/USD, BTC/USD)")

    def candles(self, pair, timeframe, start_ms, stop_ms):
        self.check_timeframe(timeframe)
        base, _, quote = pair.partition("/")
        symbol = base if quote == "STOCK" else pair
        width = SECONDS[timeframe] * 1000
        rows, end = {}, stop_ms
        for _ in range(200):  # each answer holds at most 5000 bars, newest first: walk back
            query = {"symbol": symbol, "interval": FRAMES[timeframe], "outputsize": 5000, "order": "desc", "timezone": "UTC",
                     "start_date": pd.Timestamp(start_ms, unit="ms").strftime("%Y-%m-%dT%H:%M:%S"),
                     "end_date": pd.Timestamp(end, unit="ms").strftime("%Y-%m-%dT%H:%M:%S")}
            answer = self._get(f"{HOST}?{urllib.parse.urlencode(query)}")
            if not isinstance(answer, dict) or answer.get("status") == "error" or "values" not in answer:
                message = answer.get("message") if isinstance(answer, dict) else None
                raise UsageError(f"twelvedata {pair} {timeframe}: {str(message or answer)[:200]}")
            batch = answer["values"]
            if not batch:
                break
            for v in batch:
                opened = int(pd.Timestamp(v["datetime"]).value // 1_000_000)
                if start_ms <= opened and opened + width <= stop_ms:
                    rows[opened] = [opened, float(v["open"]), float(v["high"]), float(v["low"]), float(v["close"]), float(v.get("volume") or 0.0)]
            oldest = int(pd.Timestamp(batch[-1]["datetime"]).value // 1_000_000)
            if len(batch) < 5000 or oldest <= start_ms:
                break
            end = oldest - 1
            time.sleep(self.pause)
        return [rows[k] for k in sorted(rows)]
