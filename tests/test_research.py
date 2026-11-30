import numpy as np
import pandas as pd
import pytest

from backproof import data, mlcv, strategy, validate
from backproof.quant import cointegration, overfit, portfolio


# ---------- probability of overfitting ----------
def test_pure_noise_looks_overfitted_and_a_real_edge_does_not():
    rng = np.random.default_rng(0)
    values = [overfit.pbo(rng.normal(0, 0.01, (1200, 20)), 10)["pbo"] for _ in range(12)]
    assert 0.3 < np.mean(values) < 0.7
    returns = rng.normal(0, 0.01, (1200, 20))
    returns[:, 7] += 0.004
    found = overfit.pbo(returns, 10)
    assert found["pbo"] < 0.05 and found["splits"] == 252 and found["chosen_sharpe_unseen"] > 0.2


def test_a_variant_that_only_shines_in_one_block_is_exposed():
    returns = np.random.default_rng(1).normal(0, 0.01, (800, 6))
    returns[:100, 2] += 0.03
    found = overfit.pbo(returns, 8)
    assert found["chosen_sharpe_seen"] > 2 * max(found["chosen_sharpe_unseen"], 0)


@pytest.mark.parametrize("shape,blocks", [((500, 1), 8), ((500, 4), 7), ((30, 4), 8), ((500, 4), 40)])
def test_pbo_refuses_meaningless_inputs(shape, blocks):
    with pytest.raises(ValueError):
        overfit.pbo(np.zeros(shape), blocks)


def test_validate_reports_overfitting(ws, quick):
    prices = data.load(ws, "DEMO_A")
    assert validate.overfitting(strategy.get(ws, "SmaCross"), prices, quick)["check"] == "overfitting"
    assert validate.overfitting(strategy.get(ws, "BuyAndHold"), prices, quick)["status"] == "warn"


# ---------- cointegration, checked against statsmodels ----------
def series(kind, seed, n=800):
    rng = np.random.default_rng(seed)
    x = np.cumsum(rng.normal(0, 0.01, n)) + 4
    gap = np.zeros(n)
    for t in range(1, n):
        gap[t] = (0.9 if kind == "tied" else 1.0) * gap[t - 1] + rng.normal(0, 0.008)
    return np.exp(0.8 * x + 0.5 + gap), np.exp(x)


@pytest.mark.parametrize("kind,seed", [("tied", 1), ("tied", 2), ("free", 3), ("free", 4)])
def test_engle_granger_matches_statsmodels(kind, seed):
    coint = pytest.importorskip("statsmodels.tsa.stattools").coint
    a, b = series(kind, seed)
    ours = cointegration.engle_granger(a, b)
    statistic, _, critical = coint(np.log(a), np.log(b), trend="c", autolag="aic")
    assert ours["statistic"] == pytest.approx(statistic, abs=1e-6)
    assert list(ours["critical"].values()) == pytest.approx(list(critical), abs=2e-3)


def test_cointegration_verdicts_and_half_life():
    tied = cointegration.engle_granger(*series("tied", 5, 3000))
    assert tied["cointegrated_at_5%"] and tied["hedge_ratio"] == pytest.approx(0.8, abs=0.05)
    assert tied["half_life_bars"] == pytest.approx(np.log(0.5) / np.log(0.9), rel=0.3)
    false_alarms = sum(cointegration.engle_granger(*series("free", s, 500))["cointegrated_at_5%"] for s in range(100, 200))
    assert false_alarms <= 12  # about 5 expected
    with pytest.raises(ValueError):
        cointegration.engle_granger(np.arange(1, 200), 2 * np.arange(1, 200))


# ---------- portfolios ----------
def test_weights_have_their_defining_property():
    rng = np.random.default_rng(2)
    past = rng.multivariate_normal([0, 0, 0], np.diag([1e-4, 4e-4, 9e-4]), 4000)
    for method in portfolio.METHODS:
        w = portfolio.weights(past, method)
        assert w.sum() == pytest.approx(1) and (w >= 0).all(), method
    expected = np.array([1 / 1, 1 / 4, 1 / 9]) / (1 + 1 / 4 + 1 / 9)
    assert portfolio.weights(past, "min-variance") == pytest.approx(expected, abs=0.02)
    mixed = rng.multivariate_normal([0, 0, 0], [[4e-4, 1e-4, 0], [1e-4, 1e-4, 0], [0, 0, 9e-4]], 4000)
    w = portfolio.weights(mixed, "risk-parity")
    covariance = np.cov(mixed, rowvar=False)
    covariance = 0.95 * covariance + 0.05 * np.diag(np.diag(covariance))
    share = w * (covariance @ w)
    assert share / share.sum() == pytest.approx([1 / 3] * 3, abs=1e-4)


def test_portfolio_never_uses_later_prices_and_drifts_correctly(ws):
    closes = pd.concat([data.load(ws, s).close.rename(s) for s in ("DEMO_A", "DEMO_B", "DEMO_C")], axis=1).iloc[:600]
    changed = closes.copy()
    changed.iloc[400:, 0] *= 3
    for method in portfolio.METHODS:
        a, b = portfolio.backtest(closes, method)[0], portfolio.backtest(changed, method)[0]
        pd.testing.assert_series_equal(a.loc[:closes.index[399]], b.loc[:closes.index[399]])
    index = pd.date_range("2024-01-01", periods=4)
    two = pd.DataFrame({"x": [100, 100, 110, 121], "y": [100, 100, 100, 100]}, index=index)
    daily = portfolio.backtest(two, "equal", window=1, rebalance=10, cost=0)[0]
    assert (1 + daily).prod() == pytest.approx(0.5 * 1.21 + 0.5)  # no hidden rebalancing between dates


# ---------- combinatorial purged cross-validation ----------
def test_purging_removes_overlapping_labels_and_the_embargo():
    rows = mlcv.training_rows(100, [np.arange(40, 60)], horizon=5, embargo=3)
    assert 34 in rows and 35 not in rows and 59 not in rows and 67 not in rows and 68 in rows
    for t in rows[rows < 40]:
        assert t + 5 < 40


def test_features_look_back_exactly_as_far_as_declared(ws):
    from backproof import ml
    prices = data.load(ws, "DEMO_A").iloc[:300]
    older = prices.copy()
    older.iloc[:200 - ml.MEMORY + 1] *= 1.9  # everything older than what row 200 may use
    pd.testing.assert_series_equal(ml.features(prices).iloc[200], ml.features(older).iloc[200])
    inside = prices.copy()
    inside.iloc[200 - ml.MEMORY + 1, 3] *= 1.9  # the oldest bar it does use
    assert not ml.features(prices).iloc[200].equals(ml.features(inside).iloc[200])


@pytest.mark.parametrize("horizon", [1, 5, 20])
def test_no_training_row_touches_a_held_out_group(horizon):
    """With the default embargo, neither a training row's features nor its label may use a test bar."""
    import inspect
    from backproof import ml
    embargo = inspect.signature(mlcv.evaluate).parameters["embargo"].default
    held = [np.arange(100, 200), np.arange(400, 500)]
    test_bars = set(np.concatenate(held))
    for t in mlcv.training_rows(700, held, horizon, embargo):
        used = set(range(max(t - ml.MEMORY + 1, 0), t + 1)) | {t + horizon}
        assert not used & test_bars, t


def test_cross_validation_shapes_and_planted_signal(quick):
    from conftest import make_prices
    rng = np.random.default_rng(8)
    r = np.zeros(1500)
    for t in range(1, 1500):
        r[t] = 0.5 * r[t - 1] + rng.normal(0, 0.01)
    found = mlcv.evaluate(make_prices(100 * np.exp(np.cumsum(r))), "ridge", quick, horizon=1, groups=6, test_groups=2)
    assert (found["splits"], found["paths"]) == (15, 5) and found["sharpe_worst"] > 0.5
    with pytest.raises(Exception, match="groups"):
        mlcv.evaluate(make_prices(np.linspace(1, 2, 400)), "ridge", quick, groups=2)
