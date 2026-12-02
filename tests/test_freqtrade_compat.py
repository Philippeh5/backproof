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
    assert S.params == {"a": 4, "b": 0.2, "c": "y", "d": True, "e": 3} and 4 in S.grid["a"] and 0.2 in S.grid["b"] and "e" not in S.grid
    s = S(a=2, d=False)
    assert s.a.value == 2 and s.d.value is False and s.b.value == 0.2
    assert S().a.value == 4 and S.a.value == 4  # the class keeps its default: a search does not leak between runs


@pytest.mark.parametrize("name", ["custom_stoploss", "custom_exit", "confirm_trade_entry", "leverage", "informative_pairs", "adjust_trade_position"])
def test_what_is_not_run_is_refused_by_name(name):
    cls = type("Bad", (IStrategy,), {name: lambda self, *a, **k: None})
    with pytest.raises(ValueError, match=name):
        cls()


@pytest.mark.parametrize("setting", ["exit_profit_only", "ignore_roi_if_entry_signal", "use_custom_stoploss"])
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
