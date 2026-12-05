import numpy as np
import pytest

from backproof import data, strategy, validate
from backproof.quant import stats

from conftest import make_prices


def history(n=300, seed=0):
    rng = np.random.default_rng(seed)
    prices = make_prices(100 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, n))))
    prices["high"] *= 1 + np.abs(rng.normal(0, 0.005, n))
    prices["low"] *= 1 - np.abs(rng.normal(0, 0.005, n))
    prices["volume"] = rng.uniform(10, 20, n)
    return prices


def test_blocks_are_runs_of_consecutive_bars():
    where = stats.block_indices(103, 20, np.random.default_rng(1))
    assert len(where) == 103 and where.min() >= 0 and where.max() < 103
    assert (np.diff(where[:20]) == 1).all() and (np.diff(where[20:40]) == 1).all()
    assert len(stats.block_indices(5, 20, np.random.default_rng(1))) == 5  # fewer bars than a block


def test_a_resampled_history_is_valid_and_made_of_the_same_bars():
    prices = history()
    other = stats.block_resample(prices, np.random.default_rng(3))
    assert other.index.equals(prices.index) and other.close.iloc[0] != 0
    assert (other.high >= other[["open", "close"]].max(axis=1) - 1e-9).all() and (other.low <= other[["open", "close"]].min(axis=1) + 1e-9).all()
    assert other.open.iloc[0] == prices.open.iloc[0]
    ratio = lambda p: np.sort((p.close / p.open).to_numpy())  # noqa: E731
    shuffled = stats.block_resample(prices, np.random.default_rng(3), indices=np.arange(len(prices))[::-1])
    assert np.allclose(ratio(shuffled), ratio(prices))  # a reordering keeps each bar's own move
    same = stats.block_resample(prices, np.random.default_rng(3), indices=np.arange(len(prices)))
    assert np.allclose(same.to_numpy(), prices.to_numpy())  # the identity order gives back the real history


def test_it_is_reproducible():
    prices = history()
    first = stats.block_resample(prices, np.random.default_rng(9))
    assert first.equals(stats.block_resample(prices, np.random.default_rng(9)))
    assert not first.equals(stats.block_resample(prices, np.random.default_rng(10)))


def test_the_position_of_the_real_result_is_told_and_does_not_change_the_status(ws):
    config = ws.config
    noisy = np.linspace(-0.1, 1.5, 200)
    low = validate.judge_perturbation(noisy, -1.0, 200, config)
    high = validate.judge_perturbation(noisy, 5.0, 200, config)
    assert low["status"] == high["status"] == "pass" == validate.judge_perturbation(noisy, 0.2, 200, config)["status"]
    assert low["real_position"] == 0 and high["real_position"] == 1 and high["inside_cloud"] is False and low["inside_cloud"] is True
    assert "above the top 5%" in high["summary"] and "above the top 5%" not in low["summary"]
    assert validate.judge_perturbation(-noisy - 1, 0.0, 200, config)["status"] == "fail"
    info = validate.judge_perturbation(noisy, 0.5, 200, config, np.array([0.1, 0.2, 0.9]))
    assert info["resampled_runs"] == 3 and info["resampled_beaten"] == pytest.approx(2 / 3) and "shuffled blocks" in info["summary"]


def test_validate_reports_both_clouds(ws, quick):
    report = validate.validate(strategy.get(ws, "SmaCross"), data.load(ws, "DEMO_A"), quick)
    found = next(c for c in report["checks"] if c["check"] == "perturbed_prices")
    assert found["resampled_runs"] == 15
    assert "real_position" in found and "shuffled blocks" in found["summary"]
