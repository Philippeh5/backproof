import numpy as np
import pytest

from backproof import data, optimize, strategy, validate
from backproof.strategy import Strategy

from conftest import make_prices


def status(report):
    return {c["check"]: c["status"] for c in report["checks"]}


def test_the_shipped_cheater_is_rejected_for_look_ahead(ws, quick):
    report = validate.validate(strategy.get(ws, "Cheater"), data.load(ws, "DEMO_A"), quick)
    assert report["verdict"] == "rejected" and report["failed"] == ["causality"]
    assert set(status(report).values()) == {"fail", "skipped"}


class FullSampleAverage(Strategy):
    """Subtle cheat: compares each day with the average of the whole history, future included."""

    def prepare(self, prices):
        self.mean = prices.close.mean()

    def on_bar(self, bar):
        return float(bar.close < self.mean)


class Coin(Strategy):
    def setup(self):
        self.rng = np.random.default_rng()

    def on_bar(self, bar):
        return float(self.rng.random() > 0.5)


class SeededCoin(Coin):
    def setup(self):
        self.rng = np.random.default_rng(3)


class Trend(Strategy):
    params = {"back": 3}

    def setup(self):
        self.closes = []

    def on_bar(self, bar):
        self.closes.append(bar.close)
        return float(len(self.closes) > self.p["back"] and self.closes[-1] > self.closes[-1 - self.p["back"]])


def trending(seed=0, n=1500):
    """Synthetic market with real momentum: returns follow a persistent hidden drift."""
    rng, drift, out = np.random.default_rng(seed), 0.0, []
    for _ in range(n):
        drift = 0.97 * drift + rng.normal(0, 0.003)
        out.append(drift + rng.normal(0, 0.008))
    return make_prices(100 * np.exp(np.cumsum(out)))


def test_whole_sample_statistics_are_caught(ws, quick):
    report = validate.validate(FullSampleAverage, data.load(ws, "DEMO_A"), quick)
    assert report["failed"] == ["causality"]


def test_unseeded_randomness_is_caught(quick):
    report = validate.validate(Coin, trending(), quick)
    assert "not reproducible" in report["checks"][0]["summary"]


def test_random_decisions_are_not_taken_for_skill(quick):
    report = validate.validate(SeededCoin, trending(), quick)
    assert status(report)["causality"] == "pass" and status(report)["random_timing"] == "fail" and report["verdict"] == "rejected"


def test_a_real_effect_survives(quick):
    report = validate.validate(Trend, trending(), quick)
    assert status(report)["causality"] == "pass" and status(report)["random_timing"] == "pass", report
    assert status(report)["perturbed_prices"] == "pass" and status(report)["out_of_sample"] != "fail", report


class NoiseGrid(SeededCoin):
    """Twenty variants with no skill at all: choosing among them must not look sound."""

    params = {"seed": 0}
    grid = {"seed": list(range(20))}

    def setup(self):
        self.rng = np.random.default_rng(self.p["seed"])


class TrendGrid(Trend):
    grid = {"back": [3, 40, 120, 250]}


def test_choosing_among_noise_is_not_passed_as_sound(quick):
    results = [validate.overfitting(NoiseGrid, trending(seed), quick) for seed in range(5)]
    assert all(0 <= r["pbo"] <= 1 for r in results)
    assert np.mean([r["pbo"] for r in results]) > 0.25, [r["pbo"] for r in results]
    assert sum(r["status"] == "pass" for r in results) <= 2, [r["status"] for r in results]


def test_a_choice_that_holds_up_passes_and_a_failing_one_rejects(quick):
    found = validate.overfitting(TrendGrid, trending(), quick)
    assert found["status"] == "pass" and found["pbo"] < 0.25, found
    strict = {**quick, "validate": {**quick["validate"], "max_overfit_probability": 0.0, "max_unseen_loss": 0.0}}
    report = validate.validate(TrendGrid, trending(), strict)
    assert "overfitting" in report["failed"] and report["verdict"] == "rejected"


class Alike(Trend):
    grid = {"back": [3, 4, 5, 6]}


def test_variants_that_perform_alike_are_never_rejected_for_it(quick):
    """With a real effect and near-identical variants the rank is close to random, yet nothing is wrong."""
    results = [validate.overfitting(Alike, trending(seed), quick) for seed in range(8)]
    assert max(r["pbo"] for r in results) >= 0.5, "the situation under test did not occur"
    assert all(r["status"] != "fail" and r["share_unseen_loss"] < 0.2 for r in results), [r["status"] for r in results]


def test_noise_variants_that_lose_when_chosen_are_rejected(quick):
    results = [validate.overfitting(NoiseGrid, trending(seed), quick) for seed in range(8)]
    assert sum(r["status"] == "fail" for r in results) >= 1, [(r["pbo"], r["share_unseen_loss"]) for r in results]


def test_same_seed_same_report(quick):
    assert validate.validate(Trend, trending(), quick) == validate.validate(Trend, trending(), quick)


def test_optimize_never_looks_after_the_split(ws):
    cls, prices = strategy.get(ws, "SmaCross"), data.load(ws, "DEMO_A")
    changed = prices.copy()
    cut = validate.split_point(prices, ws.config)
    changed.loc[cut:, ["open", "high", "low", "close"]] *= np.linspace(1, 0.3, len(prices.loc[cut:]))[:, None]
    a, b = optimize.optimize(cls, prices, ws.config), optimize.optimize(cls, changed, ws.config)
    assert [r["params"] for r in a["top"]] == [r["params"] for r in b["top"]]
    assert a["top"][0]["out_of_sample"] != b["top"][0]["out_of_sample"]


def test_walk_forward_choices_use_only_the_past(ws):
    cls, prices = strategy.get(ws, "Momentum"), data.load(ws, "DEMO_A")
    changed = prices.copy()
    changed.iloc[1500:, :4] *= 2.5
    a, b = optimize.walk_forward(cls, prices, ws.config)[0], optimize.walk_forward(cls, changed, ws.config)[0]
    kept = [i for i, w in enumerate(a["windows"]) if w["to"] < str(prices.index[1500].date())]
    assert kept and all(a["windows"][i] == b["windows"][i] for i in kept)


def test_oversized_grid_is_refused():
    with pytest.raises(Exception, match="limit"):
        validate.combinations({"a": range(100), "b": range(100)}, {"a": 1, "b": 1})


def test_broken_strategy_file_does_not_hide_the_others(ws):
    bad = ws.strategies / "broken.py"
    bad.write_text("this is not python")
    found, errors = strategy.load_all(ws)
    assert "SmaCross" in found and "broken.py" in errors
    bad.unlink()


def test_new_strategy_template_runs(ws, quick):
    path = strategy.new(ws, "FreshIdea")
    report = validate.validate(strategy.get(ws, "FreshIdea"), data.load(ws, "DEMO_B"), quick)
    assert status(report)["causality"] == "pass"
    for bad in ("freshidea", "1x", "A-b", "FreshIdea"):
        with pytest.raises(Exception):
            strategy.new(ws, bad)
    path.unlink()
