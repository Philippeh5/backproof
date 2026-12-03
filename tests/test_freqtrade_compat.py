"""Strategies written the Freqtrade way: signals on a dataframe, entry only on the bar of the signal, refused callbacks, parameters."""
import numpy as np
import pandas as pd
import pytest

from backproof import trades
from backproof.freqtrade_compat import BooleanParameter, CategoricalParameter, DecimalParameter, IntParameter, IStrategy
from backproof.workspace import create

RULES = trades.exit_rules  # built per test


def frame(closes, start="2024-01-01"):
    idx = pd.date_range(start, periods=len(closes), freq="D")
    c = np.array(closes, float)
    return pd.DataFrame({"open": c, "high": c * 1.001, "low": c * 0.999, "close": c, "volume": 1.0}, index=idx)


class Signals(IStrategy):
    """Enter on the bars named in `ENTER`, leave on those of `LEAVE`."""
    ENTER, LEAVE = (), ()
    stoploss = -0.5

    def populate_entry_trend(self, dataframe, metadata):
        dataframe.loc[dataframe.index.isin(self.ENTER), "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe.loc[dataframe.index.isin(self.LEAVE), "exit_long"] = 1
        return dataframe


def run(cls, closes, **kw):
    f = frame(closes)
    rules = trades.exit_rules(cls(), 100.0, 1, 1000.0, 0.0, 0.0)
    return trades.run({"A/B": f}, lambda p: cls(), rules)


def test_entry_at_the_next_open_and_exit_on_the_signal():
    class S(Signals):
        ENTER, LEAVE = (1,), (4,)
    result = run(S, [10, 10, 11, 12, 13, 14, 15, 16])
    t = result.trades[0]
    assert t.entered == pd.Timestamp("2024-01-03") and t.entry == 11 and t.left == pd.Timestamp("2024-01-06") and t.exit == 14  # signal on bar 1 -> bar 2's open
    assert len(result.trades) == 1 and not result.open


def test_after_a_stop_the_bot_enters_again_only_on_the_next_entry_signal():
    class S(Signals):
        ENTER, LEAVE = (1, 5), ()
        stoploss = -0.1
    closes = [10, 10, 10, 8, 8, 8, 9, 9, 9, 9]
    result = run(S, closes)
    assert [t.entered for t in result.trades] + [o["entered"] for o in result.open] == [pd.Timestamp("2024-01-03"), pd.Timestamp("2024-01-07")]  # not on the day after the stop


def test_an_exit_and_an_entry_signal_on_the_same_bar_open_nothing():
    class S(Signals):
        ENTER, LEAVE = (1,), (1,)
    result = run(S, [10, 10, 11, 12, 13])
    assert not result.trades and not result.open


def test_startup_candles_are_skipped():
    class S(Signals):
        ENTER = (1,)
        startup_candle_count = 3
    result = run(S, [10, 10, 11, 12, 13])
    assert not result.trades and not result.open


def test_shorts_only_when_can_short():
    class S(Signals):
        can_short = True

        def populate_entry_trend(self, dataframe, metadata):
            dataframe.loc[dataframe.index == 1, "enter_short"] = 1
            return dataframe
    assert run(S, [10, 10, 9, 8, 7]).open[0]["side"] == -1

    class T(S):
        can_short = False
    assert not run(T, [10, 10, 9, 8, 7]).open


def test_parameters_become_strategy_parameters_with_a_grid_and_a_value():
    class S(IStrategy):
        a = IntParameter(1, 9, default=4, space="buy")
        b = DecimalParameter(0.1, 0.5, default=0.2, decimals=2, space="sell")
        c = CategoricalParameter(["x", "y"], default="y", space="buy")
        d = BooleanParameter(default=True, space="buy")
        e = IntParameter(1, 5, default=3, space="protection")

        def populate_entry_trend(self, dataframe, metadata):
            dataframe["enter_long"] = (dataframe.index == self.a.value).astype(int)
            return dataframe
    assert S.params == {"a": 4, "b": 0.2, "c": "y", "d": True, "e": 3} and 4 in S.grid["a"] and 0.2 in S.grid["b"] and S.param_spaces == {"a": "buy", "b": "sell", "c": "buy", "d": "buy", "e": "protection"}
    s = S(a=2, d=False)
    assert s.a.value == 2 and s.d.value is False and s.b.value == 0.2
    assert S().a.value == 4 and S.a.value == 4  # the class keeps its default: a search does not leak between runs


@pytest.mark.parametrize("name", ["custom_exit_price", "leverage", "custom_roi", "bot_start", "check_entry_timeout", "adjust_order_price"])
def test_what_is_not_run_is_refused_by_name(name):
    cls = type("Bad", (IStrategy,), {name: lambda self, *a, **k: None})
    with pytest.raises(ValueError, match=name):
        cls()


@pytest.mark.parametrize("setting", ["exit_profit_only", "ignore_roi_if_entry_signal"])
def test_settings_that_are_not_run_are_refused(setting):
    with pytest.raises(ValueError, match=setting):
        type("Bad", (IStrategy,), {setting: True})()


def test_a_strategy_that_peeks_at_the_future_is_caught_by_the_look_ahead_check():
    class Peek(IStrategy):
        def populate_entry_trend(self, dataframe, metadata):
            dataframe["enter_long"] = (dataframe["close"].shift(-1) > dataframe["close"]).astype(int)
            return dataframe

        def populate_exit_trend(self, dataframe, metadata):
            dataframe["exit_long"] = (dataframe["close"].shift(-1) < dataframe["close"]).astype(int)
            return dataframe
    rng = np.random.default_rng(1)
    f = frame(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 400))))
    config = {"seed": 0, "cash": 1000.0, "fee": 0.0, "slippage": 0.0}
    from backproof.workspace import DEFAULTS
    found = trades.causality_all(lambda: Peek(), {"A/B": f}, {**DEFAULTS, **config})
    assert found["status"] == "fail"


def test_a_file_that_imports_freqtrade_loads_unchanged_and_runs(tmp_path):
    create(tmp_path)
    (tmp_path / "strategies" / "FtSample.py").write_text('''from pandas import DataFrame
from freqtrade.strategy import IStrategy, IntParameter


class FtSample(IStrategy):
    """Buys a dip below the 3-bar mean."""
    timeframe = "1d"
    minimal_roi = {"0": 0.2}
    stoploss = -0.1
    startup_candle_count = 5
    drop = IntParameter(1, 5, default=2, space="buy")

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["mean3"] = dataframe["close"].rolling(3).mean()
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["close"] < dataframe["mean3"] * (1 - self.drop.value / 100), "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[dataframe["close"] > dataframe["mean3"] * 1.01, "exit_long"] = 1
        return dataframe
''')
    from test_cli import run as cli
    import shutil
    shutil.copy(tmp_path / "data" / "DEMO_A.csv", tmp_path / "data" / "BTCUSDT.csv")
    code, out = cli(tmp_path, "list-strategies", "--json")
    assert code == 0 and any(s["name"] == "FtSample" and s["params"] == {"drop": 2} for s in __import__("json").loads(out)["strategies"])
    code, out = cli(tmp_path, "backtest", "-s", "FtSample", "--pairs", "BTC/USDT", "--json")
    assert code == 0 and __import__("json").loads(out)["closed_trades"] > 10


def test_indicators_follow_the_definitions_of_talib():
    from backproof import indicators as ta
    close = pd.Series([44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00, 46.03, 46.41, 46.22, 45.64])
    assert np.isnan(ta.SMA(close, 3)[1]) and ta.SMA(close, 3)[2] == pytest.approx((44.34 + 44.09 + 44.15) / 3)
    ema = ta.EMA(close, 3)
    assert np.isnan(ema[1]) and ema[2] == pytest.approx((44.34 + 44.09 + 44.15) / 3) and ema[3] == pytest.approx(43.61 * 0.5 + ema[2] * 0.5)
    rsi = ta.RSI(close, 14)  # the textbook example: 70.53 at the first full window
    assert np.isnan(rsi[13]) and rsi[14] == pytest.approx(70.46, abs=0.1) and 0 < rsi[19] < 100
    flat = ta.RSI(pd.Series([5.0] * 30), 14)
    assert flat.iloc[20] == 100.0 or np.isnan(flat.iloc[20])
    bands = ta.BBANDS(close, 5, 2, 2)
    w = close[:5]
    assert bands["middleband"][4] == pytest.approx(w.mean()) and bands["upperband"][4] == pytest.approx(w.mean() + 2 * w.std(ddof=0))
    frame_ = pd.DataFrame({"high": close + 1, "low": close - 1, "close": close})
    atr = ta.ATR(frame_, 3)
    assert np.isnan(atr[2]) and atr[3] == pytest.approx(np.mean([2.0, 2.0, max(2.0, abs(43.61 + 1 - 44.15), abs(43.61 - 1 - 44.15))]), abs=0.5)
    macd = ta.MACD(pd.Series(np.linspace(1, 100, 80)))
    assert set(macd.columns) == {"macd", "macdsignal", "macdhist"} and macd["macd"].iloc[-1] > 0


def test_a_strategy_that_imports_talib_loads_when_it_is_not_installed(tmp_path):
    create(tmp_path)
    (tmp_path / "strategies" / "UsesTa.py").write_text('''import talib.abstract as ta
from freqtrade.strategy import IStrategy


class UsesTa(IStrategy):
    """RSI below 40 buys, above 60 sells."""
    timeframe = "1d"
    stoploss = -0.2

    def populate_indicators(self, dataframe, metadata):
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe.loc[dataframe["rsi"] < 40, "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe.loc[dataframe["rsi"] > 60, "exit_long"] = 1
        return dataframe
''')
    import shutil
    from test_cli import run as cli
    shutil.copy(tmp_path / "data" / "DEMO_A.csv", tmp_path / "data" / "BTCUSDT.csv")
    code, out = cli(tmp_path, "backtest", "-s", "UsesTa", "--pairs", "BTC/USDT", "--json")
    assert code == 0 and __import__("json").loads(out)["closed_trades"] > 5


# ---- callbacks, tags, the pair in metadata ----
def hl_frame(rows):
    """rows: (open, high, low, close)"""
    idx = pd.date_range("2024-01-01", periods=len(rows), freq="D")
    a = np.array(rows, float)
    return pd.DataFrame({"open": a[:, 0], "high": a[:, 1], "low": a[:, 2], "close": a[:, 3], "volume": 1.0}, index=idx)


def run_rows(cls, rows):
    rules = trades.exit_rules(cls(), 100.0, 1, 1000.0, 0.0, 0.0)
    return trades.run({"A/B": hl_frame(rows)}, lambda p: cls(), rules)


def test_custom_stoploss_tightens_inside_the_bar_and_never_loosens():
    class S(Signals):
        ENTER = (0,)
        stoploss = -0.5
        use_custom_stoploss = True
        asked = []

        def custom_stoploss(self, pair, trade, current_time, current_rate, current_profit, after_fill, **kwargs):
            S.asked.append((pair, round(current_rate, 4), round(current_profit, 4), trade.pair, trade.open_rate))
            return -0.05 if current_profit > 0.1 else -0.2  # 5% below the rate once up 10%, else 20%
    rows = [(10, 10, 10, 10), (10, 10, 10, 10), (12, 12.4, 11.9, 12.2), (12.2, 12.3, 11.0, 11.2), (11, 11, 11, 11)]
    result = run_rows(S, rows)
    # bar 1: entry at 10; bar 2 opens at 12 (+20%): stop 12*0.95 = 11.4 and it holds (low 11.9); bar 3 opens 12.2: stop 11.59, low 11.0 hits it
    t = result.trades[0]
    assert t.reason == "trailing_stop_loss" and t.exit == pytest.approx(11.59) and t.left == pd.Timestamp("2024-01-04")
    assert S.asked[0][0] == "A/B" and S.asked[0][1] == 10.0


def test_a_custom_stop_never_moves_down():
    class S(Signals):
        ENTER = (0,)
        stoploss = None
        use_custom_stoploss = True
        calls = 0

        def custom_stoploss(self, pair, trade, current_time, current_rate, current_profit, after_fill, **kwargs):
            S.calls += 1
            return -0.05 if S.calls == 1 else -0.50  # asks for a far wider stop later: ignored
    rows = [(10, 10, 10, 10), (10, 10, 10, 10), (10, 10, 10, 10), (10, 10, 9.0, 9.2), (9, 9, 9, 9)]
    t = run_rows(S, rows).trades[0]
    assert t.exit == pytest.approx(9.5) and t.reason == "stop_loss"


def test_custom_exit_leaves_at_the_next_open_with_the_reason_given():
    class S(Signals):
        ENTER = (0,)

        def custom_exit(self, pair, trade, current_time, current_rate, current_profit, **kwargs):
            return "target_reached" if current_profit >= 0.1 else None
    rows = [(10, 10, 10, 10), (10, 10, 10, 10), (10, 11.2, 10, 11.1), (11.3, 11.4, 11.2, 11.3), (11.5, 11.5, 11.5, 11.5)]
    t = run_rows(S, rows).trades[0]
    assert t.reason == "target_reached" and t.exit == 11.3 and t.left == pd.Timestamp("2024-01-04")  # seen at the close of bar 2, left at the open of bar 3


def test_tags_are_carried_to_the_trade_and_the_pair_is_in_the_metadata():
    seen = []

    class S(IStrategy):
        stoploss = -0.5

        def populate_indicators(self, dataframe, metadata):
            seen.append(metadata["pair"])
            return dataframe

        def populate_entry_trend(self, dataframe, metadata):
            dataframe.loc[dataframe.index == 1, ["enter_long", "enter_tag"]] = [1, "dip"]
            return dataframe

        def populate_exit_trend(self, dataframe, metadata):
            dataframe.loc[dataframe.index == 3, ["exit_long", "exit_tag"]] = [1, "rsi_high"]
            return dataframe
    result = run_rows(S, [(10, 10, 10, 10)] * 6)
    t = result.trades[0]
    assert (t.enter_tag, t.exit_tag, t.reason) == ("dip", "rsi_high", "exit_signal") and seen == ["A/B"]
    assert trades.by_tag(result.trades)[0]["enter_tag"] == "dip"


def test_use_custom_stoploss_without_the_method_is_refused():
    with pytest.raises(ValueError, match="custom_stoploss method"):
        type("Bad", (IStrategy,), {"use_custom_stoploss": True})()


# ---- informative pairs ----
def test_merge_informative_pair_shows_only_finished_candles():
    from backproof.freqtrade_compat import merge_informative_pair
    main = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=8, freq="h"), "close": range(8)})
    slow = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=2, freq="4h"), "close": [100.0, 200.0]})
    out = merge_informative_pair(main, slow, "1h", "4h")
    got = dict(zip(out["date"].dt.hour, out["close_4h"]))
    assert np.isnan(got[0]) and np.isnan(got[3])  # the first 4h candle is not finished before 04:00
    assert got[4] == 100.0 and got[7] == 100.0 and "date_4h" in out.columns  # visible from the hour it closed, until the next one closes
    assert got[4] == 100.0 and len(out) == 8
    exact = merge_informative_pair(main, slow, "1h", "4h", ffill=False)
    assert exact["close_4h"].notna().sum() == 1  # only the row of the closing hour


def test_informative_decorator_and_dp_give_a_causal_second_timeframe(tmp_path):
    import shutil
    from test_cli import run as cli
    create(tmp_path)
    idx = pd.date_range("2024-01-01", periods=24 * 40, freq="h", name="date")
    rng = np.random.default_rng(5)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.003, len(idx))))
    opening = np.r_[close[0], close[:-1]]
    one = pd.DataFrame({"open": opening, "high": np.maximum(opening, close) * 1.002, "low": np.minimum(opening, close) * 0.998, "close": close, "volume": 1.0}, index=idx)
    day = one.resample("1D").agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    for name, frame_ in (("BTCUSDT-1h", one), ("BTCUSDT", day)):
        frame_.to_csv(tmp_path / "data" / f"{name}.csv")
    (tmp_path / "strategies" / "Multi.py").write_text('''from freqtrade.strategy import IStrategy, informative


class Multi(IStrategy):
    timeframe = "1h"
    stoploss = -0.3

    @informative("1d")
    def populate_indicators_1d(self, dataframe, metadata):
        dataframe["up"] = (dataframe["close"] > dataframe["open"]).astype(int)
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe.loc[(dataframe["up_1d"] == 1) & (dataframe["close"] > dataframe["open"]), "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe.loc[dataframe["up_1d"] == 0, "exit_long"] = 1
        return dataframe
''')
    code, out = cli(tmp_path, "backtest", "-s", "Multi", "--pairs", "BTC/USDT", "--json")
    assert code == 0, out
    assert __import__("json").loads(out)["closed_trades"] > 3
    code, out = cli(tmp_path, "validate", "-s", "Multi", "--pairs", "BTC/USDT", "--json")
    assert __import__("json").loads(out)["checks"][0]["status"] == "pass"  # the look-ahead check passes: only finished daily candles are used


# ---- adjusting a position ----
def test_adding_to_a_position_averages_the_entry_and_a_cut_closes_a_part():
    class S(Signals):
        ENTER = (0,)
        stoploss = -0.9
        position_adjustment_enable = True
        max_entry_position_adjustment = 1
        asked = 0

        def adjust_trade_position(self, trade, current_time, current_rate, current_profit, min_stake, max_stake, current_entry_rate, current_exit_rate,
                                  current_entry_profit, current_exit_profit, **kwargs):
            S.asked += 1
            if trade.nr_of_successful_entries == 1 and current_rate <= 8.0:
                return 100.0  # buy 100 more at the next open
            if trade.nr_of_successful_entries == 2 and trade.nr_of_successful_exits == 0 and current_rate >= 12.0:
                return -120.0  # sell 120 of stake currency worth at the next open
            return None
    rows = [(10, 10, 10, 10), (10, 10, 10, 10), (8, 8, 8, 8), (8, 8, 8, 8), (12, 12, 12, 12), (12, 12, 12, 12), (12, 12, 12, 12)]
    result = run_rows(S, rows)
    # bought 100 at 10 (10 units); at the close of bar 2 (8) it adds 100 at the open of bar 3 (8): 12.5 units, 22.5 in all, average 200/22.5
    assert result.open and result.open[0]["stake"] == pytest.approx(200 * (1 - 120 / (22.5 * 12.0)))  # then 120 worth leaves at the open of bar 5
    cut = [t for t in result.trades if t.reason == "partial_exit"][0]
    assert cut.units == pytest.approx(10.0) and cut.exit == 12.0 and cut.profit == pytest.approx(10 * 12 - 200 / 22.5 * 10)  # 120 - 88.89
    assert S.asked >= 3


def test_the_cap_on_adjustments_and_a_missing_flag():
    class S(Signals):
        ENTER = (0,)
        position_adjustment_enable = True
        max_entry_position_adjustment = 1

        def adjust_trade_position(self, trade, current_time, current_rate, current_profit, min_stake, max_stake, current_entry_rate, current_exit_rate,
                                  current_entry_profit, current_exit_profit, **kwargs):
            return 50.0
    result = run_rows(S, [(10, 10, 10, 10)] * 6)
    assert result.open[0]["stake"] == pytest.approx(150.0)  # one entry and one adjustment, not five

    class Off(S):
        position_adjustment_enable = False
    assert run_rows(Off, [(10, 10, 10, 10)] * 6).open[0]["stake"] == pytest.approx(100.0)  # the method is ignored without the flag, as in Freqtrade


def test_confirm_entry_confirm_exit_and_custom_stake():
    seen = []

    class S(Signals):
        ENTER, LEAVE = (0, 4), (2,)
        stoploss = -0.5
        refuse = True

        def custom_stake_amount(self, pair, current_time, current_rate, proposed_stake, min_stake, max_stake, leverage, entry_tag, side, **kwargs):
            return proposed_stake / 2 if current_time == pd.Timestamp("2024-01-02") else None

        def confirm_trade_entry(self, pair, order_type, amount, rate, time_in_force, current_time, entry_tag, side, **kwargs):
            seen.append(("entry", pair, order_type, side, round(amount, 4), rate))
            return current_time != pd.Timestamp("2024-01-06")  # the second entry (open of the 6th) is refused

        def confirm_trade_exit(self, pair, trade, order_type, amount, rate, time_in_force, exit_reason, current_time, **kwargs):
            seen.append(("exit", exit_reason, current_time.day))
            return not (S.refuse and current_time == pd.Timestamp("2024-01-04"))  # the first asked exit is refused, the next day's is accepted
    S.refuse = True
    result = run_rows(S, [(10, 10, 10, 10)] * 8)
    assert seen[0] == ("entry", "A/B", "market", "long", 5.0, 10.0)  # half of the 100 stake
    assert [t.left.day for t in result.trades] == [5] and result.trades[0].stake == pytest.approx(50.0)  # exit refused on the 4th, done on the 5th
    assert result.skipped["refused"] >= 2 and not result.open
    assert ("exit", "exit_signal", 4) in seen and ("exit", "exit_signal", 5) in seen


def test_a_stop_cannot_be_refused():
    class S(Signals):
        ENTER = (0,)
        stoploss = -0.1

        def confirm_trade_exit(self, pair, trade, order_type, amount, rate, time_in_force, exit_reason, current_time, **kwargs):
            return False
    result = run_rows(S, [(10, 10, 10, 10), (10, 10, 10, 10), (8, 8, 8, 8), (8, 8, 8, 8)])
    assert result.trades and result.trades[0].reason == "stop_loss"


def test_a_custom_entry_price_is_a_limit_order_filled_only_if_the_bar_reaches_it():
    prices = []

    class S(Signals):
        ENTER, LEAVE = (0, 4), (2,)
        stoploss = -0.9

        def custom_entry_price(self, pair, trade, current_time, proposed_rate, entry_tag, side, **kwargs):
            prices.append((trade, proposed_rate, side))
            return proposed_rate * 0.95  # 5% under the open
    rows = [(10, 10, 10, 10), (10, 10.2, 9.0, 9.8),    # bar 1: the entry order of bar 0's signal: open 10, low 9.0 reaches 9.5: filled at 9.5, no slippage
            (10, 10, 10, 10), (10, 10, 10, 10), (10, 10.1, 9.9, 10),   # signal on bar 4 would enter on bar 5
            (10, 10.1, 9.8, 10), (10, 10, 10, 10)]       # bar 5: low 9.8 does not reach 9.5: not filled
    result = run_rows(S, rows)
    assert len(result.trades) == 1 and result.trades[0].entry == pytest.approx(9.5) and result.trades[0].entered == pd.Timestamp("2024-01-02") and not result.open
    assert result.skipped["unfilled"] == 1 and prices[0] == (None, 10.0, "long")

    class Above(S):
        def custom_entry_price(self, pair, trade, current_time, proposed_rate, entry_tag, side, **kwargs):
            return proposed_rate * 1.05  # a limit above the open fills at the open
    assert run_rows(Above, rows).trades[0].entry == 10.0


def test_callbacks_are_called_by_keyword_like_freqtrade_so_a_short_signature_with_kwargs_works():
    seen = []

    class S(Signals):
        ENTER = (0,)
        stoploss = -0.5
        use_custom_stoploss = True
        position_adjustment_enable = True

        def custom_stoploss(self, pair, current_profit, **kwargs):
            seen.append(("stop", sorted(kwargs)))
            return None

        def custom_exit(self, pair, trade, **kwargs):
            seen.append(("exit", pair))

        def confirm_trade_entry(self, pair, rate, **kwargs):
            return True

        def custom_stake_amount(self, pair, proposed_stake, **kwargs):
            return proposed_stake

        def adjust_trade_position(self, trade, current_rate, **kwargs):
            return None
    run_rows(S, [(10, 10, 10, 10)] * 5)
    assert any(k == "stop" for k, _ in seen) and ("exit", "A/B") in seen
