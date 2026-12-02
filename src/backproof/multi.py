"""Strategies on several markets at once.

A MultiStrategy receives, bar after bar, the finished bar of every market and answers with the share of the account to hold in
each (negative for short). The sizes are scaled down if their absolute sum exceeds 1. Orders fill at the next bar's open.
"""
from collections import namedtuple

import numpy as np
import pandas as pd

from backproof import charts, data, engine
from backproof.quant import stats
from backproof.strategy import Strategy
from backproof.workspace import UsageError

Result = namedtuple("Result", "equity targets trades fees")
FIELDS = ("open", "high", "low", "close", "volume")
CHECKS = ("causality", "costs", "fill_detail", "random_timing", "perturbed_prices", "out_of_sample", "deflated_sharpe", "overfitting")


class MultiStrategy(Strategy):
    """Subclass and write `on_bars(date, bars) -> {symbol: share}`, with `bars[symbol].close` and so on."""

    multi = True

    def on_bars(self, date, bars):
        raise UsageError(f"{type(self).__name__} has no on_bars method")

    def on_bar(self, bar):
        raise UsageError(f"{type(self).__name__} trades several markets: pass --symbols A B C")


def align(frames):
    """Common dates of several price tables."""
    data.check_together(frames)
    index = None
    for frame in frames.values():
        index = frame.index if index is None else index.intersection(frame.index)
    if index is None or len(index) < 2:
        raise UsageError("the markets have fewer than two dates in common")
    return {symbol: frame.loc[index] for symbol, frame in frames.items()}


def run(frames, strategy, cash=10_000.0, fee=0.001, slippage=0.0005, trade_from=None):
    from backproof import trades as pairs_mode
    pairs_mode.refuse_pairs_only(strategy)
    if strategy.stop_loss or strategy.take_profit:
        raise UsageError("stop_loss and take_profit are not supported on several markets")
    symbols = list(frames)
    first = frames[symbols[0]]
    strategy.prepare({s: f.copy() for s, f in frames.items()})
    values = np.stack([frames[s][list(FIELDS)].to_numpy() for s in symbols], axis=1)  # (bars, markets, fields)
    start = None if trade_from is None else pd.Timestamp(trade_from)
    units, asked, pending = np.zeros(len(symbols)), np.zeros(len(symbols)), None
    equity, targets, trades, paid = [], [], 0, 0.0
    for i, date in enumerate(first.index):
        opening, closing = values[i, :, 0], values[i, :, 3]
        if pending is not None:  # 1. fill the previous decision at today's open
            total = max(cash + units @ opening, 0.0)
            delta = pending * total / opening - units
            price = opening * (1 + slippage * np.sign(delta))
            if np.all(pending >= 0):  # long only: sell first, then never spend more than the cash left
                cash_after_sales = cash + np.sum(-np.minimum(delta, 0) * price * (1 - fee))
                bill = np.sum(np.maximum(delta, 0) * price * (1 + fee))
                if bill > max(cash_after_sales, 0.0):
                    delta = np.where(delta > 0, delta * max(cash_after_sales, 0.0) / bill, delta)
            cost = np.sum(np.abs(delta) * price) * fee
            cash -= delta @ price + cost
            units = units + delta
            paid += cost
            trades += int((np.abs(delta) > 1e-12).sum())
            pending = None
        value = cash + units @ closing  # 2. mark to market
        if value <= 0:
            cash, units, value = 0.0, np.zeros(len(symbols)), 0.0
        equity.append(value)
        bars = {s: engine.Bar(date, *values[i, k]) for k, s in enumerate(symbols)}
        answer = strategy.on_bars(date, bars) or {}
        unknown = set(answer) - set(symbols)
        if unknown:
            raise UsageError(f"the strategy answered for unknown markets: {', '.join(sorted(map(str, unknown)))}")
        wanted = np.nan_to_num(np.array([float(answer.get(s, 0.0)) for s in symbols]), posinf=0.0, neginf=0.0)
        gross = np.abs(wanted).sum()
        if gross > 1:
            wanted = wanted / gross
        if start is not None and date < start:
            wanted = np.zeros(len(symbols))
        targets.append(wanted)
        if not np.allclose(wanted, asked):
            asked = pending = wanted
    series = pd.Series(equity, index=first.index)
    table = pd.DataFrame(targets, index=first.index, columns=symbols)
    if start is not None:
        series, table = series.loc[start:], table.loc[start:]
    return Result(series, table, int(trades), float(paid))


class Replay(MultiStrategy):
    def __init__(self, table):
        super().__init__()
        self.rows = iter(table.to_numpy())
        self.symbols = list(table.columns)

    def on_bars(self, date, bars):
        return dict(zip(self.symbols, next(self.rows)))


def validate(cls, frames, config, params=None):
    """The same battery as for one market, applied to a strategy on several."""
    from backproof.validate import (build, check, clean_returns, combinations, costs, judge_deflated, judge_overfitting, judge_timing, periods_of,
                                    split_point)
    params = {**cls.params, **(params or {})}
    first = frames[next(iter(frames))]
    n, periods, settings = len(first), periods_of(first, config), config["validate"]
    if n < 100:
        raise UsageError("validation needs at least 100 common bars")
    rng = np.random.default_rng(config["seed"])
    result = run(frames, cls(**params), **costs(config))

    def causality():
        if not np.allclose(result.targets, run(frames, cls(**params), **costs(config)).targets):
            return check("causality", "fail", "two identical runs gave different decisions: the strategy is not reproducible")
        for k in sorted({int(x) for x in np.linspace(max(n // 5, 2), n - 2, settings["cut_points"])}):
            altered = {}
            for symbol, frame in frames.items():
                changed = frame.copy()
                factor = np.exp(rng.normal(0, 0.2, n - k))
                for column in FIELDS:
                    changed.iloc[k:, changed.columns.get_loc(column)] *= factor
                altered[symbol] = changed
            for how, data in (("removed", {s: f.iloc[:k] for s, f in frames.items()}), ("altered", altered)):
                seen = run(data, cls(**params), **costs(config)).targets.iloc[:k]
                different = ~np.isclose(result.targets.iloc[:k], seen).all(axis=1)
                if different.any():
                    return check("causality", "fail", f"LOOK-AHEAD: the decision of {first.index[int(np.argmax(different))]:%Y-%m-%d} "
                                 f"changes when later data is {how}")
        return check("causality", "pass", "decisions never depended on later data")

    checks = [causality()]
    if checks[0]["status"] == "fail":
        checks += [check(name, "skipped", "figures are meaningless while the strategy fails the causality check") for name in CHECKS[1:]]
    else:
        doubled = run(frames, cls(**params), **costs(config, 2)).equity
        once, twice = (float(e.iloc[-1] / e.iloc[0] - 1) for e in (result.equity, doubled))
        checks.append(check("costs", "pass" if once > 0 and twice > 0 else "fail", f"{once:+.1%} as configured, {twice:+.1%} with doubled costs"))
        checks.append(check("fill_detail", "n/a", "stops and targets are not supported on several markets"))
        table = result.targets
        if np.ptp(table.to_numpy(), axis=0).max() == 0:
            checks.append(check("random_timing", "fail", "the positions never change: there is no timing to tell apart from luck"))
        else:
            real = engine.metrics(result.equity, periods)["sharpe"]
            margin, runs = max(n // 20, 1), settings["random_runs"]
            held, shifts = table.to_numpy(), rng.integers(margin, n - margin, runs)
            others = np.array([engine.metrics(run(frames, Replay(pd.DataFrame(np.roll(held, shift, axis=0), table.index, table.columns)),
                                                  **costs(config)).equity, periods)["sharpe"] for shift in shifts])
            copies = np.array([np.array_equal(np.roll(held, shift, axis=0), held) for shift in shifts])
            checks.append({**judge_timing(real, others, copies, config), "distribution": charts.histogram(others)})
        noise, count = settings["noise"], settings["perturbations"]
        values = np.array([engine.metrics(run({s: stats.perturb(f, noise, rng) for s, f in frames.items()}, cls(**params), **costs(config)).equity,
                                          periods)["sharpe"] for _ in range(count)])  # independent noise on each market
        share = float((values > 0).mean())
        checks.append(check("perturbed_prices", "pass" if share >= settings["min_positive_perturbations"] else "fail",
                            f"Sharpe stays positive on {share:.0%} of {count} noisy histories (median {np.median(values):.2f})",
                            share_positive=share, distribution=charts.histogram(values)))
        cut = split_point(first, config)
        later = engine.metrics(run(frames, cls(**params), trade_from=cut, **costs(config)).equity, periods)["sharpe"]
        tail = {s: f.loc[cut:] for s, f in frames.items()}
        equal = pd.DataFrame(1 / len(frames), index=tail[next(iter(tail))].index, columns=list(frames))
        hold = engine.metrics(run(tail, Replay(equal), **costs(config)).equity, periods)["sharpe"]
        status = "fail" if later <= 0 else "warn" if later < hold else "pass"
        checks.append(check("out_of_sample", status, f"from {cut:%Y-%m-%d}: Sharpe {later:.2f} against {hold:.2f} for equal weights held"))
        train = {s: f.loc[f.index < cut] for s, f in frames.items()}
        allowed = [c for c in combinations(cls.grid, cls.params) if build(cls, c) is not None]
        sharpes = [engine.metrics(run(train, cls(**c), **costs(config)).equity, periods)["sharpe"] / np.sqrt(periods) for c in allowed]
        mine = engine.returns(run(train, cls(**params), **costs(config)).equity)
        checks.append(judge_deflated(mine, sharpes, config, periods, len(allowed), cut, bool(cls.grid)))
        if cls.grid:
            returns = np.column_stack([clean_returns(run(frames, cls(**c), **costs(config)).equity) for c in allowed])
            checks.append(judge_overfitting(returns, len(allowed), config, periods))
        else:
            checks.append(check("overfitting", "n/a", "no grid declared: there is no choice among variants to test"))
    failed = [c["check"] for c in checks if c["status"] == "fail"]
    return {"strategy": cls.__name__, "params": params, "markets": list(frames), "start": str(first.index[0].date()), "end": str(first.index[-1].date()),
            "verdict": "rejected" if failed else "not rejected", "failed": failed, "checks": checks}
