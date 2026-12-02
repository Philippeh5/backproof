"""Freqtrade's protections: what each locks, for how long, and that nothing happens without them."""
import numpy as np
import pandas as pd
import pytest

from backproof import protections, trades
from backproof.freqtrade_compat import IStrategy
from backproof.workspace import UsageError

DAY = pd.Timedelta(days=1)


def frame(closes, start="2024-01-01"):
    idx = pd.date_range(start, periods=len(closes), freq="D")
    c = np.array(closes, float)
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1.0}, index=idx)


def make(enter, rules_list):
    class S(IStrategy):
        stoploss = -0.1

        @property
        def protections(self):
            return rules_list

        def populate_entry_trend(self, dataframe, metadata):
            dataframe.loc[dataframe.index.isin(enter), "enter_long"] = 1
            return dataframe
    return S


def run(enter, rules_list, frames, protect=True, slots=2):
    cls = make(enter, rules_list)
    rules = trades.exit_rules(cls(), 100.0, slots, 10_000.0, 0.0, 0.0, protect=protect, step=DAY)
    return trades.run(frames, lambda p: cls(), rules)


CRASH = [100, 100, 100, 80, 80, 80, 80, 80, 80, 80]  # a stop at the open of bar 3


def entries(result):
    return sorted(t.entered.day for t in result.trades) + sorted(o["entered"].day for o in result.open)


def test_cooldown_blocks_the_pair_for_the_candles_asked():
    cooldown = [{"method": "CooldownPeriod", "stop_duration_candles": 2}]
    both = {"A/B": frame(CRASH)}
    assert entries(run((1, 3, 5), cooldown, both)) == [3, 7]  # stopped on the 4th (bar 3); the entry of bar 4 is blocked until the 6th: the signal of bar 5 enters on the 7th
    assert entries(run((1, 3, 5), cooldown, both, protect=False)) == [3, 5]  # no lock: the entry of the 5th is held (the signal of bar 5 finds it open)


def test_stoploss_guard_locks_every_pair_unless_it_is_per_pair():
    a, b = frame(CRASH), frame([100] * 10)
    guard = [{"method": "StoplossGuard", "lookback_period_candles": 5, "stop_duration_candles": 3, "trade_limit": 1}]
    allp = run((1, 3, 4), guard, {"A/B": a, "C/D": b})
    assert [(t.pair, t.entered.day) for t in allp.trades] == [("A/B", 3)] and sorted((o["pair"], o["entered"].day) for o in allp.open) == [("C/D", 3)]  # C/D could not enter again
    # with the signal of bar 3 and 4 arriving on both pairs while locked (bars 4 and 5 are inside the 3 candles after the stop on the 4th)
    per_pair = [{**guard[0], "only_per_pair": True}]
    only = run((1, 3, 4), per_pair, {"A/B": a, "C/D": b})
    assert sorted((o["pair"], o["entered"].day) for o in only.open) == [("C/D", 3)]


def test_max_drawdown_locks_everything_after_the_losses_it_counts():
    rule = [{"method": "MaxDrawdown", "lookback_period_candles": 10, "trade_limit": 1, "stop_duration_candles": 4, "max_allowed_drawdown": 0.05, "calculation_mode": "equity"}]
    got = run((1, 3, 4), rule, {"A/B": frame(CRASH)})
    assert entries(got) == [3]  # the 20% loss at the stop locks all pairs for 4 candles: bars 4 and 5 cannot enter


def test_low_profit_pairs_locks_the_pair_below_the_required_profit():
    rule = [{"method": "LowProfitPairs", "lookback_period_candles": 10, "trade_limit": 1, "stop_duration_candles": 3, "required_profit": 0.0}]
    got = run((1, 3, 4, 7), rule, {"A/B": frame(CRASH)})
    assert entries(got) == [3, 9]  # nothing while locked (bars 4 to 6); free again from the 7th (the signal of bar 7 enters on the 9th)


def test_nothing_changes_without_the_flag():
    cooldown = [{"method": "CooldownPeriod", "stop_duration_candles": 2}]
    assert entries(run((1, 3), cooldown, {"A/B": frame(CRASH)}, protect=False)) == [3, 5]


@pytest.mark.parametrize("raw,word", [
    ([{"method": "CooldownPeriod"}], "stop_duration"),
    ([{"method": "CooldownPeriod", "stop_duration": 5, "stop_duration_candles": 2}], "not both"),
    ([{"method": "Nope"}], "method"),
    ([{"method": "StoplossGuard", "stop_duration": 5}], "lookback_period"),
    ([{"method": "StoplossGuard", "stop_duration": 5, "lookback_period": 5, "only_per_side": True}], "only_per_side"),
    ([{"method": "MaxDrawdown", "stop_duration": 5, "lookback_period": 5}], "max_allowed_drawdown"),
    ([{"method": "CooldownPeriod", "stop_duration": 5, "colour": 1}], "unknown setting"),
    ([{"method": "CooldownPeriod", "stop_duration": 5, "unlock_at": "10:00"}], "unlock_at"),
])
def test_a_protection_that_is_not_understood_is_refused(raw, word):
    with pytest.raises(UsageError, match=word):
        protections.parse(raw, DAY)
