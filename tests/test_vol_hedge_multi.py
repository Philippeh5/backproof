import numpy as np
import pandas as pd
import pytest

from backproof import data, engine, multi, strategy
from backproof.quant import garch, hedging, options
from backproof.validate import Replay

from conftest import make_prices


# ---------- GARCH ----------
def simulate_garch(n, omega, alpha, beta, seed):
    rng, v, out = np.random.default_rng(seed), omega / (1 - alpha - beta), []
    for _ in range(n):
        r = np.sqrt(v) * rng.standard_normal()
        out.append(r)
        v = omega + alpha * r**2 + beta * v
    return np.array(out)


def test_garch_recovers_the_parameters_it_was_simulated_with():
    p = garch.fit(simulate_garch(8000, 2e-6, 0.08, 0.90, 0))
    assert p["alpha"] == pytest.approx(0.08, abs=0.02) and p["beta"] == pytest.approx(0.90, abs=0.025)
    assert p["half_life_bars"] == pytest.approx(np.log(0.5) / np.log(p["persistence"]))


@pytest.mark.parametrize("seed", [1, 2])
def test_garch_matches_the_arch_library(seed):
    arch = pytest.importorskip("arch")
    r = simulate_garch(2500, 5e-6, 0.10, 0.85, seed)
    ours = garch.fit(r)
    reference = arch.arch_model(r * 100, mean="Constant", vol="GARCH", p=1, q=1, rescale=False).fit(disp="off")
    assert ours["alpha"] == pytest.approx(reference.params["alpha[1]"], abs=0.005)
    assert ours["beta"] == pytest.approx(reference.params["beta[1]"], abs=0.008)
    # arch reports the likelihood of percentage returns
    assert ours["log_likelihood"] >= reference.loglikelihood + len(r) * np.log(100) - 0.5


def test_garch_forecasts_use_the_past_only_and_tend_to_the_long_run():
    r = simulate_garch(1000, 2e-6, 0.08, 0.90, 3)
    p = garch.fit(r)
    changed = r.copy()
    changed[600:] *= 5
    np.testing.assert_allclose(garch.filtered(r, p)[:601], garch.filtered(changed, p)[:601])
    ahead = garch.forecast(r, p, 2000)
    assert ahead[-1] == pytest.approx(p["long_run_variance"], rel=1e-3)
    assert ahead[0] == pytest.approx(p["omega"] + p["alpha"] * (r[-1] - p["mu"]) ** 2 + p["beta"] * garch.filtered(r, p)[-1])
    with pytest.raises(ValueError):
        garch.fit(r[:100])


# ---------- delta hedging ----------
def hedged(steps, implied=0.4, realised=0.4, cost=0.0, scenarios=20000, kind="call"):
    paths = hedging.simulate(100, 0.25, 0.0, realised, steps, scenarios, seed=1)
    return hedging.hedge_paths(paths, 100, 0.25, 0.0, implied, kind, cost)


@pytest.mark.parametrize("kind", ["call", "put"])
def test_hedging_error_is_centred_and_shrinks_with_the_square_root_of_the_steps(kind):
    few, many = hedged(25, kind=kind), hedged(400, kind=kind)
    premium = options.bs_price(100, 100, 0.25, 0.0, 0.4, kind)
    assert abs(few.mean()) < 0.02 * premium and abs(many.mean()) < 0.01 * premium
    assert few.std() / many.std() == pytest.approx(4, rel=0.12)


def test_selling_dear_volatility_earns_and_costs_always_hurt():
    gap = options.bs_price(100, 100, 0.25, 0.0, 0.5, "call") - options.bs_price(100, 100, 0.25, 0.0, 0.3, "call")
    assert hedged(250, implied=0.5, realised=0.3).mean() == pytest.approx(gap, rel=0.1)
    assert hedged(250, implied=0.3, realised=0.5).mean() < 0
    assert hedged(250, cost=0.002).mean() < hedged(50, cost=0.002).mean() < hedged(50).mean()


# ---------- several markets ----------
def frames(ws, symbols=("DEMO_A", "DEMO_B", "DEMO_C")):
    return multi.align({s: data.load(ws, s) for s in symbols})


def test_one_market_gives_the_same_result_as_the_single_engine(ws):
    prices = data.load(ws, "DEMO_A")
    signal = [float(i // 30 % 2) for i in range(len(prices))]
    single = engine.run(prices, Replay(signal))
    several = multi.run({"DEMO_A": prices}, multi.Replay(pd.DataFrame({"DEMO_A": signal}, index=prices.index)))
    pd.testing.assert_series_equal(single.equity, several.equity)
    assert single.trades == several.trades


def test_two_markets_by_hand_and_exposure_is_capped():
    a, b = make_prices([100, 100, 110]), make_prices([50, 50, 40])
    table = pd.DataFrame({"a": [2.0, 2.0, 2.0], "b": [2.0, 2.0, 2.0]}, index=a.index)  # asks 400%, gets 50% + 50%
    result = multi.run({"a": a, "b": b}, multi.Replay(table), cash=1000, fee=0, slippage=0)
    assert result.targets.iloc[0].tolist() == [0.5, 0.5]
    assert result.equity.iloc[-1] == pytest.approx(500 * 1.1 + 500 * 0.8)


def test_long_only_switching_never_borrows(ws):
    data_ = frames(ws)
    first = data_["DEMO_A"].index
    table = pd.DataFrame(0.0, index=first, columns=list(data_))
    for i in range(len(first)):
        table.iloc[i, (i // 7) % 3] = 1.0
    result = multi.run(data_, multi.Replay(table), fee=0.01, slippage=0.01)
    assert result.equity.min() > 0 and result.trades > 500


def test_multi_validation_catches_a_cheater_and_runs_the_example(ws, quick):
    class Oracle(multi.MultiStrategy):
        def prepare(self, all_prices):
            self.next = {s: (f.close.shift(-1) / f.close - 1).to_dict() for s, f in all_prices.items()}

        def on_bars(self, date, bars):
            return {max(bars, key=lambda s: self.next[s][date] if self.next[s][date] == self.next[s][date] else -9): 1.0}

    cheat = multi.validate(Oracle, frames(ws), quick)
    assert cheat["failed"] == ["causality"]
    honest = multi.validate(strategy.get(ws, "CrossMomentum"), frames(ws), quick)
    assert honest["checks"][0]["status"] == "pass" and [c["check"] for c in honest["checks"]] == list(multi.CHECKS)


class NoisePicker(multi.MultiStrategy):
    """No skill: picks a market at random every few bars; the grid only changes the dice."""

    params = {"seed": 0}
    grid = {"seed": list(range(8))}

    def setup(self):
        self.rng, self.count, self.choice = np.random.default_rng(self.p["seed"]), 0, {}

    def on_bars(self, date, bars):
        if self.count % 10 == 0:
            self.choice = {sorted(bars)[self.rng.integers(len(bars))]: 1.0}
        self.count += 1
        return self.choice


def test_multi_battery_rejects_luck_and_reports_every_check(ws, quick):
    report = multi.validate(NoisePicker, frames(ws), quick)
    found = {c["check"]: c for c in report["checks"]}
    assert report["verdict"] == "rejected", report
    assert found["deflated_sharpe"]["trials"] == 8 and found["overfitting"]["splits"] == 924
    assert 0 <= found["perturbed_prices"]["share_positive"] <= 1


class Follower(multi.MultiStrategy):
    """Holds b after a rose: right only if b really follows a."""

    def setup(self):
        self.previous = None

    def on_bars(self, date, bars):
        rose = self.previous is not None and bars["a"].close > self.previous
        self.previous = bars["a"].close
        return {"b": 1.0} if rose else {}


def test_a_real_link_between_markets_survives_the_multi_battery(quick):
    rng = np.random.default_rng(12)
    leader = rng.normal(0, 0.02, 1500)
    follower = rng.normal(0, 0.008, 1500)
    follower[2:] += 0.6 * leader[:-2]  # b moves two bars after a: still tradable with a next-bar fill
    follower[1:] += 0.6 * leader[:-1]
    pair = {"a": make_prices(100 * np.exp(np.cumsum(leader))), "b": make_prices(100 * np.exp(np.cumsum(follower)))}
    found = {c["check"]: c["status"] for c in multi.validate(Follower, pair, quick)["checks"]}
    for name in ("causality", "random_timing", "perturbed_prices", "out_of_sample"):
        assert found[name] == "pass", found


def test_multi_cheater_skips_all_other_checks(ws, quick):
    class Future(multi.MultiStrategy):
        def prepare(self, all_prices):
            self.up = {s: (f.close.shift(-1) > f.close).to_dict() for s, f in all_prices.items()}

        def on_bars(self, date, bars):
            return {s: 0.3 for s in bars if self.up[s][date]}

    report = multi.validate(Future, frames(ws), quick)
    assert report["failed"] == ["causality"] and [c["status"] for c in report["checks"][1:]] == ["skipped"] * 7


def test_stops_on_several_markets_are_refused_not_ignored(ws):
    class Stopped(NoisePicker):
        stop_loss = 0.1

    with pytest.raises(Exception, match="not supported"):
        multi.run(frames(ws), Stopped())


def test_unknown_market_in_an_answer_is_explained(ws):
    class Typo(multi.MultiStrategy):
        def on_bars(self, date, bars):
            return {"NOPE": 1.0}

    with pytest.raises(Exception, match="unknown markets"):
        multi.run(frames(ws), Typo())


# ---------- parameter search on several markets ----------
def test_multi_search_never_looks_after_the_split(ws):
    from backproof import optimize, validate
    cls, base = strategy.get(ws, "CrossMomentum"), frames(ws)
    cut = validate.split_point(base["DEMO_A"], ws.config)
    changed = {s: f.copy() for s, f in base.items()}
    for s in changed:
        changed[s].loc[cut:, ["open", "high", "low", "close"]] *= np.linspace(1, 0.4 if s == "DEMO_C" else 1.8, len(changed[s].loc[cut:]))[:, None]
    a, b = optimize.optimize(cls, base, ws.config), optimize.optimize(cls, changed, ws.config)
    assert a["combinations"] == 6 and [r["params"] for r in a["top"]] == [r["params"] for r in b["top"]]
    assert a["top"][0]["out_of_sample"] != b["top"][0]["out_of_sample"]


def test_multi_walk_forward_choices_use_only_the_past(ws):
    from backproof import optimize
    cls, base = strategy.get(ws, "CrossMomentum"), frames(ws)
    changed = {s: f.copy() for s, f in base.items()}
    changed["DEMO_B"].iloc[1500:, :4] *= 3
    a, b = optimize.walk_forward(cls, base, ws.config)[0], optimize.walk_forward(cls, changed, ws.config)[0]
    day = str(base["DEMO_A"].index[1500].date())
    kept = [i for i, w in enumerate(a["windows"]) if w["to"] < day]
    assert kept and all(a["windows"][i] == b["windows"][i] for i in kept)
    assert a["windows"] != b["windows"]
