import numpy as np
import pandas as pd
import pytest

from backproof import engine, multi, slippage, validate
from backproof.strategy import Strategy
from backproof.workspace import UsageError

from conftest import make_prices


class Hold(Strategy):
    """In and out every 10 bars: the first bars have no volatility figure yet, so a single early entry would cost nothing."""

    def setup(self):
        self.n = 0

    def on_bar(self, bar):
        self.n += 1
        return float((self.n // 10) % 2 == 0)


def noisy(volume, n=120, seed=1):
    rng = np.random.default_rng(seed)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
    prices = make_prices(closes)
    prices["volume"] = volume
    return prices


def test_it_is_off_by_default_and_changes_nothing():
    prices = noisy(np.full(120, 10.0) + np.arange(120))
    plain = engine.run(prices, Hold(), slippage=0.001)
    assert engine.run(prices, Hold(), slippage=0.001, slippage_model=None).equity.equals(plain.equity)


def test_a_bigger_order_or_a_wilder_market_pays_more():
    model = slippage.Model(impact=1.0)
    sigma, value = 0.02, 1_000_000.0
    small, big = model.extra(sigma, value, 1_000.0), model.extra(sigma, value, 100_000.0)
    assert 0 < small < big
    assert big == pytest.approx(0.02 * np.sqrt(0.1))
    assert model.extra(0.04, value, 1_000.0) == pytest.approx(2 * small)
    assert model.extra(sigma, value, 1e12) == model.cap  # capped
    assert model.extra(sigma, 0.0, 1_000.0) == 0.0  # no usable volume figure for this bar: no size term


def test_the_account_pays_for_it_and_a_thin_market_pays_more():
    deep = noisy(np.full(120, 1e9) + np.arange(120))
    thin = deep.assign(volume=deep.volume / 1e7)
    model = slippage.Model(impact=1.0)
    base = engine.run(deep, Hold()).equity.iloc[-1]
    with_deep = engine.run(deep, Hold(), slippage_model=model).equity.iloc[-1]
    with_thin = engine.run(thin, Hold(), slippage_model=model).equity.iloc[-1]
    assert with_thin < with_deep <= base


def test_only_the_bars_before_the_order_are_used():
    prices = noisy(np.full(120, 1000.0) + np.arange(120))
    altered = prices.copy()
    altered.iloc[60:, altered.columns.get_loc("volume")] *= 1000  # later volume must not change an order placed earlier
    model = slippage.Model(impact=1.0)
    first = engine.run(prices, Hold(), slippage_model=model).equity
    second = engine.run(altered, Hold(), slippage_model=model).equity
    assert first.iloc[:61].equals(second.iloc[:61])


def test_it_refuses_data_without_a_real_volume():
    for volume in (0.0, 1.0, np.nan):
        with pytest.raises(UsageError, match="real traded volume"):
            engine.run(noisy(np.full(120, volume)), Hold(), slippage_model=slippage.Model())


def test_the_cost_stress_scales_the_model_too(ws):
    config = {**ws.config, "slippage_model": True, "slippage_impact": 2.0}
    assert validate.costs(config, 0)["slippage_model"].impact == 0
    assert validate.costs(config, 3)["slippage_model"].impact == pytest.approx(6.0)
    assert "slippage_model" not in validate.costs(ws.config)


def test_several_markets_use_the_model_for_each(ws):
    deep = noisy(np.full(120, 1e9) + np.arange(120), seed=1)
    thin = noisy(np.full(120, 1e2) + np.arange(120), seed=2)

    class Both(multi.MultiStrategy):
        def on_bars(self, date, bars):
            self.n = getattr(self, "n", 0) + 1
            return {"A": 0.5 * ((self.n // 10) % 2 == 0), "B": 0.5 * ((self.n // 10) % 2 == 0)}

    frames = {"A": deep, "B": thin}
    plain = multi.run(frames, Both()).equity.iloc[-1]
    modelled = multi.run(frames, Both(), slippage_model=slippage.Model()).equity.iloc[-1]
    assert modelled < plain


def test_the_settings_and_the_flag(ws, tmp_path):
    from backproof import cli
    from backproof.workspace import Workspace, create
    create(tmp_path)
    assert Workspace(tmp_path).config["slippage_model"] is False
    assert cli.main(["--dir", str(tmp_path), "backtest", "-s", "SmaCross", "--slippage-model", "--json"]) == 0
    assert cli.main(["--dir", str(tmp_path), "hyperopt", "-s", "SmaCross", "--slippage-model"]) == 2  # refused, not ignored
    (tmp_path / "backproof.json").write_text('{"slippage_model": true}')
    assert cli.main(["--dir", str(tmp_path), "hyperopt", "-s", "SmaCross", "-e", "2"]) == 2
