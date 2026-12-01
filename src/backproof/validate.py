"""The validation battery: each check tries to break a backtest result in a different way.

Passing every check does NOT show that a strategy will make money. Failing one is a reason not to believe its backtest.
"""
import itertools

import numpy as np
import pandas as pd

from backproof import charts, data, engine
from backproof.quant import overfit, stats
from backproof.strategy import Strategy
from backproof.workspace import UsageError

MAX_TRIALS = 500


def combinations(grid, defaults):
    if not grid:
        return [dict(defaults)]
    unknown = set(grid) - set(defaults)
    if unknown:
        raise UsageError(f"grid names unknown parameters: {', '.join(sorted(unknown))}")
    size = int(np.prod([len(v) for v in grid.values()]))
    if size > MAX_TRIALS:
        raise UsageError(f"the grid has {size} combinations; the limit is {MAX_TRIALS}")
    return [{**defaults, **dict(zip(grid, values))} for values in itertools.product(*grid.values())]


def periods_of(prices, config):
    return engine.periods_per_year(prices, config["periods_per_year"])


def costs(config, multiplier=1.0):
    return {"cash": config["cash"], "fee": config["fee"] * multiplier, "slippage": config["slippage"] * multiplier}


def build(cls, params):
    """A fresh strategy, or None when this parameter combination is not allowed by the strategy itself."""
    try:
        return cls(**params)
    except (ValueError, AssertionError):
        return None


def check(name, status, summary, **figures):
    return {"check": name, "status": status, "summary": summary, **figures}


def causality(cls, params, prices, config, rng):
    """Decisions up to day k must not change when the data after day k is removed or altered."""
    full = engine.run(prices, cls(**params), **costs(config)).targets
    if not np.allclose(full, engine.run(prices, cls(**params), **costs(config)).targets):
        return check("causality", "fail", "two identical runs gave different decisions: the strategy is not reproducible (fix random seeds)")
    n = len(prices)
    low = min(max(n // 5, 2), n - 2)
    cuts = sorted({int(x) for x in np.linspace(low, n - 2, config["validate"]["cut_points"])})
    for k in cuts:
        altered = prices.copy()
        factor = np.exp(rng.normal(0, 0.2, n - k))
        for column in ("open", "high", "low", "close", "volume"):
            altered.iloc[k:, altered.columns.get_loc(column)] *= factor
        for how, data in (("removed", prices.iloc[:k]), ("altered", altered)):
            seen = engine.run(data, cls(**params), **costs(config)).targets.iloc[:k]
            different = ~np.isclose(full.iloc[:k], seen)
            if different.any():
                day = prices.index[int(np.argmax(different))]
                return check("causality", "fail", f"LOOK-AHEAD: the decision of {day:%Y-%m-%d} changes when later data is {how}")
    return check("causality", "pass", f"decisions never depended on later data ({len(cuts)} cut points, data removed and altered)")


def cost_stress(cls, params, prices, config, detail=None):
    out = {f"x{m}": engine.run(prices, cls(**params), detail=detail, **costs(config, m)).equity for m in (0, 1, 2, 3)}
    values = {k: float(v.iloc[-1] / v.iloc[0] - 1) for k, v in out.items()}
    if values["x1"] <= 0:
        return check("costs", "fail", f"loses money at the configured costs ({values['x1']:+.1%})", returns=values)
    if values["x2"] <= 0:
        return check("costs", "fail", f"profit disappears when costs double ({values['x1']:+.1%} to {values['x2']:+.1%})", returns=values)
    return check("costs", "pass", f"still profitable with doubled costs ({values['x2']:+.1%}, {values['x1']:+.1%} as configured)", returns=values)


class Replay(Strategy):
    """Plays back a list of decisions. `like` gives it the stop and target of the strategy they came from."""

    def __init__(self, targets, like=None):
        super().__init__()
        self.values = iter(targets)
        if like is not None:
            self.stop_loss, self.take_profit = like.stop_loss, like.take_profit

    def on_bar(self, bar):
        return next(self.values)


def fill_detail(cls, params, prices, config, detail):
    """Does the sign of the result depend on guessing what happened first inside a bar?"""
    built = cls(**params)  # levels may be class attributes or set from the parameters in setup()
    if not (built.stop_loss or built.take_profit):
        return check("fill_detail", "n/a", "no stop or target: nothing depends on the order of prices inside a bar")
    runs = {"stop_first": engine.run(prices, cls(**params), **costs(config)),
            "target_first": engine.run(prices, cls(**params), take_first=True, **costs(config))}
    if detail is not None:
        data.check_detail(prices, detail, "the detail data")
        runs["finer_data"] = engine.run(prices, cls(**params), detail=detail, **costs(config))
    values = {name: float(r.equity.iloc[-1] / r.equity.iloc[0] - 1) for name, r in runs.items()}
    ambiguous = runs["stop_first"].ambiguous
    text = ", ".join(f"{name.replace('_', ' ')} {value:+.1%}" for name, value in values.items())
    depends = len({value > 0 for value in values.values()}) > 1
    one_level = not (built.stop_loss and built.take_profit)  # with a single level, the two assumed orders are the same run
    if one_level:
        values.pop("target_first")
        text = ", ".join(f"{('on its own bars' if name == 'stop_first' else name.replace('_', ' '))} {value:+.1%}" for name, value in values.items())
        depends = len({value > 0 for value in values.values()}) > 1
    if detail is None:
        if depends:
            status, text = "fail", f"profit or loss depends on the order assumed inside a bar ({text}): give finer data with --detail"
        elif ambiguous:
            status, text = "warn", f"same sign in both orders, but {ambiguous} bars reached stop and target ({text}): check with --detail"
        else:
            status = "pass"
    elif depends:
        truth = values["finer_data"] > 0
        status = "warn" if truth else "fail"
        text = f"the order inside a bar changes the sign; finer data lands on the {'profit' if truth else 'loss'} side ({text})"
    else:
        status, text = "pass", f"the sign does not depend on the order inside a bar ({text})"
    return check("fill_detail", status, text, returns=values, ambiguous=ambiguous)


def random_control(cls, params, prices, config, rng, detail=None):
    """Same positions, same activity, random timing: the strategy's own decisions shifted in time (circularly)."""
    periods, runs = periods_of(prices, config), config["validate"]["random_runs"]
    result = engine.run(prices, cls(**params), detail=detail, **costs(config))
    targets = result.targets.to_numpy()
    if np.ptp(targets) == 0:
        return check("random_timing", "fail", "the position never changes: there is no timing to tell apart from luck")
    real = engine.metrics(result.equity, periods)["sharpe"]
    margin = max(len(targets) // 20, 1)
    shifts = rng.integers(margin, len(targets) - margin, runs)
    others = np.array([engine.metrics(engine.run(prices, Replay(np.roll(targets, shift), like=cls(**params)), detail=detail, **costs(config)).equity,
                                      periods)["sharpe"] for shift in shifts])
    copies = np.array([np.array_equal(np.roll(targets, shift), targets) for shift in shifts])
    return {**judge_timing(real, others, copies, config), "distribution": charts.histogram(others)}


def judge_timing(real, others, copies, config):
    """`copies` marks the shifts that gave back exactly the same positions, as happens with rules that repeat (every week...).

    They count in the p-value: leaving them out would let a repeating rule without skill pass far too often. But when they
    alone keep it above the limit, the check cannot separate skill from luck, which is not a failure of the strategy.
    """
    runs, limit = len(others), config["validate"]["max_p_value"]
    p = float((1 + (others >= real).sum()) / (1 + runs))
    status = "pass" if p <= limit else "fail"
    text = f"{p:.1%} of random timings do as well (Sharpe {real:.2f}, random median {np.median(others):.2f})"
    floor = float((1 + copies.sum()) / (1 + runs))
    if floor > limit and not ((others >= real) & ~copies).any():
        status = "warn"
        text = (f"cannot tell skill from luck: the positions repeat, {copies.mean():.0%} of the shifts are exact copies, so the p-value "
                f"cannot go below {floor:.0%}; no other shift did as well (Sharpe {real:.2f})")
    return check("random_timing", status, text, p_value=p, sharpe=real, random_median=float(np.median(others)), exact_copies=int(copies.sum()))


def perturbation(cls, params, prices, config, rng):
    runs, noise = config["validate"]["perturbations"], config["validate"]["noise"]
    paths = [engine.run(stats.perturb(prices, noise, rng), cls(**params), **costs(config)).equity for _ in range(runs)]
    values = np.array([engine.metrics(e, periods_of(prices, config))["sharpe"] for e in paths])
    share = float((values > 0).mean())
    ok = share >= config["validate"]["min_positive_perturbations"]
    quantiles = [float(q) for q in np.quantile(values, [0.05, 0.5, 0.95])]
    return check("perturbed_prices", "pass" if ok else "fail",
                 f"Sharpe stays positive on {share:.0%} of {runs} noisy histories (median {quantiles[1]:.2f}, 5% worst {quantiles[0]:.2f})",
                 share_positive=share, quantiles=quantiles, distribution=charts.histogram(values),
                 fan=charts.fan("Equity on noisy price histories", [charts.day(d) for d in prices.index], np.array([e.to_numpy() for e in paths]),
                                engine.run(prices, cls(**params), **costs(config)).equity.to_numpy(), "real prices",
                                "The result should sit inside the cloud, and the cloud above where it started."))  # for the web page


def split_point(prices, config):
    k = int(len(prices) * config["validate"]["split"])
    if k < 30 or len(prices) - k < 30:
        raise UsageError("not enough data: at least 30 bars are needed on each side of the split")
    return prices.index[k]


def out_of_sample(cls, params, prices, config):
    """The later part of the data. It only means something if parameters were not chosen using it."""
    cut, periods = split_point(prices, config), periods_of(prices, config)
    mine = engine.metrics(engine.run(prices, cls(**params), trade_from=cut, **costs(config)).equity, periods)
    from_cut = prices.loc[cut:]
    hold = engine.metrics(engine.run(from_cut, Replay([1.0] * len(from_cut)), **costs(config)).equity, periods)
    if mine["sharpe"] <= 0:
        status, text = "fail", "no positive risk-adjusted return"
    elif mine["sharpe"] < hold["sharpe"]:
        status, text = "warn", "positive, but below buying and holding"
    else:
        status, text = "pass", "positive and not below buying and holding"
    return check("out_of_sample", status, f"from {cut:%Y-%m-%d}: {text} (Sharpe {mine['sharpe']:.2f} against {hold['sharpe']:.2f} for buying and holding)",
                 sharpe=mine["sharpe"], buy_and_hold=hold["sharpe"])


def judge_deflated(mine, sharpes, config, periods, trials, cut, declared):
    """`mine`: returns of the validated parameters before the split; `sharpes`: per-bar Sharpe ratio of every variant."""
    if mine.std() <= 1e-12:
        return check("deflated_sharpe", "fail", "never takes a position before the split", trials=trials)
    if len(sharpes) > 1:
        probability, bar = stats.deflated_sharpe(mine, sharpes)
    else:  # a single trial: probability that the true Sharpe ratio is above zero
        probability, bar = stats.deflated_sharpe(mine, [-1e-12, 1e-12])
    ok = probability >= config["validate"]["min_deflated_sharpe"]
    extra = {"distribution": charts.histogram(np.asarray(sharpes) * np.sqrt(periods))} if len(sharpes) > 1 else {}
    return check("deflated_sharpe", "pass" if ok else "fail",
                 f"{probability:.1%} probability of beating what luck gives over {trials} combination(s), before {cut:%Y-%m-%d}"
                 + ("" if declared else " (no grid declared: trials you ran elsewhere are not counted)"),
                 probability=probability, luck_sharpe=float(bar * np.sqrt(periods)), trials=trials, **extra)


def deflated(cls, params, prices, config):
    """Corrects the in-sample Sharpe ratio for the number of parameter combinations that could have been tried."""
    cut, periods = split_point(prices, config), periods_of(prices, config)
    train = prices.loc[prices.index < cut]
    trials = [s for s in (build(cls, c) for c in combinations(cls.grid, cls.params)) if s is not None]
    sharpes = [engine.metrics(engine.run(train, s, **costs(config)).equity, periods)["sharpe"] / np.sqrt(periods) for s in trials]
    mine = engine.returns(engine.run(train, cls(**params), **costs(config)).equity)
    return judge_deflated(mine, sharpes, config, periods, len(trials), cut, bool(cls.grid))


def clean_returns(equity):
    return equity.pct_change().fillna(0).replace([np.inf, -np.inf], 0).to_numpy()[1:]


def variant_returns(cls, prices, config):
    """Returns of every allowed combination of the grid, one column each, over the whole data (one table, or several markets)."""
    if isinstance(prices, dict):
        from backproof.multi import run
    else:
        run = engine.run
    columns, used = [], []
    for params in combinations(cls.grid, cls.params):
        strategy = build(cls, params)
        if strategy is not None:
            columns.append(clean_returns(run(prices, strategy, **costs(config)).equity))
            used.append(params)
    return np.column_stack(columns) if columns else np.empty((0, 0)), used


def judge_overfitting(returns, variants, config, periods):
    """Fails only when choosing tells little AND the chosen variant often loses on the data that did not choose it.

    A high probability of overfitting alone also happens when all variants perform alike: then the choice does not matter.
    """
    blocks = config["validate"]["blocks"]
    if variants < 2 or len(returns) < blocks * 10:
        return check("overfitting", "warn", "not enough variants or data to measure the probability of overfitting")
    found = overfit.pbo(returns, blocks)
    limit, tolerated = config["validate"]["max_overfit_probability"], config["validate"]["max_unseen_loss"]
    unreliable, losing = found["pbo"] >= limit, found["share_unseen_loss"] >= tolerated
    status = "fail" if unreliable and losing else "warn" if losing or found["pbo"] >= limit / 2 else "pass"
    text = (f"the variant chosen on half the data ranks in the lower half of the other in {found['pbo']:.0%} of {found['splits']} splits, "
            f"and loses money there in {found['share_unseen_loss']:.0%} ({variants} variants)")
    if unreliable and not losing:
        text += ": picking one tells little, but the choice rarely loses, as when variants perform alike"
    if status == "warn" and not losing:
        text += f" (warns from {limit / 2:.0%})"
    year = np.sqrt(periods)
    found = {**found, "chosen_sharpe_seen": found["chosen_sharpe_seen"] * year, "chosen_sharpe_unseen": found["chosen_sharpe_unseen"] * year}
    return check("overfitting", status, text, **found)


def overfitting(cls, prices, config):
    """Does choosing the best variant on part of the data tell anything about the rest?"""
    if not cls.grid:
        return check("overfitting", "n/a", "no grid declared: there is no choice among variants to test")
    returns, used = variant_returns(cls, prices, config)
    return judge_overfitting(returns, len(used), config, periods_of(prices, config))


def validate(cls, prices, config, params=None, detail=None):
    params = {**cls.params, **(params or {})}
    rng = np.random.default_rng(config["seed"])
    if len(prices) < 100:
        raise UsageError("validation needs at least 100 bars")
    checks = [causality(cls, params, prices, config, rng)]
    if checks[0]["status"] == "fail":
        checks += [check(n, "skipped", "figures are meaningless while the strategy fails the causality check")
                   for n in ("costs", "fill_detail", "random_timing", "perturbed_prices", "out_of_sample", "deflated_sharpe", "overfitting")]
    else:
        checks += [cost_stress(cls, params, prices, config, detail), fill_detail(cls, params, prices, config, detail),
                   random_control(cls, params, prices, config, rng, detail),
                   perturbation(cls, params, prices, config, rng), out_of_sample(cls, params, prices, config),
                   deflated(cls, params, prices, config), overfitting(cls, prices, config)]
    failed = [c["check"] for c in checks if c["status"] == "fail"]
    return {"strategy": cls.__name__, "params": params, "start": str(prices.index[0].date()), "end": str(prices.index[-1].date()),
            "verdict": "rejected" if failed else "not rejected", "failed": failed, "checks": checks}
