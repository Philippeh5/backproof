"""Freqtrade's pairlists, computed from the stored candles (no exchange ticker), so that a backtest sees what a pairlist would have said on each day.

`pairlists` in backproof.json is a list like Freqtrade's: a first plugin that makes the list (`StaticPairList`, `VolumePairList`, `PercentChangePairList`), then filters
(`AgeFilter`, `PriceFilter`, `RangeStabilityFilter`, `VolatilityFilter`, `OffsetFilter`, `ShuffleFilter`). The candidates are the pairs you give (`--pairs` or the whitelist):
the list picks among them, so download the wide set first. At a date only candles that are closed before it are used. Backtests apply it with `--enable-dynamic-pairlist`; `paper` and
`trade` always. Plugins that need the live exchange (`SpreadFilter`, `PrecisionFilter`, `DelistFilter`, `FullTradesFilter`, `MarketCapPairList`, `PerformanceFilter`,
`RemotePairList`, `ProducerPairList`, `CrossMarketPairList`) are refused by name. Volume is `volume x close` summed over the lookback. The order of the list is not used to
rank the entries: slots are still given in the order of the pairs you gave.
"""
import random

import numpy as np
import pandas as pd

from backproof.errors import UsageError

GENERATORS = ("StaticPairList", "VolumePairList", "PercentChangePairList")
FILTERS = ("AgeFilter", "PriceFilter", "RangeStabilityFilter", "VolatilityFilter", "OffsetFilter", "ShuffleFilter")
LIVE_ONLY = ("SpreadFilter", "PrecisionFilter", "DelistFilter", "FullTradesFilter", "MarketCapPairList", "PerformanceFilter", "RemotePairList", "ProducerPairList", "CrossMarketPairList")
DAY = pd.Timedelta(days=1)


def parse(raw):
    """The checked list of plugins."""
    if raw in (None, []):
        return []
    if not isinstance(raw, list) or any(not isinstance(p, dict) or "method" not in p for p in raw):
        raise UsageError("pairlists is a list of dicts with a method, like Freqtrade's")
    names = [p["method"] for p in raw]
    for n in names:
        if n in LIVE_ONLY:
            raise UsageError(f"{n} needs the live exchange (tickers, order book or market data) and is not run: use VolumePairList, PercentChangePairList or the filters of docs/freqtrade-strategies.md")
        if n not in GENERATORS + FILTERS:
            raise UsageError(f"unknown pairlist method {n!r}")
    if names[0] not in GENERATORS or any(n in GENERATORS for n in names[1:]):
        raise UsageError("a pairlist starts with one list maker (StaticPairList, VolumePairList or PercentChangePairList), then filters")
    return [dict(p) for p in raw]


def _number(p, key, default, low=None):
    value = p.get(key, default)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not np.isfinite(value) or (low is not None and value < low):
        raise UsageError(f"{p['method']}: {key} is a number" + (f" of {low} or more" if low is not None else ""))
    return value


class Dynamic:
    """`at(date)`: the set of pairs the plugins keep at that date (cached per refresh period)."""

    def __init__(self, specs, frames, step, seed=0):
        self.specs, self.frames, self.step, self.seed = parse(specs), frames, step, seed
        self.cache = {}
        refresh = [float(s.get("refresh_period", 1800)) for s in self.specs if s["method"] in ("VolumePairList", "PercentChangePairList", "RangeStabilityFilter", "VolatilityFilter")]
        self.every = pd.Timedelta(seconds=max(min(refresh) if refresh else 0, 0))
        self.every = max(self.every, step)
        for s in self.specs:  # check the settings once, not at the first date
            self._check(s)

    def _check(self, s):
        m = s["method"]
        if m in ("VolumePairList", "PercentChangePairList"):
            _number(s, "number_assets", 0, 0)
            if m == "VolumePairList" and s.get("sort_key", "quoteVolume") != "quoteVolume":
                raise UsageError("VolumePairList: only sort_key quoteVolume is run")
        if m == "PriceFilter" and "low_price_ratio" in s:
            raise UsageError("PriceFilter: low_price_ratio needs the exchange's tick size and is not run; use min_price and max_price")
        if m == "VolatilityFilter" and self.step > DAY:
            raise UsageError("VolatilityFilter needs bars of one day or less")

    def _lookback(self, s):
        if "lookback_days" in s:
            return pd.Timedelta(days=float(s["lookback_days"]))
        if "lookback_period" in s:
            from backproof import ids
            return ids.step(s.get("lookback_timeframe", "1d")) * int(s["lookback_period"])
        return DAY

    def at(self, date):
        key = (date - self.frames_start()) // self.every if self.every else date
        if key not in self.cache:
            self.cache[key] = self._compute(date)
        return self.cache[key]

    def frames_start(self):
        if not hasattr(self, "_start"):
            self._start = min(f.index[0] for f in self.frames.values())
        return self._start

    def _closed(self, pair, date):
        f = self.frames[pair]
        return f[f.index + self.step <= date]  # only bars that were finished before `date`

    def _compute(self, date):
        pairs = list(self.frames)
        for s in self.specs:
            m = s["method"]
            if m == "StaticPairList":
                continue
            if m in ("VolumePairList", "PercentChangePairList"):
                span = self._lookback(s)
                scored = {}
                for p in pairs:
                    part = self._closed(p, date)
                    part = part[part.index >= date - span]
                    if len(part) < 1:
                        continue
                    scored[p] = float((part["volume"] * part["close"]).sum()) if m == "VolumePairList" else float(part["close"].iloc[-1] / part["open"].iloc[0] - 1)
                low, high = s.get("min_value"), s.get("max_value")
                pairs = [p for p in scored if (low is None or scored[p] >= low) and (high is None or scored[p] <= high)]
                reverse = s.get("sort_direction", "desc") == "desc"
                pairs.sort(key=lambda p: scored[p], reverse=reverse)
                n = int(s.get("number_assets", 0))
                if n:
                    pairs = pairs[:n]
            elif m == "AgeFilter":
                low, high = _number(s, "min_days_listed", 10, 0), _number(s, "max_days_listed", None, 0)
                pairs = [p for p in pairs if (date - self.frames[p].index[0]) / DAY >= low and (high is None or (date - self.frames[p].index[0]) / DAY <= high)]
            elif m == "PriceFilter":
                low, high = s.get("min_price"), s.get("max_price")
                keep = []
                for p in pairs:
                    part = self._closed(p, date)
                    if len(part) and (low is None or part["close"].iloc[-1] >= low) and (high is None or part["close"].iloc[-1] <= high):
                        keep.append(p)
                pairs = keep
            elif m == "RangeStabilityFilter":
                span, low, high = pd.Timedelta(days=float(s.get("lookback_days", 3))), _number(s, "min_rate_of_change", 0.01), s.get("max_rate_of_change")
                keep = []
                for p in pairs:
                    part = self._closed(p, date)
                    part = part[part.index >= date - span]
                    if len(part) < 2:
                        continue
                    change = (part["high"].max() - part["low"].min()) / part["low"].min()
                    if change >= low and (high is None or change <= high):
                        keep.append(p)
                pairs = keep
            elif m == "VolatilityFilter":
                days, low, high = int(s.get("lookback_days", 10)), s.get("min_volatility", 0.0), s.get("max_volatility")
                keep = []
                for p in pairs:
                    part = self._closed(p, date)
                    daily = part["close"].resample("1D").last().dropna().iloc[-(days + 1):]
                    if len(daily) < days // 2 + 2:
                        continue
                    vol = float(np.log(daily / daily.shift(1)).dropna().std() * np.sqrt(days))
                    if vol >= low and (high is None or vol <= high):
                        keep.append(p)
                pairs = keep
            elif m == "OffsetFilter":
                offset, n = int(_number(s, "offset", 0, 0)), int(_number(s, "number_assets", 0, 0))
                pairs = pairs[offset:offset + n] if n else pairs[offset:]
            elif m == "ShuffleFilter":
                rng = random.Random(s.get("seed", self.seed) + int(pd.Timestamp(date).value // 10**9 // max(int(self.every.total_seconds()), 1)))
                rng.shuffle(pairs)
        return set(pairs)
