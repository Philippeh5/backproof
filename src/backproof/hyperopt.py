"""Searching settings for the multi-pair backtest: the settings of a strategy (its `grid`) and its exits (roi, stoploss, trailing).

The search is random, then it refines around the best candidates, and it is seeded: the same seed and the same data give the same
epochs. Every epoch is run on the first part of the period only; the best ones are then run on the part that did not choose them,
and the number of candidates tried is shown next to the result, because the best of many always looks good.
"""
import math
import random
from collections import namedtuple

import numpy as np

from backproof import engine, trades
from backproof.quant import stats
from backproof.workspace import UsageError

SPACES = ("default", "all", "buy", "roi", "stoploss", "trailing")
DEFAULT_SPACES = ("buy", "roi", "stoploss")
LOSSES = {
    "OnlyProfitHyperOptLoss": "minus the profit in money",
    "SharpeHyperOptLoss": "minus the Sharpe ratio of the account",
    "SortinoHyperOptLoss": "minus the Sortino ratio of the account",
    "CalmarHyperOptLoss": "minus the Calmar ratio (growth per year over the worst fall)",
    "MaxDrawDownHyperOptLoss": "the worst fall of the account, as a fraction",
    "ProfitDrawDownHyperOptLoss": "minus the return divided by (the worst fall + 1%)",
}
LARGE = 1e6
Epoch = namedtuple("Epoch", "number params exits loss trades profit sharpe max_drawdown")


def expand_spaces(spaces):
    names = list(spaces or ["default"])
    bad = [s for s in names if s not in SPACES]
    if bad:
        raise UsageError(f"unknown space {', '.join(bad)}: {', '.join(SPACES)}. Spaces such as sell, enter, exit, protection and trades are not supported yet")
    out = set()
    for s in names:
        out |= set(DEFAULT_SPACES) if s == "default" else {"buy", "roi", "stoploss", "trailing"} if s == "all" else {s}
    return sorted(out)


def loss_of(name, result, rules, periods, trades_wanted):
    """Smaller is better. A run with fewer trades than wanted is worse than any run with enough."""
    if name not in LOSSES:
        raise UsageError(f"unknown loss {name!r}: {', '.join(LOSSES)}")
    stat = trades.trade_stats(result.trades)
    if stat["closed_trades"] < trades_wanted:
        return LARGE - stat["closed_trades"], stat, None
    m = engine.metrics(result.equity, periods)
    drawdown = abs(m["max_drawdown"])
    value = {"OnlyProfitHyperOptLoss": -stat["profit"], "SharpeHyperOptLoss": -m["sharpe"], "SortinoHyperOptLoss": -m["sortino"],
             "CalmarHyperOptLoss": -(m["calmar"] or 0.0), "MaxDrawDownHyperOptLoss": drawdown,
             "ProfitDrawDownHyperOptLoss": -(m["return"] / (drawdown + 0.01))}[name]
    return float(value), stat, m


class Space:
    """What can be drawn for each setting, and how a candidate is changed a little."""

    def __init__(self, cls, spaces, bar_minutes):
        self.grid = dict(cls.grid) if "buy" in spaces else {}
        self.parts, self.bar = set(spaces) - {"buy"}, bar_minutes
        if not self.grid and not self.parts:
            raise UsageError(f"{cls.__name__} declares no grid and no exit space was asked for: nothing to search")
        if "trailing" in self.parts and "stoploss" not in self.parts and cls.stoploss is None:
            raise UsageError("the trailing space needs a stoploss: add the stoploss space, or set `stoploss` on the strategy")

    def draw(self, rng):
        params = {k: rng.choice(v) for k, v in self.grid.items()}
        exits = {}
        if "stoploss" in self.parts:
            exits["stoploss"] = -round(rng.uniform(0.02, 0.35), 3)
        if "roi" in self.parts:
            exits["minimal_roi"] = self.roi(rng)
        if "trailing" in self.parts:
            on = rng.random() < 0.7
            exits["trailing_stop"] = on
            if on:
                positive = round(rng.uniform(0.01, 0.15), 3)
                exits["trailing_stop_positive"] = positive
                exits["trailing_stop_positive_offset"] = round(positive + rng.uniform(0.0, 0.1), 3)
                exits["trailing_only_offset_is_reached"] = rng.random() < 0.5
        return params, exits

    def roi(self, rng):
        steps = [0] + [rng.randint(1, 20) * self.bar for _ in range(3)]
        minutes = list(np.cumsum(steps))
        profits = [round(rng.uniform(0.0, 0.04), 3)]
        for _ in range(3):
            profits.append(round(profits[-1] + rng.uniform(0.0, 0.06), 3))
        return {str(int(m)): p for m, p in zip(minutes, reversed(profits))}

    def mutate(self, params, exits, rng):
        """Change one or two things in a candidate; the rest stays."""
        params, exits = dict(params), dict(exits)
        fresh_params, fresh_exits = self.draw(rng)
        keys = [("p", k) for k in params] + [("e", k) for k in fresh_exits]
        for kind, k in rng.sample(keys, min(len(keys), rng.choice([1, 1, 2]))) if keys else []:
            if kind == "p":
                options = self.grid[k]
                i = options.index(params[k])
                params[k] = options[max(0, min(len(options) - 1, i + rng.choice([-1, 1])))] if len(options) > 1 else params[k]
            elif k in ("stoploss", "minimal_roi") or k.startswith("trailing"):
                exits[k] = fresh_exits[k]
                if k == "trailing_stop" and not fresh_exits[k]:
                    for extra in ("trailing_stop_positive", "trailing_stop_positive_offset", "trailing_only_offset_is_reached"):
                        exits.pop(extra, None)
        if "trailing" in self.parts:  # the trailing settings only go together
            if not exits.get("trailing_stop"):
                exits = {k: v for k, v in exits.items() if not k.startswith("trailing_stop_") and k != "trailing_only_offset_is_reached"}
                exits["trailing_stop"] = False
            elif "trailing_stop_positive" not in exits:
                exits.update({k: v for k, v in self.draw(rng)[1].items() if k.startswith("trailing")} or {"trailing_stop": False})
                if not exits.get("trailing_stop"):
                    exits = {k: v for k, v in exits.items() if not k.startswith("trailing_stop_") and k != "trailing_only_offset_is_reached"}
        return params, exits


def with_exits(cls, exits):
    """The strategy class with the exit settings of a candidate; the strategy itself checks them."""
    return type(cls.__name__, (cls,), dict(exits)) if exits else cls


_CTX = {}


def _evaluate(task):
    """One candidate. Runs in this process, or in a forked worker that inherited `_CTX`."""
    exits, params = task
    c = _CTX
    sub = with_exits(c["cls"], exits)
    probe = c["build"](sub, params)
    result = trades.run(c["frames"], lambda pair: c["build"](sub, params), c["rules_of"](probe), c["start"])
    return loss_of(c["loss"], result, c["rules_of"](probe), c["periods"], c["min_trades"])


def search(cls, frames, build, rules_of, periods, bar_minutes, spaces, epochs, loss, min_trades, seed, start, early_stop=0, say=None, jobs=1):
    """Run the epochs. `build(strategy class, params)` gives one strategy (and raises ValueError for a combination it refuses);
    `rules_of(strategy)` gives the trade settings of a strategy. With `jobs` > 1 (Linux), candidates are drawn `jobs` at a time and run in parallel:
    the same seed and the same `jobs` give the same epochs."""
    import sys
    if jobs > 1 and not sys.platform.startswith("linux"):
        raise UsageError("--jobs above 1 needs Linux (it forks the search workers)")
    _CTX.update(cls=cls, frames=frames, build=build, rules_of=rules_of, periods=periods, loss=loss, min_trades=min_trades, start=start)
    rng, space = random.Random(seed), Space(cls, spaces, bar_minutes)
    seen, done = {}, []
    random_epochs = max(epochs * 2 // 5, 1)
    best_at, tried = 0, 0
    pool = None
    if jobs > 1:
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor
        pool = ProcessPoolExecutor(jobs, mp_context=multiprocessing.get_context("fork"))
    try:
        while len(done) < epochs and tried < epochs * 20:
            batch = []
            while len(batch) < min(jobs, epochs - len(done)) and tried < epochs * 20:
                tried += 1
                if len(done) < random_epochs or not done:
                    params, exits = space.draw(rng)
                else:
                    pool_best = sorted(done, key=lambda e: e.loss)[:5]
                    parent = rng.choice(pool_best)
                    params, exits = space.mutate(parent.params, parent.exits, rng)
                key = repr((sorted(params.items()), sorted(exits.items(), key=lambda kv: kv[0])))
                if key in seen:
                    continue
                seen[key] = True
                try:
                    build(with_exits(cls, exits), params)
                except ValueError:  # a combination the strategy refuses (its setup, or an exit rule that does not fit)
                    continue
                batch.append((params, exits))
            if not batch:
                break
            answers = list(pool.map(_evaluate, [(e, p) for p, e in batch])) if pool else [_evaluate((e, p)) for p, e in batch]
            for (params, exits), (value, stat, metrics) in zip(batch, answers):
                epoch = Epoch(len(done) + 1, params, exits, value, stat["closed_trades"], stat["profit"], None if metrics is None else metrics["sharpe"],
                              None if metrics is None else metrics["max_drawdown"])
                done.append(epoch)
                if say:
                    say(epoch)
                if value < min(e.loss for e in done[:-1] or [epoch]) or len(done) == 1:
                    best_at = len(done)
            if early_stop and len(done) - best_at >= early_stop:
                break
    finally:
        if pool:
            pool.shutdown()
    if not done:
        raise UsageError("no valid candidate was found: the strategy refuses every combination drawn")
    return done


def luck_check(epochs, periods, best_equity):
    """Probability that the best candidate beats what the best of that many unskilled ones would show (deflated Sharpe ratio)."""
    sharpes = [e.sharpe / math.sqrt(periods) for e in epochs if e.sharpe is not None]
    returns = best_equity.pct_change().dropna().to_numpy()
    if len(sharpes) < 2 or len(returns) < 30 or returns.std() < 1e-12:
        return None
    probability, bar = stats.deflated_sharpe(returns, sharpes)
    return {"probability": probability, "luck_sharpe": float(bar * math.sqrt(periods)), "candidates": len(sharpes)}
