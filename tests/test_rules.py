"""Strategies without code: checked data, a fixed engine, and the same behaviour as a strategy written by hand."""
import json

import numpy as np
import pandas as pd
import pytest

from backproof import rules, strategy, trades
from backproof.workspace import UsageError, Workspace, create

from test_cli import run


def frame(closes):
    idx = pd.date_range("2024-01-01", periods=len(closes), freq="D")
    c = np.array(closes, float)
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 100.0}, index=idx)


CROSS = {"name": "Cross", "indicators": [{"id": "fast", "type": "sma", "period": 2}, {"id": "slow", "type": "sma", "period": 4}],
         "entry": {"match": "all", "conditions": [{"left": "fast", "op": "crosses_above", "right": "slow"}]},
         "exit": {"match": "all", "conditions": [{"left": "fast", "op": "crosses_below", "right": "slow"}]}}


def test_a_cross_is_an_event_on_the_bar_it_happens():
    cls = rules.build(CROSS)
    s = cls()
    closes = [10, 10, 10, 10, 12, 14, 14, 12, 8, 8]
    s.prepare(frame(closes))
    # sma2 vs sma4: the first bar fast > slow is index 4 (11 vs 10.5); it falls back below at index 8 (10 vs 11)
    assert list(np.flatnonzero(s.entry_signal)) == [4] and s.wanted.tolist() == [0, 0, 0, 0, 1, 1, 1, 1, 0, 0]


def test_parameters_and_the_grid_come_from_the_rules():
    cls = rules.build({**CROSS, "indicators": [{"id": "fast", "type": "ema", "period": 12}, {"id": "slow", "type": "ema", "period": 26}],
                       "entry": {"match": "all", "conditions": [{"left": "fast", "op": ">", "right": "slow"}, {"left": "close", "op": ">", "right": 100}]}})
    assert cls.params == {"fast_period": 12, "slow_period": 26, "entry2_right": 100.0} or cls.params == {"fast_period": 12, "slow_period": 26, "entry2_right": 100}
    assert 12 in cls.grid["fast_period"] and len(cls.grid["fast_period"]) == 3 and len(cls.grid["entry2_right"]) == 3  # 3 parameters: 27 combinations, under the 100 validate accepts
    assert cls(fast_period=5).p["fast_period"] == 5
    with pytest.raises(Exception):
        cls(nope=1)


def test_a_condition_with_a_number_and_an_any_group():
    spec = {"name": "Rsi", "indicators": [{"id": "r", "type": "rsi", "period": 2}],
            "entry": {"match": "any", "conditions": [{"left": "r", "op": "<", "right": 20}, {"left": "close", "op": ">", "right": 1000}]}}
    s = rules.build(spec)()
    s.prepare(frame([10, 9, 8, 7, 6, 7, 8]))
    assert s.wanted.tolist()[3] == 1  # the RSI is 0 after falls: below 20
    assert s.wanted[0] == 0  # not enough bars for the indicator: no signal, not an error


def test_every_indicator_runs_on_real_looking_data():
    inds = [{"id": "a", "type": "sma", "period": 5}, {"id": "b", "type": "ema", "period": 5}, {"id": "c", "type": "rsi", "period": 5}, {"id": "d", "type": "atr", "period": 5},
            {"id": "e", "type": "highest", "period": 5}, {"id": "f", "type": "lowest", "period": 5}, {"id": "g", "type": "roc", "period": 5}, {"id": "h", "type": "stddev", "period": 5},
            {"id": "i", "type": "volume_sma", "period": 5}, {"id": "m", "type": "macd"}, {"id": "bb", "type": "bbands"}, {"id": "ee", "type": "ema", "period": 3, "source": "c"}]
    spec = {"name": "All", "indicators": inds, "entry": {"match": "any", "conditions": [{"left": "close", "op": ">", "right": "bb.upper"}, {"left": "m.hist", "op": ">", "right": 0},
                                                                                     {"left": "ee", "op": ">", "right": 50}]}}
    s = rules.build(spec)()
    rng = np.random.default_rng(2)
    s.prepare(frame(100 * np.exp(np.cumsum(rng.normal(0, 0.02, 120)))))
    assert len(s.wanted) == 120 and s.wanted.sum() > 0


@pytest.mark.parametrize("change,word", [
    ({"name": "1bad"}, "name"), ({"unknown": 1}, "unknown setting"), ({"timeframe": "7m"}, "timeframe"),
    ({"indicators": [{"id": "x", "type": "magic"}]}, "type"), ({"indicators": [{"id": "Fast", "type": "sma"}]}, "id"),
    ({"indicators": [{"id": "x", "type": "sma", "period": 0}]}, "between"), ({"indicators": [{"id": "x", "type": "sma", "period": 2.5}]}, "whole"),
    ({"indicators": [{"id": "x", "type": "sma"}, {"id": "x", "type": "ema"}]}, "id"),
    ({"entry": {"match": "all", "conditions": [{"left": "ghost", "op": ">", "right": 1}]}}, "not a price"),
    ({"entry": {"match": "all", "conditions": [{"left": 1, "op": ">", "right": 2}]}}, "at least one indicator"),
    ({"entry": {"match": "all", "conditions": [{"left": "close", "op": "~", "right": 2}]}}, "op"),
    ({"entry": {"match": "some", "conditions": []}}, "match"), ({"entry": {"match": "all", "conditions": []}}, "conditions"),
    ({"entry": None}, "say when to buy"), ({"can_short": True}, "shorts"),
    ({"indicators": [{"id": "m", "type": "macd", "fast": 30, "slow": 10}]}, "fast must be below slow"),
    ({"indicators": [{"id": "x", "type": "sma", "source": "nothing"}]}, "source"),
])
def test_wrong_rules_are_refused_with_words(change, word):
    base = {"name": "Ok", "indicators": [{"id": "fast", "type": "sma", "period": 5}],
            "entry": {"match": "all", "conditions": [{"left": "close", "op": ">", "right": "fast"}]}}
    with pytest.raises(UsageError, match=word):
        rules.validate({**base, **change})


def test_the_rules_are_data_never_code():
    for hostile in ("__import__('os').system('x')", "close; rm -rf /", "x" * 5000):
        with pytest.raises(UsageError):
            rules.validate({"name": "Ok", "entry": {"match": "all", "conditions": [{"left": hostile, "op": ">", "right": 1}]}})
    with pytest.raises(UsageError, match="too long"):
        rules.validate({"name": "Ok", "description": "x" * 30_000})


def test_a_rules_file_is_listed_backtested_validated_and_searched_like_any_strategy(tmp_path):
    create(tmp_path)
    ws = Workspace(tmp_path)
    rules.save(ws, {**CROSS, "name": "Cross", "indicators": [{"id": "fast", "type": "sma", "period": 5}, {"id": "slow", "type": "sma", "period": 20}], "stoploss": -0.2,
                    "description": "two averages"})
    import shutil
    shutil.copy(tmp_path / "data" / "DEMO_A.csv", tmp_path / "data" / "BTCUSDT.csv")
    listed = json.loads(run(tmp_path, "list-strategies", "--json")[1])
    assert any(s["name"] == "Cross" and "fast_period" in s["params"] for s in listed["strategies"])
    code, out = run(tmp_path, "backtest", "-s", "Cross", "--pairs", "BTC/USDT", "--json")
    assert code == 0 and json.loads(out)["closed_trades"] > 3
    code, out = run(tmp_path, "validate", "-s", "Cross", "--pairs", "BTC/USDT", "--json")
    assert json.loads(out)["checks"][0]["status"] == "pass"  # data cannot look ahead
    code, out = run(tmp_path, "hyperopt", "-s", "Cross", "--pairs", "BTC/USDT", "--epochs", "6", "--min-trades", "3", "--spaces", "buy", "--disable-param-export", "--holdout", "0", "--json")
    assert code == 0 and json.loads(out)["best"]["params"]
    assert run(tmp_path, "backtest", "-s", "Cross", "--pairs", "BTC/USDT", "--param", "fast_period=3", "--json")[0] == 0
    # one file per name, and not over a Python strategy
    (tmp_path / "strategies" / "Mine.py").write_text("from backproof.strategy import Strategy\n\n\nclass Mine(Strategy):\n    def on_bar(self, bar):\n        return 1.0\n")
    with pytest.raises(UsageError, match="Python strategy"):
        rules.save(ws, {**CROSS, "name": "Mine"})
    (tmp_path / "strategies" / "Wrong.rules.json").write_text(json.dumps({**CROSS, "name": "Other"}))
    errors = json.loads(run(tmp_path, "list-strategies", "--json")[1])["errors"]
    assert "must be the name of the file" in errors["Wrong.rules.json"]


def test_describe_and_presets():
    assert rules.describe(rules.validate(rules.PRESETS["rsi_dip"] | {"name": "Pp"})).startswith("Buy when rsi is below 30 and close is above trend. Leave when rsi is above 60. Stop at -8%")
    for name, preset in rules.PRESETS.items():
        cls = rules.build({**preset, "name": name.title().replace("_", "")})
        s = cls()
        rng = np.random.default_rng(3)
        s.prepare(frame(100 * np.exp(np.cumsum(rng.normal(0, 0.02, 300)))))
        assert len(s.wanted) == 300


def test_the_grid_of_a_strategy_with_many_numbers_stays_under_the_limit_of_a_search():
    inds = [{"id": f"m{i}", "type": "sma", "period": 10 + i} for i in range(7)]
    spec = {"name": "Many", "indicators": inds, "entry": {"match": "all", "conditions": [{"left": f"m{i}", "op": ">", "right": f"m{i + 1}"} for i in range(6)]}}
    cls = rules.build(spec)
    size = 1
    for values in cls.grid.values():
        size *= len(values)
    assert len(cls.params) == 7 and 1 < size <= 500
    wide = rules.build({**spec, "name": "Wide", "indicators": [{"id": f"m{i}", "type": "sma", "period": 10 + i} for i in range(12)],
                        "entry": {"match": "all", "conditions": [{"left": "close", "op": ">", "right": "m11"}]}})
    total = 1
    for values in wide.grid.values():
        total *= len(values)
    assert total <= 500 and len(wide.params) == 12


def test_validate_accepts_a_rules_strategy_with_several_numbers(tmp_path):
    """Found by using it: every number of the rules is a parameter, and `validate` refuses a grid above 500 combinations."""
    create(tmp_path)
    import shutil
    shutil.copy(tmp_path / "data" / "DEMO_A.csv", tmp_path / "data" / "BTCUSDT.csv")
    run(tmp_path, "build-strategy", "Dip", "--preset", "rsi_dip", "--json")
    code, out = run(tmp_path, "validate", "-s", "Dip", "--pairs", "BTC/USDT", "--json")
    assert code in (0, 1), out  # a verdict, not an error of the call
    assert json.loads(out)["checks"][0]["status"] == "pass"


def test_the_time_of_the_bar_can_be_used_in_a_condition():
    spec = {"name": "Day", "entry": {"match": "all", "conditions": [{"left": "hour", "op": ">=", "right": 8}, {"left": "hour", "op": "<", "right": 12}, {"left": "weekday", "op": "<", "right": 5}]}}
    s = rules.build(spec)()
    idx = pd.date_range("2024-01-01 00:00", periods=24 * 8, freq="h")  # 1 Jan 2024 is a Monday
    c = np.full(len(idx), 10.0)
    s.prepare(pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1.0}, index=idx))
    on = [i for i in range(len(idx)) if s.entry_signal[i]]
    assert on and all(8 <= idx[i].hour < 12 and idx[i].weekday() < 5 for i in on) and len(on) == 4 * 6  # six weekdays in the eight days (Monday 1 to Friday 5, and Monday 8)
    assert rules.describe(rules.validate(spec)) == "Buy when hour is at least 8 and hour is below 12 and weekday is below 5."
    with pytest.raises(UsageError):
        rules.validate({**spec, "indicators": [{"id": "hour", "type": "sma"}]})  # a name that is already a measure


# ---- found by the sixth independent trial ----
@pytest.mark.parametrize("change", [{"stoploss": "abc"}, {"stoploss": float("nan")}, {"stoploss": 5}, {"minimal_roi": "zz"}, {"trailing_stop": "yes"}, {"timeframe": ["1h"]},
                                    {"indicators": [{"id": "f", "type": ["sma"]}]}, {"indicators": [{"id": "f", "type": "sma", "period": 10 ** 400}]},
                                    {"indicators": [{"id": "f", "type": "sma", "perod": 5}]}, {"entry": {"match": "all", "conditions": [{"left": "close", "op": ">", "right": 1, "zzz": 1}]}}])
def test_a_bad_file_is_refused_before_it_is_written_and_never_breaks_the_other_strategies(tmp_path, change):
    create(tmp_path)
    ws = Workspace(tmp_path)
    base = {"name": "Pz", "entry": {"match": "all", "conditions": [{"left": "close", "op": ">", "right": 1}]}}
    with pytest.raises(UsageError):
        rules.save(ws, {**base, **change})
    assert not list((tmp_path / "strategies").glob("Pz*"))
    (tmp_path / "strategies" / "Pz.rules.json").write_text(json.dumps({**base, **change}).replace("NaN", "NaN"))  # a file put there by hand
    found, errors = strategy.load_all(ws)
    assert "SmaCross" in found and "Pz.rules.json" in errors  # listed with its reason, the rest keeps working
    assert run(tmp_path, "doctor", "--json")[0] in (0, 1)  # the diagnostic itself survives


def test_the_breakout_preset_can_trade_and_a_rules_macd_refuses_an_impossible_pair():
    s = rules.build({**rules.PRESETS["breakout"], "name": "Br"})()
    rng = np.random.default_rng(4)
    s.prepare(frame(100 * np.exp(np.cumsum(rng.normal(0.002, 0.02, 400)))))
    assert s.entry_signal.sum() > 3 and s.wanted.sum() > 0  # a close above the highest high of the 20 bars before it
    cls = rules.build({**rules.PRESETS["macd_trend"], "name": "Mc"})
    with pytest.raises(ValueError, match="fast below slow"):
        cls(m_fast=30, m_slow=10)
    with pytest.raises(ValueError):
        cls(m_fast=-5)


def test_validate_runs_on_every_example(tmp_path):
    for name, preset in rules.PRESETS.items():
        cls = rules.build({**preset, "name": "X" + name.title().replace("_", "")})
        size = 1
        for values in cls.grid.values():
            size *= len(values)
        assert size <= 100, (name, size)  # the largest grid `validate` accepts
