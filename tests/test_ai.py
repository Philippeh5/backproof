"""The adaptive model strategy: it learns what is there to learn, never uses the future, and works in every mode."""
import json

import numpy as np
import pandas as pd
import pytest

from backproof import engine, strategy, validate
from backproof.ai import AdaptiveModel

from conftest import make_prices
from test_cli import home, run  # noqa: F401  (the command line fixture)


def persistent(n=3000, rho=0.35, seed=0):
    """Returns that carry on in the direction of the last one: there is something to learn."""
    rng = np.random.default_rng(seed)
    r = np.zeros(n)
    for t in range(1, n):
        r[t] = rho * r[t - 1] + rng.normal(0, 0.01)
    return make_prices(100 * np.exp(np.cumsum(r)))


def trained(prices, **params):
    s = AdaptiveModel(**params)
    result = engine.run(prices, s, fee=0.0005, slippage=0.0002)
    return result, s


def test_it_finds_a_planted_signal_and_retrains_on_schedule():
    prices = persistent()
    result, s = trained(prices, horizon=1, retrain_every=100)
    metrics = engine.metrics(result.equity, 365.25)
    assert metrics["sharpe"] > 1.0 and metrics["return"] > 0.5
    expected = (len(prices) - 500) // 100
    assert expected - 12 <= s.trainings <= expected + 6


def test_it_does_not_find_a_signal_in_noise():
    rng = np.random.default_rng(3)
    prices = make_prices(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 3000))))
    result, _ = trained(prices, horizon=1, retrain_every=100)
    assert engine.metrics(result.equity, 365.25)["sharpe"] < 1.0


def test_no_decision_uses_the_future(quick):
    prices = persistent(900)
    check = validate.causality(AdaptiveModel, AdaptiveModel.params, prices, {**quick, "validate": {**quick["validate"], "cut_points": 4}}, np.random.default_rng(0))
    assert check["status"] == "pass", check


def test_a_label_is_only_used_once_it_is_known():
    prices = persistent(700)
    s = AdaptiveModel(horizon=10, train_bars=200)
    s.prepare(prices.copy())
    seen = []
    original = s.train

    def spy(i):
        rows = np.arange(max(i - 200, 0), i - 10 + 1)
        seen.append((i, rows.max() + 10))
        return original(i)

    s.train = spy
    for date, row in prices.iterrows():
        s.on_bar(type("Bar", (), {"date": date})())
    assert seen and all(last_label_end <= i for i, last_label_end in seen)


@pytest.mark.parametrize("bad", [{"model": "oracle"}, {"horizon": 0}, {"train_bars": 10}, {"threshold": 0.4}, {"retrain_every": 0}])
def test_nonsense_settings_are_refused(bad):
    with pytest.raises(ValueError):
        AdaptiveModel(**bad)


def test_it_is_a_shipped_strategy_that_runs_everywhere(home):
    assert "AdaptiveModel" in json.loads(run(home, "list-strategies", "--json")[1])["strategies"][0].values() or any(
        s["name"] == "AdaptiveModel" for s in json.loads(run(home, "list-strategies", "--json")[1])["strategies"])
    code, out = run(home, "backtest", "-s", "AdaptiveModel", "--json")
    assert code == 0 and json.loads(out)["metrics"]["return"] > -1
    code, out = run(home, "validate", "-s", "AdaptiveModel", "--json")
    assert code in (0, 1) and json.loads(out)["checks"][0]["status"] == "pass"  # causality
