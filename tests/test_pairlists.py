"""Pairlists computed from stored candles: only closed bars, refused live-only plugins, and entries limited to the listed pairs."""
import numpy as np
import pandas as pd
import pytest

from backproof import pairlists, trades
from backproof.freqtrade_compat import IStrategy
from backproof.workspace import UsageError

DAY = pd.Timedelta(days=1)


def frame(n=30, volume=1.0, price=10.0, start="2024-01-01"):
    idx = pd.date_range(start, periods=n, freq="D")
    v = np.full(n, volume, float) if np.isscalar(volume) else np.asarray(volume, float)
    p = np.full(n, price, float) if np.isscalar(price) else np.asarray(price, float)
    return pd.DataFrame({"open": p, "high": p * 1.01, "low": p * 0.99, "close": p, "volume": v}, index=idx)


def test_volume_list_keeps_the_biggest_and_follows_the_days():
    frames = {"A/B": frame(volume=[100] * 15 + [1] * 15), "C/D": frame(volume=[10] * 30), "E/F": frame(volume=[1] * 15 + [100] * 15)}
    plist = pairlists.Dynamic([{"method": "VolumePairList", "number_assets": 1, "lookback_days": 3, "refresh_period": 86400}], frames, DAY)
    assert plist.at(pd.Timestamp("2024-01-10")) == {"A/B"} and plist.at(pd.Timestamp("2024-01-28")) == {"E/F"}  # volume x close of the last 3 closed days


def test_only_closed_bars_count():
    frames = {"A/B": frame(volume=[1] * 9 + [1000] + [1] * 20), "C/D": frame(volume=[5] * 30)}  # a huge bar on the 10th
    plist = pairlists.Dynamic([{"method": "VolumePairList", "number_assets": 1, "lookback_days": 1, "refresh_period": 86400}], frames, DAY)
    assert plist.at(pd.Timestamp("2024-01-10")) == {"C/D"}  # the 10th is not closed at its own open
    assert plist.at(pd.Timestamp("2024-01-11")) == {"A/B"}


def test_filters():
    frames = {"A/B": frame(price=100.0), "C/D": frame(price=0.5), "E/F": frame(n=5, price=10.0, start="2024-01-26")}
    specs = [{"method": "StaticPairList"}, {"method": "AgeFilter", "min_days_listed": 10}, {"method": "PriceFilter", "min_price": 1.0}]
    assert pairlists.Dynamic(specs, frames, DAY).at(pd.Timestamp("2024-01-29")) == {"A/B"}  # C/D too cheap, E/F too young
    flat = {"A/B": frame(price=10.0), "C/D": frame(price=np.linspace(10, 14, 30))}
    stable = [{"method": "StaticPairList"}, {"method": "RangeStabilityFilter", "lookback_days": 5, "min_rate_of_change": 0.05}]
    assert pairlists.Dynamic(stable, flat, DAY).at(pd.Timestamp("2024-01-20")) == {"C/D"}  # the flat one did not move 5% in 5 days
    vol = [{"method": "StaticPairList"}, {"method": "VolatilityFilter", "lookback_days": 10, "min_volatility": 0.05}]
    wild = {"A/B": frame(price=10.0), "C/D": frame(price=10 * (1 + 0.1 * np.sin(np.arange(30))))}
    assert pairlists.Dynamic(vol, wild, DAY).at(pd.Timestamp("2024-01-25")) == {"C/D"}
    off = [{"method": "VolumePairList", "number_assets": 3}, {"method": "OffsetFilter", "offset": 1, "number_assets": 1}]
    three = {"A/B": frame(volume=30), "C/D": frame(volume=20), "E/F": frame(volume=10)}
    assert pairlists.Dynamic(off, three, DAY).at(pd.Timestamp("2024-01-20")) == {"C/D"}


@pytest.mark.parametrize("raw,word", [([{"method": "SpreadFilter"}], "live exchange"), ([{"method": "Nope"}], "unknown"), ([{"method": "AgeFilter"}], "list maker"),
                                     ([{"method": "StaticPairList"}, {"method": "VolumePairList"}], "list maker"), ("x", "list of dicts")])
def test_what_needs_the_live_exchange_is_refused_by_name(raw, word):
    with pytest.raises(UsageError, match=word):
        pairlists.parse(raw)
    with pytest.raises(UsageError):
        pairlists.Dynamic([{"method": "StaticPairList"}, {"method": "PriceFilter", "low_price_ratio": 0.01}], {"A/B": frame()}, DAY)


def test_entries_are_made_only_on_listed_pairs():
    class S(IStrategy):
        stoploss = -0.9

        def populate_entry_trend(self, dataframe, metadata):
            dataframe["enter_long"] = (dataframe.index % 10 == 1).astype(int)
            return dataframe
    frames = {"A/B": frame(volume=[100] * 15 + [1] * 15), "E/F": frame(volume=[1] * 15 + [100] * 15)}
    plist = pairlists.Dynamic([{"method": "VolumePairList", "number_assets": 1, "lookback_days": 2, "refresh_period": 86400}], frames, DAY)
    rules = trades.exit_rules(S(), 100.0, 2, 10_000.0, 0.0, 0.0)._replace(pairlist=plist)
    result = trades.run(frames, lambda p: S(), rules)
    entered = sorted((t.pair, t.entered.day) for t in result.trades) + sorted((o["pair"], o["entered"].day) for o in result.open)
    assert all(pair == "A/B" for pair, day in entered if day <= 15) and all(pair == "E/F" for pair, day in entered if day >= 19)
    assert result.skipped["not_listed"] > 0
