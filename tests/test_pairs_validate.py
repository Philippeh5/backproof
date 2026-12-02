"""The validation battery on the multi-pair account: it must reject what it should and say so in the same eight checks."""
import json

import numpy as np
import pytest

from backproof import pairs_validate, trades
from backproof.strategy import Strategy
from backproof.multi import CHECKS
from backproof.workspace import UsageError

from test_hyperopt import RULES
from test_pairs_backtest import table  # noqa: F401
from test_pairs_cli import pairs, run  # noqa: F401  (the command line fixture)


def frames(seed=0, n=1500, rho=0.35):
    out = {}
    for k, name in enumerate(("A/B", "C/D")):
        rng = np.random.default_rng(seed + k)
        r = np.zeros(n)
        for t in range(1, n):
            r[t] = rho * r[t - 1] + rng.normal(0, 0.01)
        close = 100 * np.exp(np.cumsum(r))
        opening = np.r_[close[0], close[:-1]]
        out[name] = table(list(zip(opening, np.maximum(opening, close) * 1.002, np.minimum(opening, close) * 0.998, close)))
    return out


class Follow(Strategy):
    """Long after a rise, flat after a fall."""

    def setup(self):
        self.last = None

    def on_bar(self, bar):
        up = 1.0 if self.last is not None and bar.close > self.last else 0.0
        self.last = bar.close
        return up


class Peek(Strategy):
    def prepare(self, prices):
        self.up = (prices.close.shift(-1) > prices.close).to_dict()

    def on_bar(self, bar):
        return 1.0 if self.up.get(bar.date) else 0.0


class Grid(Follow):
    params = {"k": 1}
    grid = {"k": [1, 2, 3]}


def config():
    from backproof.workspace import DEFAULTS
    c = {**DEFAULTS, "validate": {**DEFAULTS["validate"], "random_runs": 60, "perturbations": 20, "cut_points": 3}}
    return c


def check_of(report, name):
    return next(c for c in report["checks"] if c["check"] == name)


def run_battery(cls, data, rules=RULES._replace(fee=0.0005, slippage=0.0002, max_open=2, stake=300.0)):
    return pairs_validate.validate(cls, {}, data, rules, None, config())[0]


def test_it_runs_the_same_eight_checks_in_the_same_order():
    report = run_battery(Follow, frames())
    assert [c["check"] for c in report["checks"]] == list(CHECKS) and report["mode"] == "pairs"
    assert check_of(report, "causality")["status"] == "pass" and check_of(report, "fill_detail")["status"] == "n/a"


def test_a_planted_edge_gets_through_and_noise_does_not():
    real = run_battery(Follow, frames(rho=0.35))
    assert check_of(real, "random_timing")["status"] == "pass" and check_of(real, "costs")["status"] == "pass" and check_of(real, "out_of_sample")["status"] != "fail"
    noise = run_battery(Follow, frames(rho=0.0))
    assert noise["verdict"] == "rejected" and noise["failed"]


def test_a_strategy_that_looks_ahead_is_rejected_and_nothing_else_is_believed():
    report = run_battery(Peek, frames())
    assert report["failed"] == ["causality"] and [c["status"] for c in report["checks"][1:]] == ["skipped"] * 7


def test_costs_that_eat_the_profit_fail_the_account():
    report = run_battery(Follow, frames(), RULES._replace(fee=0.02, slippage=0.0, max_open=2, stake=300.0))
    assert check_of(report, "costs")["status"] == "fail" and check_of(report, "costs")["returns"]["x0"] > check_of(report, "costs")["returns"]["x3"]


def test_the_grid_is_judged_as_variants_of_the_account_and_a_huge_one_is_refused():
    report = run_battery(Grid, frames())
    assert check_of(report, "deflated_sharpe")["trials"] == 3 and check_of(report, "overfitting")["status"] in ("pass", "warn", "fail")
    class Huge(Follow):
        params = {"a": 1, "b": 1}
        grid = {"a": list(range(11)), "b": list(range(11))}
    with pytest.raises(UsageError, match="keep it to 100"):
        run_battery(Huge, frames())


def test_exits_of_the_strategy_are_kept_in_the_shifted_runs():
    class WithStop(Follow):
        stoploss = -0.02
    data = frames()
    shifted = pairs_validate.replaying(WithStop, {p: np.ones(len(f)) for p, f in data.items()})("A/B")
    assert shifted.stoploss == -0.02 and shifted.on_bar(None) == 1.0


def test_the_command_runs_it_and_the_exit_code_follows_the_verdict(pairs):
    code, out = run(pairs, "validate", "-s", "Peek", "--pairs", "BTC/USDT", "ETH/USDT", "--stake-amount", "500", "--json")
    found = json.loads(out)
    assert code == 1 and found["mode"] == "pairs" and found["failed"] == ["causality"] and found["pairs"] == ["BTC/USDT", "ETH/USDT"]
    code, out = run(pairs, "validate", "-s", "SmaCross", "--pairs", "BTC/USDT", "ETH/USDT", "--stake-amount", "500", "--max-open-trades", "2", "--json")
    found = json.loads(out)
    assert code in (0, 1) and [c["check"] for c in found["checks"]] == list(CHECKS)
    assert "Each pair's strategy saw only its own bars" in run(pairs, "validate", "-s", "SmaCross", "--pairs", "BTC/USDT", "--stake-amount", "500")[1]
