"""The validation battery for the multi-pair backtest: the same eight checks as `validate`, run on the whole account.

Causality is checked on the decisions of every pair, costs on the account, random timing by shifting every pair's decisions in time
together (exits stay as the strategy sets them), noise on each pair separately, the later data against buying and holding the pairs
equally, and the deflated Sharpe ratio and the probability of overfitting on the grid of the strategy, run as multi-pair backtests.
Finer data for stops is not used here: `fill_detail` is not applicable.
"""
import numpy as np
import pandas as pd

from backproof import engine, trades
from backproof.quant import stats
from backproof.strategy import Strategy
from backproof.multi import CHECKS
from backproof.validate import (build, check, clean_returns, combinations, judge_deflated, judge_gates, judge_perturbation, note, plain_verdict, track_figures, judge_overfitting, judge_timing, periods_of, split_point)
from backproof.workspace import UsageError

MAX_VARIANTS = 100


def replaying(cls, answers):
    """A strategy class that repeats given decisions for each pair and keeps the exit settings of `cls`."""
    attributes = {n: getattr(cls, n) for n in trades.EXIT_ATTRIBUTES}

    class Replay(Strategy):
        def __init__(self, decisions):
            super().__init__()
            self.decisions = iter(decisions)

        def on_bar(self, bar):
            return next(self.decisions)

    for name, value in attributes.items():
        setattr(Replay, name, value)
    return lambda pair: Replay(answers[pair])


def account(frames, factory, rules, start):
    return trades.run(frames, factory, rules, start)


def validate(cls, params, frames, rules, start, config, recorded=None, progress=None):
    """Returns what `validate` returns for one market, with the pairs added."""
    params = {**cls.params, **(params or {})}
    pairs = list(frames)
    rng = np.random.default_rng(config["seed"])
    settings = config["validate"]
    union = frames[pairs[0]].index
    for f in frames.values():
        union = union.union(f.index)
    if len(union) < 100:
        raise UsageError("validation needs at least 100 bars")
    periods = periods_of(frames[pairs[0]], config)
    build_one = lambda p: cls(**params)  # noqa: E731
    base = account(frames, build_one, rules, start)

    def sharpe(result):
        return engine.metrics(result.equity, periods)["sharpe"]

    # causality: the decisions of every pair
    note(progress, "causality")
    flawed = None
    for pair in pairs:
        found = trades.causality(lambda pair=pair: trades._named(cls(**params), pair), frames[pair], config, np.random.default_rng(config["seed"]))
        if found["status"] == "fail":
            flawed = check("causality", "fail", f"{pair}: {found['summary']}")
            break
    checks = [flawed or check("causality", "pass", f"decisions of {len(pairs)} pair(s) never depended on later data")]
    if flawed:
        checks += [check(n, "skipped", "figures are meaningless while the strategy fails the causality check") for n in CHECKS[1:]]
    else:
        # costs
        note(progress, "costs")
        values = {}
        for m in (0, 1, 2, 3):
            equity = account(frames, build_one, rules._replace(fee=rules.fee * m, slippage=rules.slippage * m), start).equity
            values[f"x{m}"] = float(equity.iloc[-1] / equity.iloc[0] - 1)
        if values["x1"] <= 0:
            checks.append(check("costs", "fail", f"loses money at the configured costs ({values['x1']:+.1%})", returns=values))
        elif values["x2"] <= 0:
            checks.append(check("costs", "fail", f"profit disappears when costs double ({values['x1']:+.1%} to {values['x2']:+.1%})", returns=values))
        else:
            checks.append(check("costs", "pass", f"still profitable with doubled costs ({values['x2']:+.1%}, {values['x1']:+.1%} as configured)", returns=values))
        note(progress, "fill_detail")
        checks.append(check("fill_detail", "n/a", "stops and targets are tested stop first inside a bar; finer data is not used with several pairs"))
        # random timing
        note(progress, "random_timing")
        answers = {p: trades.decisions(trades._named(cls(**params), p), frames[p]) for p in pairs}
        if all(np.ptp(a) == 0 for a in answers.values()):
            checks.append(check("random_timing", "fail", "the positions never change: there is no timing to tell apart from luck"))
        else:
            n = min(len(a) for a in answers.values())
            margin, runs = max(n // 20, 1), settings["random_runs"]
            shifts = rng.integers(margin, n - margin, runs)
            others = np.array([sharpe(account(frames, replaying(cls, {p: np.roll(a, s) for p, a in answers.items()}), rules, start)) for s in shifts])
            copies = np.array([all(np.array_equal(np.roll(a, s), a) for a in answers.values()) for s in shifts])
            timing = judge_timing(sharpe(base), others, copies, config)
            from backproof import charts
            checks.append({**timing, "distribution": charts.histogram(others)})
        # noise
        note(progress, "perturbed_prices")
        runs = settings["perturbations"]
        noisy = [account({p: stats.perturb(f, settings["noise"], rng) for p, f in frames.items()}, build_one, rules, start).equity for _ in range(runs)]
        values = np.array([engine.metrics(e, periods)["sharpe"] for e in noisy])
        found = judge_perturbation(values, sharpe(base), runs, config)  # no block resampling here: the pairs do not share their dates
        checks.append(found)
        # the later data
        note(progress, "out_of_sample")
        cut = split_point(pd.DataFrame(index=union), config)
        later = account(frames, build_one, rules, max(pd.Timestamp(cut), pd.Timestamp(start) if start is not None else cut))
        mine = engine.metrics(later.equity, periods)["sharpe"]
        held = pd.concat([f.close.pct_change() for f in frames.values()], axis=1).loc[cut:].mean(axis=1).fillna(0.0)
        hold = engine.metrics(rules.cash * (1 + held).cumprod(), periods)["sharpe"]
        status, text = ("fail", "no positive risk-adjusted return") if mine <= 0 else (
            ("warn", "positive, but below buying and holding") if mine < hold else ("pass", "positive and not below buying and holding"))
        checks.append(check("out_of_sample", status, f"from {cut:%Y-%m-%d}: {text} (Sharpe {mine:.2f} against {hold:.2f} for buying and holding the pairs equally)",
                            sharpe=mine, buy_and_hold=hold))
        # the variants of the grid
        note(progress, "deflated_sharpe")
        variants = [c for c in combinations(cls.grid, cls.params) if _allowed(cls, c)]
        if len(variants) > MAX_VARIANTS:
            raise UsageError(f"the grid has {len(variants)} combinations: validating it as several pairs runs each of them; keep it to {MAX_VARIANTS} or fewer")
        train = {p: f[f.index < cut] for p, f in frames.items()}
        trial = [account(train, lambda p, c=c: cls(**c), rules, start) for c in variants]
        sharpes = [engine.metrics(t.equity, periods)["sharpe"] / np.sqrt(periods) for t in trial]
        chosen = account(train, build_one, rules, start).equity
        checks.append(judge_deflated(engine.returns(chosen), sharpes, config, periods, len(variants), cut, bool(cls.grid), recorded))
        note(progress, "overfitting")
        if cls.grid:
            returns = np.column_stack([clean_returns(account(frames, lambda p, c=c: cls(**c), rules, start).equity) for c in variants])
            checks.append(judge_overfitting(returns, len(variants), config, periods))
        else:
            checks.append(check("overfitting", "n/a", "no grid declared: there is no choice among variants to test"))
    failed = [c["check"] for c in checks if c["status"] == "fail"]
    if checks[0]["status"] == "fail":
        gates, figures = judge_gates(config, 0, 0, 0, checks[-1], skipped="figures are meaningless while the strategy fails the causality check"), {}
    else:  # holding the pairs equally, bought once: fee and slippage paid once
        held = pd.concat([f.close.pct_change() for f in frames.values()], axis=1).mean(axis=1).fillna(0.0)
        hold = float((1 + held).prod() * (1 - rules.fee) * (1 - rules.slippage) - 1)
        gates = judge_gates(config, len(base.trades), float(base.equity.iloc[-1] / base.equity.iloc[0] - 1), hold,
                            next(c for c in checks if c["check"] == "out_of_sample"), equity=base.equity, periods=periods)
        figures = track_figures(base.equity, periods, trades=len(base.trades))
    result = {"strategy": cls.__name__, "params": params, "mode": "pairs", "pairs": pairs, "start": str(base.equity.index[1].date()),
              "end": str(base.equity.index[-1].date()), "verdict": "rejected" if failed else "not rejected", "failed": failed, "checks": checks,
              "gates": gates, "figures": figures}
    result["summary"] = plain_verdict(result, cls.__name__)
    return result, base


def _allowed(cls, c):
    return build(cls, c) is not None
