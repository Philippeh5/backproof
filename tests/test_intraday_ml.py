import json

import numpy as np
import pandas as pd
import pytest

from backproof import data, engine, ml, strategy, validate
from backproof.strategy import Strategy
from backproof.validate import Replay

from conftest import make_prices


class Exits(Replay):
    stop_loss, take_profit = 0.05, 0.05


def hourly(rows):
    index = pd.date_range("2024-01-01", periods=len(rows), freq="h", name="date")
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=index).assign(volume=1.0)


BOTH = hourly([(100, 100, 100, 100), (100, 110, 90, 100), (100, 100, 100, 100)])  # bar 2 reaches stop AND target


def test_stop_is_assumed_first_when_a_bar_reaches_both():
    res = engine.run(BOTH, Exits([1, 1, 1]), cash=1000, fee=0, slippage=0)
    assert (res.stops, res.takes, res.ambiguous) == (1, 0, 1) and res.equity.iloc[-1] == pytest.approx(950)


def test_finer_data_decides_what_really_happened_first():
    minutes = pd.date_range("2024-01-01 01:00", periods=60, freq="min")
    up_first = pd.DataFrame({"open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0, "volume": 1.0}, index=minutes)
    up_first.iloc[5, 1] = 106
    up_first.iloc[40, 2] = 90
    res = engine.run(BOTH, Exits([1, 1, 1]), cash=1000, fee=0, slippage=0, detail=up_first)
    assert (res.stops, res.takes, res.ambiguous) == (0, 1, 0) and res.equity.iloc[-1] == pytest.approx(1050)


def test_gap_through_the_stop_fills_at_the_open_and_shorts_mirror():
    gap = hourly([(100, 100, 100, 100), (100, 101, 99, 100), (80, 82, 78, 80)])
    assert engine.run(gap, Exits([1, 1, 1]), cash=1000, fee=0, slippage=0).equity.iloc[-1] == pytest.approx(800)
    short = engine.run(gap, Exits([-1, -1, -1]), cash=1000, fee=0, slippage=0)
    assert short.takes == 1 and short.equity.iloc[-1] == pytest.approx(1200)


def test_no_reentry_until_the_answer_changes():
    p = hourly([(100, 100, 100, 100), (100, 100, 90, 95), (95, 96, 94, 95), (95, 96, 94, 95), (95, 96, 94, 95)])
    assert engine.run(p, Exits([1, 1, 1, 1, 1]), fee=0, slippage=0).trades == 2
    assert engine.run(p, Exits([1, 1, 0, 1, 1]), fee=0, slippage=0).trades == 3


def test_annualisation_follows_the_bar_size():
    assert engine.periods_per_year(make_prices(range(1, 800))) == pytest.approx(365.25)
    assert engine.periods_per_year(BOTH) == pytest.approx(365.25 * 24)
    assert engine.periods_per_year(BOTH, 252) == 252 * 24
    weekdays = make_prices(range(1, 1000)).set_axis(pd.bdate_range("2020-01-01", periods=999))
    assert engine.periods_per_year(weekdays) == pytest.approx(261, rel=0.005)
    session = pd.DatetimeIndex([d + pd.Timedelta(hours=h) for d in pd.bdate_range("2023-01-02", periods=260) for h in range(9, 16)])
    hourly_stock = make_prices(range(1, len(session) + 1)).set_axis(session)
    assert engine.periods_per_year(hourly_stock) == pytest.approx(261 * 7, rel=0.01)  # not 365 x 24


def bracket(targets, stop=0.05, take=0.05):
    class Bracket(Strategy):
        stop_loss, take_profit = stop, take

        def setup(self):
            self.values = iter(targets)

        def on_bar(self, bar):
            return next(self.values)

    return Bracket


def finer(first_high):
    """Minute bars for the second hour: the target or the stop is reached first."""
    minutes = pd.date_range("2024-01-01", periods=180, freq="min")
    m = pd.DataFrame({"open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0, "volume": 1.0}, index=minutes)
    m.iloc[65, 1 if first_high else 2] = 110 if first_high else 90
    m.iloc[100, 2 if first_high else 1] = 90 if first_high else 110
    return m


def test_fill_check_fails_when_the_order_inside_a_bar_decides_the_sign(quick):
    cls = bracket([1, 1, 1])
    blind = validate.fill_detail(cls, {}, BOTH, quick, None)
    assert blind["status"] == "fail" and blind["returns"]["stop_first"] < 0 < blind["returns"]["target_first"]
    lucky, unlucky = (validate.fill_detail(cls, {}, BOTH, quick, finer(x)) for x in (True, False))
    assert lucky["status"] == "warn" and "profit side" in lucky["summary"]
    assert unlucky["status"] == "fail" and "loss side" in unlucky["summary"]


def test_a_plain_loser_is_not_blamed_on_the_fill_model(quick):
    falling = hourly([(100, 100, 100, 100), (100, 101, 90, 92), (92, 93, 91, 92)])
    found = validate.fill_detail(bracket([1, 1, 1]), {}, falling, quick, None)
    assert found["status"] == "pass" and max(found["returns"].values()) < 0
    assert validate.fill_detail(bracket([1, 1, 1], None, None), {}, falling, quick, None)["status"] == "n/a"


def test_fill_check_needs_detail_that_covers_the_bars(ws, quick):
    prices = data.load(ws, "DEMO_A")
    cls = strategy.get(ws, "DipBuyer")
    hours = prices.iloc[:100].resample("6h").ffill()
    with pytest.raises(Exception, match="covers"):
        validate.fill_detail(cls, cls.params, prices, quick, hours)
    assert validate.fill_detail(cls, cls.params, prices, quick, None)["ambiguous"] > 0


@pytest.mark.parametrize("with_detail", [False, True])
def test_random_control_replays_the_strategy_with_its_own_exits(ws, with_detail):
    """Shift zero: replaying a strategy's decisions must give back exactly its equity."""
    cls = strategy.get(ws, "DipBuyer")
    if with_detail:
        cls, prices, detail = bracket([1, 1, 1]), BOTH, finer(True)
        original = engine.run(prices, cls(), detail=detail)
    else:
        prices, detail = data.load(ws, "DEMO_A"), None
        original = engine.run(prices, cls())
        assert original.stops and original.takes
    replay = engine.run(prices, Replay(original.targets, like=cls), detail=detail)
    pd.testing.assert_series_equal(original.equity, replay.equity)
    assert (replay.stops, replay.takes) == (original.stops, original.takes)


def test_a_gap_beats_the_assumed_order():
    gap_down = hourly([(100, 100, 100, 100), (100, 101, 99, 100), (90, 110, 89, 100)])
    assert engine.run(gap_down, Exits([1, 1, 1]), fee=0, slippage=0, take_first=True).stops == 1


def test_features_and_predictions_never_use_later_data(ws):
    prices = data.load(ws, "DEMO_A").iloc[:1400]
    changed = prices.copy()
    changed.iloc[1100:] *= 1.7
    pd.testing.assert_frame_equal(ml.features(prices).iloc[:1100], ml.features(changed).iloc[:1100])
    for name in ("ridge", "logistic", "forest"):
        a, b = (ml.walk_forward(p, name, horizon=5, train=500, test=100)[0] for p in (prices, changed))
        np.testing.assert_allclose(a.iloc[:1100], b.iloc[:1100], equal_nan=True, err_msg=name)


def test_training_labels_end_before_each_test_period(ws):
    for fold in ml.walk_forward(data.load(ws, "DEMO_A"), "ridge", horizon=10, train=400, test=200)[2]:
        assert fold["last_label_end"] < fold["test_start"]


def test_a_model_finds_a_planted_signal_and_nothing_in_noise(quick):
    rng = np.random.default_rng(5)
    def market(strength):
        r = np.zeros(1800)
        for t in range(1, 1800):
            r[t] = strength * r[t - 1] + rng.normal(0, 0.01)
        return make_prices(100 * np.exp(np.cumsum(r)))
    planted, _ = ml.evaluate(market(0.5), "logistic", quick, horizon=1, train=600, test=200)
    noise, _ = ml.evaluate(market(0.0), "logistic", quick, horizon=1, train=600, test=200, threshold=0.51)
    assert planted["accuracy"] > 0.58 and planted["p_value"] < 0.05
    assert noise["accuracy"] < 0.55 and (noise["p_value"] is None or noise["p_value"] > 0.05)
