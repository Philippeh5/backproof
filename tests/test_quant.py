import numpy as np
import pandas as pd
import pytest

from backproof.quant import options, pairs, regimes, risk, stats


def test_black_scholes_textbook_value_parity_and_monte_carlo():
    assert options.bs_price(42, 40, 0.5, 0.10, 0.20, "call") == pytest.approx(4.76, abs=0.005)
    c, p = (options.bs_price(100, 90, 0.7, 0.03, 0.4, k) for k in ("call", "put"))
    assert c - p == pytest.approx(100 - 90 * np.exp(-0.03 * 0.7))
    value, error = options.mc_price_control(100, 110, 1, 0.05, 0.3, "call")
    assert abs(value - options.bs_price(100, 110, 1, 0.05, 0.3, "call")) < 4 * error


@pytest.mark.parametrize("kind", ["call", "put"])
def test_greeks_match_finite_differences(kind):
    base = dict(spot=100.0, strike=95.0, t=0.6, rate=0.04, vol=0.35)
    price = lambda **k: options.bs_price(**{**base, **k}, kind=kind)
    g, h = options.greeks(**base, kind=kind), 1e-4
    slope = lambda name: (price(**{name: base[name] + h}) - price(**{name: base[name] - h})) / (2 * h)
    assert g["delta"] == pytest.approx(slope("spot"), rel=1e-5)
    assert g["vega"] == pytest.approx(slope("vol"), rel=1e-5)
    assert g["rho"] == pytest.approx(slope("rate"), rel=1e-5)
    assert g["theta"] == pytest.approx(-slope("t"), rel=1e-5)
    assert g["gamma"] == pytest.approx((price(spot=100.01) - 2 * price() + price(spot=99.99)) / 1e-4, rel=1e-3)


def test_implied_vol_round_trip_and_impossible_price():
    premium = options.bs_price(60000, 70000, 0.25, 0.0, 0.6, "call")
    assert options.implied_vol(premium, 60000, 70000, 0.25, 0.0, "call") == pytest.approx(0.6)
    assert options.implied_vol(120, 100, 100, 1, 0.0, "call") is None


def test_hidden_markov_model_recovers_known_states():
    rng, state, x = np.random.default_rng(2), 0, []
    stay, std = (0.97, 0.94), (0.01, 0.04)
    for _ in range(5000):
        state = state if rng.random() < stay[state] else 1 - state
        x.append(rng.normal(0, std[state]))
    _, trans, _, found = regimes.fit_hmm(np.array(x))
    assert found == pytest.approx(std, rel=0.1) and np.diag(trans) == pytest.approx(stay, abs=0.025)
    assert regimes.mean_stay(np.array([[0.9, 0.1], [0.2, 0.8]])) == pytest.approx([10, 5])


def test_value_at_risk_uses_earlier_days_only_and_kupiec():
    r = pd.Series(np.random.default_rng(4).normal(0, 0.02, 800))
    changed = r.copy()
    changed.iloc[600] = -0.9
    for name, forecast in risk.var_forecasts(r, 0.95).items():
        np.testing.assert_allclose(forecast.iloc[:601], risk.var_forecasts(changed, 0.95)[name].iloc[:601], err_msg=name)
    assert risk.kupiec(50, 1000, 0.95) > 0.99 and risk.kupiec(100, 1000, 0.95) < 0.001


def test_pairs_profit_on_a_closing_gap_and_causality():
    rng = np.random.default_rng(1)
    base, gap = np.cumsum(rng.normal(0, 0.02, 2000)) + 5, np.zeros(2000)
    for t in range(1, 2000):
        gap[t] = 0.9 * gap[t - 1] + rng.normal(0, 0.01)
    index = pd.date_range("2019-01-01", periods=2000)
    a, b = pd.Series(np.exp(base + gap), index), pd.Series(np.exp(base), index)
    daily = pairs.backtest(a, b, fee=0)[0]
    assert daily.mean() / daily.std() * np.sqrt(365) > 1
    changed = a.copy()
    changed.iloc[1500:] *= 2
    pd.testing.assert_series_equal(daily.iloc[:1499], pairs.backtest(changed, b, fee=0)[0].iloc[:1499])


def test_deflated_sharpe_separates_luck_from_skill():
    noise = np.random.default_rng(6).normal(0, 0.01, (40, 1500))
    sharpes = noise.mean(axis=1) / noise.std(axis=1, ddof=1)
    assert stats.deflated_sharpe(noise[np.argmax(sharpes)], sharpes)[0] < 0.9
    assert stats.deflated_sharpe(noise[0] + 0.002, sharpes)[0] > 0.99
