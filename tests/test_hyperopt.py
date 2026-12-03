"""The settings search: reproducible, honest about what it tried, and never handing the strategy an exit it would refuse."""
import random
from collections import deque

import numpy as np
import pandas as pd
import pytest

from backproof import engine, hyperopt, trades
from backproof.strategy import Strategy
from backproof.trades import Settings
from backproof.workspace import UsageError

RULES = Settings(cash=1000.0, fee=0.001, slippage=0.0, max_open=2, stake=100.0, roi=[], stoploss=None, trailing=False, positive=None, offset=0.0,
                 only_offset=False)


class Toy(Strategy):
    params = {"n": 5, "m": 1}
    grid = {"n": [3, 5, 8, 13], "m": [1, 2]}

    def setup(self):
        if self.p["m"] == 2 and self.p["n"] == 13:
            raise ValueError("this pair of settings is not allowed")
        self.closes = deque(maxlen=self.p["n"])

    def on_bar(self, bar):
        self.closes.append(bar.close)
        return 1.0 if len(self.closes) == self.closes.maxlen and bar.close > sum(self.closes) / len(self.closes) else 0.0


def frames(seed=3, n=400):
    out = {}
    for k, name in enumerate(("A/B", "C/D")):
        rng = np.random.default_rng(seed + k)
        close = 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, n)))
        opening = np.r_[close[0], close[:-1]]
        index = pd.date_range("2024-01-01", periods=n, freq="D", name="date")
        out[name] = pd.DataFrame({"open": opening, "high": np.maximum(opening, close) * 1.01, "low": np.minimum(opening, close) * 0.99, "close": close,
                                  "volume": 1.0}, index=index)
    return out


def build(cls, params):
    return cls(**params)


def rules_of(strategy):
    return trades.exit_rules(strategy, 100.0, 2, 1000.0, 0.001, 0.0)


def run(seed=0, epochs=30, spaces=("buy", "roi", "stoploss", "trailing"), loss="SharpeHyperOptLoss", min_trades=3, early_stop=0, jobs=1):
    return hyperopt.search(Toy, frames(), build, rules_of, 365.25, 1440, hyperopt.expand_spaces(spaces), epochs, loss, min_trades, seed, None, early_stop, jobs=jobs)


def test_the_same_seed_gives_the_same_epochs():
    a, b, c = run(1), run(1), run(2)
    assert a == b and a != c and len(a) == 30


def test_no_candidate_is_tried_twice_and_the_strategys_refusals_are_skipped():
    done = run(0, epochs=60, spaces=("buy",))
    keys = [repr(sorted(e.params.items())) for e in done]
    assert len(keys) == len(set(keys)) and {"n": 13, "m": 2} not in [e.params for e in done]
    assert len(done) <= 7  # only 7 allowed combinations exist: the search stops when it runs out


def test_every_exit_drawn_is_accepted_by_the_strategy_and_roi_only_falls_with_time():
    space = hyperopt.Space(Toy, ["buy", "roi", "stoploss", "trailing"], 1440)
    rng = random.Random(5)
    for _ in range(300):
        params, exits = space.draw(rng)
        strategy = hyperopt.with_exits(Toy, exits)()  # the exits alone must always be accepted
        assert -0.35 <= strategy.stoploss <= -0.02
        values = [v for _, v in sorted((int(k), v) for k, v in strategy.minimal_roi.items())]
        assert values == sorted(values, reverse=True) and list(strategy.minimal_roi)[0] == "0"
        if strategy.trailing_stop:
            assert strategy.trailing_stop_positive_offset >= strategy.trailing_stop_positive
        mutated = space.mutate(params, exits, rng)
        hyperopt.with_exits(Toy, mutated[1])()
        assert set(mutated[0]) == set(params)


def test_fewer_trades_than_wanted_is_worse_than_any_run_with_enough():
    done = run(0, epochs=20, spaces=("buy",), min_trades=10_000)
    assert all(e.loss >= hyperopt.LARGE - 1000 for e in done)
    real = run(0, epochs=20, spaces=("buy",), min_trades=1)
    assert min(e.loss for e in real) < 100 and all(e.trades >= 1 or e.loss >= hyperopt.LARGE - 1 for e in real)


def result_with(profit_curve, trades_list):
    index = pd.date_range("2024-01-01", periods=len(profit_curve), freq="D")
    equity = pd.Series(profit_curve, index=index)
    return trades.Result(trades_list, [], equity, {"no_slot": 0, "no_cash": 0}, index[0])


def trade(profit):
    return trades.Trade("A/B", 1, pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-02"), 100, 101, 1, 100, 0, profit, profit / 100, "roi", 1440)


@pytest.mark.parametrize("name", list(hyperopt.LOSSES))
def test_a_better_result_has_a_smaller_loss(name):
    rng = np.random.default_rng(0)
    noise = rng.normal(0, 3, 200)
    good = result_with(1000 + np.cumsum(noise + 2.0), [trade(5.0)] * 30)
    bad = result_with(1000 + np.cumsum(noise - 2.0), [trade(-5.0)] * 30)
    assert hyperopt.loss_of(name, good, RULES, 365.25, 5)[0] < hyperopt.loss_of(name, bad, RULES, 365.25, 5)[0]


def test_unknown_names_are_refused():
    with pytest.raises(UsageError, match="unknown loss"):
        hyperopt.loss_of("Fancy", result_with([1000, 1001], []), RULES, 365.25, 0)
    with pytest.raises(UsageError, match="unknown space"):
        hyperopt.expand_spaces(["sellx"])
    assert hyperopt.expand_spaces(["all"]) == ["buy", "protection", "roi", "sell", "stoploss", "trades", "trailing"]
    assert hyperopt.expand_spaces(None) == ["buy", "roi", "sell", "stoploss", "trailing"] and hyperopt.expand_spaces(["enter", "exit"]) == ["buy", "sell"]
    with pytest.raises(UsageError, match="nothing to search"):
        hyperopt.Space(type("Plain", (Strategy,), {"on_bar": lambda self, bar: 0}), ["buy"], 1440)
    with pytest.raises(UsageError, match="needs a stoploss"):
        hyperopt.Space(Toy, ["trailing"], 1440)


def test_early_stop_ends_the_search_after_a_stretch_without_progress():
    long = run(3, epochs=60, spaces=("roi", "stoploss"), min_trades=1)
    short = run(3, epochs=60, spaces=("roi", "stoploss"), min_trades=1, early_stop=5)
    assert len(short) < len(long) and short == long[:len(short)]


def test_the_luck_check_is_a_probability_and_needs_enough_candidates():
    done = run(0, epochs=25, spaces=("roi", "stoploss"), min_trades=1)
    best = min(done, key=lambda e: e.loss)
    result = trades.run(frames(), lambda p: hyperopt.with_exits(Toy, best.exits)(**best.params), rules_of(hyperopt.with_exits(Toy, best.exits)(**best.params)))
    found = hyperopt.luck_check(done, 365.25, result.equity)
    assert found is not None and 0 <= found["probability"] <= 1 and found["candidates"] >= 20
    assert hyperopt.luck_check(done[:1], 365.25, result.equity) is None


def test_parallel_workers_run_the_same_kind_of_search_and_are_repeatable():
    import sys
    if not sys.platform.startswith("linux"):
        pytest.skip("workers are forked on Linux only")
    one = run(jobs=1)
    two_a, two_b = run(jobs=3), run(jobs=3)
    assert [e.params for e in two_a] == [e.params for e in two_b] and [e.loss for e in two_a] == [e.loss for e in two_b]  # same seed and jobs: same epochs
    assert len(two_a) == len(one) and one[0].params == two_a[0].params  # the first draws do not depend on the workers


# ---- the spaces, losses and exports added to match Freqtrade ----
def test_parameters_are_searched_in_the_space_they_were_declared_in():
    from backproof.freqtrade_compat import IStrategy, IntParameter

    class P(IStrategy):
        stoploss = -0.1
        a = IntParameter(1, 9, default=4, space="buy")
        b = IntParameter(1, 9, default=4, space="sell")
        c = IntParameter(1, 9, default=4, space="protection")
    rng = random.Random(1)
    for spaces, names in ((["buy"], {"a"}), (["sell"], {"b"}), (["protection"], {"c"}), (["buy", "sell"], {"a", "b"})):
        assert set(hyperopt.Space(P, spaces, 1440).draw(rng)[0]) == names
    assert "max_open_trades" in hyperopt.Space(Toy, ["buy", "trades"], 1440).draw(rng)[1]
    assert trades.exit_rules(hyperopt.with_exits(Toy, {"max_open_trades": 5})(), 100.0, 2, 1000.0, 0.0, 0.0).max_open == 5


@pytest.mark.parametrize("name", ["SharpeHyperOptLossDaily", "SortinoHyperOptLossDaily", "ShortTradeDurHyperOptLoss", "MaxDrawDownRelativeHyperOptLoss",
                                  "MaxDrawDownPerPairHyperOptLoss", "MultiMetricHyperOptLoss"])
def test_the_other_losses_give_a_finite_number_and_prefer_the_better_account(name):
    frames_ = frames()
    rules = trades.exit_rules(Toy(), 100.0, 2, 1000.0, 0.001, 0.0)
    good = trades.run(frames_, lambda p: Toy(n=3, m=1), rules)
    value, stat, metrics = hyperopt.loss_of(name, good, rules, 365.25, 3)
    assert np.isfinite(value) and metrics is not None
    value_few, _, _ = hyperopt.loss_of(name, good, rules, 365.25, 10_000)
    assert value_few > 1e5  # too few trades: worse than anything


def test_a_loss_of_your_own_is_used_by_name():
    class Mine(hyperopt.HyperOptLoss):
        def loss(self, trades, equity, metrics, stats):
            return 7.0
    rules = trades.exit_rules(Toy(), 100.0, 2, 1000.0, 0.001, 0.0)
    result = trades.run(frames(), lambda p: Toy(n=3, m=1), rules)
    assert hyperopt.loss_of("Mine", result, rules, 365.25, 1, {"Mine": Mine()})[0] == 7.0
    with pytest.raises(UsageError, match="Mine"):
        hyperopt.loss_of("Other", result, rules, 365.25, 1, {"Mine": Mine()})
