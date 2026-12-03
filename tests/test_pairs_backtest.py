"""The multi-pair backtest: every rule of docs/backtesting.md on a case whose answer is worked out by hand."""
import numpy as np
import pandas as pd
import pytest

from backproof import engine, trades
from backproof.strategy import Strategy
from backproof.trades import Settings

DAYS = pd.date_range("2024-01-01", periods=60, freq="D")
BASE = Settings(cash=1000.0, fee=0.0, slippage=0.0, max_open=1, stake=100.0, roi=[], stoploss=None, trailing=False, positive=None, offset=0.0,
                only_offset=False)


def table(rows, start="2024-01-01"):
    """rows: (open, high, low, close) of consecutive days."""
    index = pd.date_range(start, periods=len(rows), freq="D", name="date")
    frame = pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=index)
    frame["volume"] = 1.0
    return frame


def flat(price, n):
    return [(price, price, price, price)] * n


class Script(Strategy):
    """Answers a fixed list, one value per bar; it records what it saw."""

    def __init__(self, answers, **attributes):
        super().__init__()
        self.answers, self.n, self.seen = list(answers), 0, []
        for k, v in attributes.items():
            setattr(self, k, v)

    def on_bar(self, bar):
        self.seen.append(bar.date)
        value = self.answers[self.n] if self.n < len(self.answers) else 0
        self.n += 1
        return value


def go(frames, answers, rules=BASE, start=None):
    scripts = {p: Script(answers[p]) for p in frames}
    return trades.run(frames, scripts.__getitem__, rules, start)


def test_an_order_is_filled_at_the_next_open_and_a_signal_exit_at_the_next_open_too():
    f = table([(100, 100, 100, 100), (110, 110, 110, 110), (120, 120, 120, 120), (130, 130, 130, 130), (140, 140, 140, 140)])
    result = go({"A/B": f}, {"A/B": [1, 1, 0, 0, 0]})  # long decided at close 0, flat decided at close 2
    (t,) = result.trades
    assert (t.entered, t.entry, t.left, t.exit, t.reason) == (DAYS[1], 110, DAYS[3], 130, "exit_signal")
    assert t.units == pytest.approx(100 / 110) and t.profit == pytest.approx(100 / 110 * 20)
    assert result.equity.iloc[-1] == pytest.approx(1000 + 100 / 110 * 20)


def test_the_equity_starts_at_the_balance_one_bar_before():
    f = table(flat(100, 5))
    result = go({"A/B": f}, {"A/B": [0] * 5})
    assert result.equity.iloc[0] == 1000 and result.equity.index[0] == DAYS[0] - pd.Timedelta(days=1) and len(result.equity) == 6


def test_fees_and_slippage_are_charged_on_every_fill():
    rules = BASE._replace(fee=0.01, slippage=0.02)
    f = table([(100, 100, 100, 100), (100, 100, 100, 100), (110, 110, 110, 110), (110, 110, 110, 110)])
    (t,) = go({"A/B": f}, {"A/B": [1, 1, 0, 0]}, rules).trades
    entry, leave = 100 * 1.02, 110 * 0.98
    units = 100 / entry
    fees = 100 * 0.01 + units * leave * 0.01
    assert (t.entry, t.exit) == (pytest.approx(entry), pytest.approx(leave)) and t.fees == pytest.approx(fees)
    assert t.profit == pytest.approx(units * leave - 100 - fees)


def test_a_stop_is_filled_at_its_level_a_gap_at_the_open_and_a_tie_goes_to_the_stop():
    rules = BASE._replace(stoploss=-0.10, roi=[(0, 0.10)])
    inside = table([(100, 100, 100, 100), (100, 105, 95, 100), (100, 104, 89, 95), (95, 95, 95, 95)])  # low 89 reaches the stop at 90
    (t,) = go({"A/B": inside}, {"A/B": [1, 1, 1, 1]}, rules).trades[:1]
    assert (t.exit, t.reason) == (90.0, "stop_loss")
    gap = table([(100, 100, 100, 100), (100, 101, 99, 100), (85, 86, 84, 85), (85, 85, 85, 85)])
    assert go({"A/B": gap}, {"A/B": [1, 1, 1, 1]}, rules).trades[0].exit == 85  # opens beyond the stop
    both = table([(100, 100, 100, 100), (100, 111, 89, 100), (100, 100, 100, 100)])  # reaches the target 110 and the stop 90
    assert go({"A/B": both}, {"A/B": [1, 1, 1]}, rules).trades[0].reason == "stop_loss"


def test_the_target_in_force_follows_the_minutes_in_the_trade():
    rules = BASE._replace(roi=[(0, 0.20), (2 * 1440, 0.05)])
    f = table([(100, 100, 100, 100), (100, 103, 99, 100), (100, 104, 99, 100), (100, 106, 99, 100), (100, 100, 100, 100)])
    (t,) = go({"A/B": f}, {"A/B": [1, 1, 1, 1, 1]}, rules).trades[:1]
    assert (t.left, t.exit, t.reason, t.minutes) == (DAYS[3], 105.0, "roi", 2 * 1440)  # 5% needs two days in the trade; day 3 high 106


def test_the_trailing_stop_uses_only_earlier_highs():
    rules = BASE._replace(stoploss=-0.10, trailing=True)
    f = table([(100, 100, 100, 100), (100, 100, 100, 100), (100, 130, 100, 120), (120, 125, 100, 110), (110, 110, 110, 110)])
    (t,) = go({"A/B": f}, {"A/B": [1, 1, 1, 1, 1]}, rules).trades[:1]
    # on the day that makes the high of 130 the stop is still 90 (earlier highs only); the next day it is 117, and the low 100 reaches it
    assert (t.left, t.exit, t.reason) == (DAYS[3], 117.0, "trailing_stop_loss")


def test_a_trailing_stop_can_use_a_tighter_distance_once_an_offset_is_reached():
    rules = BASE._replace(stoploss=-0.10, trailing=True, positive=0.02, offset=0.05, only_offset=True)
    f = table([(100, 100, 100, 100), (100, 100, 100, 100), (100, 110, 100, 108), (108, 108, 107, 107), (107, 107, 100, 100)])
    (t,) = go({"A/B": f}, {"A/B": [1] * 5}, rules).trades[:1]
    assert t.exit == pytest.approx(110 * 0.98) and t.reason == "trailing_stop_loss" and t.left == DAYS[3]  # 2% below the earlier high 110; the low 107 reaches it
    slow = BASE._replace(stoploss=-0.10, trailing=True, positive=0.02, offset=0.50, only_offset=True)  # the offset is never reached: no trailing
    assert not go({"A/B": f}, {"A/B": [1] * 5}, slow).trades


def test_a_pair_that_is_still_wanted_enters_again_after_a_stop():
    rules = BASE._replace(stoploss=-0.10)
    f = table([(100, 100, 100, 100), (100, 100, 100, 100), (100, 100, 85, 90), (90, 90, 90, 90), (90, 91, 90, 91)])
    result = go({"A/B": f}, {"A/B": [1] * 5}, rules)
    assert [t.reason for t in result.trades] == ["stop_loss"] and result.open[0]["entered"] == DAYS[3]  # a second trade began at the next open


def test_shorts_gain_when_prices_fall_and_pay_the_exit_cost():
    rules = BASE._replace(fee=0.01)
    f = table([(100, 100, 100, 100), (100, 100, 100, 100), (80, 80, 80, 80), (80, 80, 80, 80)])
    (t,) = go({"A/B": f}, {"A/B": [-1, -1, 0, 0]}, rules).trades
    units = 100 / 100
    assert t.side == -1 and t.profit == pytest.approx(units * 20 - 1 - units * 80 * 0.01) and t.ratio > 0


def test_slots_are_limited_and_the_first_pair_wins_and_the_misses_are_counted():
    f = table(flat(100, 6))
    result = go({"A/B": f, "C/D": f}, {"A/B": [1] * 6, "C/D": [1] * 6})
    assert [o["pair"] for o in result.open] == ["A/B"] and result.skipped["no_slot"] == 5
    two = go({"A/B": f, "C/D": f}, {"A/B": [1] * 6, "C/D": [1] * 6}, BASE._replace(max_open=2))
    assert sorted(o["pair"] for o in two.open) == ["A/B", "C/D"] and two.skipped["no_slot"] == 0


def test_an_entry_the_balance_cannot_pay_is_skipped_and_counted():
    f = table(flat(100, 5))
    result = go({"A/B": f}, {"A/B": [1] * 5}, BASE._replace(cash=50.0))
    assert not result.open and result.skipped["no_cash"] == 4 and result.equity.iloc[-1] == 50


def test_unlimited_splits_the_balance_among_the_free_slots():
    f = table(flat(100, 5))
    result = go({"A/B": f, "C/D": f}, {"A/B": [1] * 5, "C/D": [1] * 5}, BASE._replace(max_open=2, stake="unlimited"))
    assert [round(o["stake"], 6) for o in result.open] == [500.0, 500.0]


def test_a_trade_still_open_at_the_end_is_valued_but_is_not_a_closed_trade():
    f = table([(100, 100, 100, 100), (100, 100, 100, 100), (100, 100, 100, 100), (110, 110, 110, 110)])
    result = go({"A/B": f}, {"A/B": [1, 1, 1, 1]})
    assert not result.trades and result.open[0]["unrealised"] == pytest.approx(10.0) and result.equity.iloc[-1] == pytest.approx(1010)
    assert trades.trade_stats(result.trades)["win_rate"] is None


def test_bars_before_the_start_only_feed_the_strategy():
    f = table(flat(100, 8))
    scripts = {"A/B": Script([1] * 8)}
    result = trades.run({"A/B": f}, scripts.__getitem__, BASE, start="2024-01-05")
    assert len(scripts["A/B"].seen) == 8 and result.equity.index[1] == pd.Timestamp("2024-01-05")
    assert result.open[0]["entered"] == pd.Timestamp("2024-01-06")  # the wish at the close before the start is not acted on


def test_the_mode_can_follow_the_single_market_engine_exactly(ws):
    """One pair, the whole balance, no exits: the two engines must agree to rounding."""
    from backproof import data, strategy
    prices = data.load(ws, "DEMO_A").iloc[:600]
    for name in ("SmaCross", "Momentum"):
        cls = strategy.get(ws, name)
        single = engine.run(prices, cls(), fee=0.001, slippage=0.0005).equity
        rules = BASE._replace(cash=10_000.0, fee=0.001, slippage=0.0005, stake="unlimited", max_open=1)
        mine = trades.run({"A/B": prices}, lambda p: cls(), rules).equity
        assert len(mine) == len(single) + 1
        np.testing.assert_allclose(mine.iloc[1:].to_numpy(), single.to_numpy(), rtol=1e-9)


def test_properties_on_random_data():
    rng = np.random.default_rng(7)
    frames = {}
    for k, name in enumerate(("A/B", "C/D", "E/F", "G/H")):
        close = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, 300)))
        opening = np.r_[close[0], close[:-1]] * np.exp(rng.normal(0, 0.01, 300))
        frames[name] = table(list(zip(opening, np.maximum(opening, close) * 1.01, np.minimum(opening, close) * 0.99, close)))
    answers = {p: list(rng.choice([-1, 0, 1], 290, p=[0.15, 0.5, 0.35])) + [0] * 10 for p in frames}
    rules = BASE._replace(fee=0.001, slippage=0.0005, max_open=2, stake=150.0, stoploss=-0.05, trailing=True, roi=[(0, 0.12), (4 * 1440, 0.03)])

    def once():
        scripts = {p: Script(answers[p]) for p in frames}
        return trades.run(frames, scripts.__getitem__, rules), scripts

    (result, scripts), (again, _) = once(), once()
    assert result.trades == again.trades and (result.equity == again.equity).all()  # deterministic
    assert not result.open and len(result.trades) > 20
    assert result.equity.iloc[-1] == pytest.approx(1000 + sum(t.profit for t in result.trades), rel=1e-10)  # money is conserved, fees included
    for date in result.equity.index[1:]:  # never more open trades than slots (a signal exit at the open frees its slot before that open's entries)
        assert sum(t.entered <= date <= t.left and not (t.left == date and t.reason == "exit_signal") for t in result.trades) <= 2
    for t in result.trades:  # no trade begins before the bar after a signal
        k = list(frames[t.pair].index).index(t.entered)
        assert k >= 1 and answers[t.pair][k - 1] * t.side > 0
    assert all(t.ratio > -1.05 and t.stake == 150.0 for t in result.trades)


def test_a_slot_freed_inside_a_bar_is_used_from_the_next_bar():
    """Where Freqtrade enters at the same bar's open, backproof waits: the stop happens after that open."""
    rules = BASE._replace(stoploss=-0.10)
    a = table([(100, 100, 100, 100), (100, 100, 100, 100), (100, 100, 80, 85), (85, 85, 85, 85), (85, 85, 85, 85)])
    b = table(flat(50, 5))
    result = go({"A/B": a, "C/D": b}, {"A/B": [1, 1, 0, 0, 0], "C/D": [0, 0, 1, 1, 1]}, rules)
    (stopped,) = [t for t in result.trades if t.pair == "A/B"]
    assert stopped.left == DAYS[2] and stopped.reason == "stop_loss"
    assert result.open[0]["pair"] == "C/D" and result.open[0]["entered"] == DAYS[3]  # not DAYS[2]


def test_more_figures_are_computed_from_the_trades_and_the_equity():
    import pandas as pd
    from backproof import trades as tr
    T = tr.Trade
    d = pd.Timestamp
    rows = [T("A/B", 1, d("2024-01-01"), d("2024-01-02"), 10, 11, 1, 100, 0, 10.0, 0.10, "exit_signal", 1440),
            T("A/B", 1, d("2024-01-03"), d("2024-01-05"), 10, 9, 1, 100, 0, -10.0, -0.10, "stop_loss", 2880),
            T("A/B", 1, d("2024-01-06"), d("2024-01-07"), 10, 12, 1, 100, 0, 20.0, 0.20, "roi", 1440),
            T("C/D", -1, d("2024-01-08"), d("2024-01-09"), 10, 9, 1, 100, 0, 5.0, 0.05, "exit_signal", 1440)]
    equity = pd.Series([100, 110, 110, 99, 99, 119, 119, 124.0, 124.0], index=pd.date_range("2024-01-01", periods=9, freq="D"))
    m = tr.more_stats(rows, equity)
    assert m["expectancy"] == pytest.approx(6.25) and m["expectancy_ratio"] == pytest.approx(0.0625)
    assert m["max_consecutive_wins"] == 2 and m["max_consecutive_losses"] == 1 and m["long_trades"] == 3 and m["short_trades"] == 1 and m["short_profit"] == 5.0
    assert m["average_win"] == pytest.approx((0.10 + 0.20 + 0.05) / 3) and m["average_loss"] == pytest.approx(-0.10)
    assert m["minutes_winners"] == pytest.approx(1440) and m["minutes_losers"] == pytest.approx(2880)
    assert m["drawdown_from"].startswith("2024-01-02") and m["drawdown_low"].startswith("2024-01-04") and m["drawdown_days"] == pytest.approx(2.0)
    assert m["longest_under_water_days"] == pytest.approx(3.0)  # last at the peak on the 3rd, back above it on the 6th
    assert m["best_day"] == pytest.approx(119 / 99 - 1) and m["worst_day"] == pytest.approx(99 / 110 - 1)
    ratio = [0.10, -0.10, 0.20, 0.05]
    import numpy as np
    assert m["sqn"] == pytest.approx(2 * np.mean(ratio) / np.std(ratio, ddof=1))
    assert tr.more_stats([], None) == {}
