"""The validation battery: each check tries to break a backtest result in a different way.

Passing every check does NOT show that a strategy will make money. Failing one is a reason not to believe its backtest.
"""
import itertools

import numpy as np
import pandas as pd

from backproof import charts, data, engine, slippage, trials as trials_of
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
    out = {"cash": config["cash"], "fee": config["fee"] * multiplier, "slippage": config["slippage"] * multiplier}
    if config.get("slippage_model"):  # the model's price impact grows with the other costs in the cost stress
        out["slippage_model"] = slippage.Model(config["slippage_impact"], config["slippage_window"]).scaled(multiplier)
    return out


def build(cls, params):
    """A fresh strategy, or None when this parameter combination is not allowed by the strategy itself."""
    try:
        return cls(**params)
    except (ValueError, AssertionError):
        return None


STEPS = {"causality": "does any decision use later data? (data cut and altered at several dates)",
         "costs": "does the profit survive fees and slippage 0, 1, 2 and 3 times?",
         "fill_detail": "does the result depend on what happened inside a bar?",
         "random_timing": "do the same positions at random times do as well?",
         "perturbed_prices": "does it survive noise on the prices?",
         "out_of_sample": "what happened after the split date?",
         "deflated_sharpe": "what is left after counting the variants tried?",
         "overfitting": "does the best variant stay good on data that did not pick it?"}


MEANING = {"causality": "a decision uses data from the future (look-ahead), so no figure can be trusted",
           "costs": "the profit disappears when fees and slippage grow",
           "fill_detail": "the result depends on a guess about what happened inside a bar (give finer data with --detail)",
           "random_timing": "the same positions taken at random times do about as well, so the timing shows no skill",
           "perturbed_prices": "a little noise on the prices makes the result negative",
           "out_of_sample": "it does not make money on the data after the split date",
           "deflated_sharpe": "once the variants tried are counted, its Sharpe ratio is not better than luck",
           "overfitting": "the variant picked on part of the data does not hold on the rest"}


def plain_verdict(out, strategy_name):
    """The verdict in a sentence for someone who does not know the checks, and what to do next (it adds no judgement of its own)."""
    if out["failed"]:
        reasons = "; ".join(f"{MEANING.get(name, name)} ({name})" for name in out["failed"])
        return (f"Rejected: do not rely on this backtest. {reasons[0].upper()}{reasons[1:]}. "
                f"Next: `backproof stress -s {strategy_name}` shows where it is fragile; the words are explained in docs/lire-un-verdict.md.")
    return ("Not rejected: no check broke this result, which does not show that it will make money. "
            f"Next: `backproof stress -s {strategy_name}`, then forward testing with `backproof paper`, before anything else.")


def note(progress, name):
    """Tells the caller which check starts (`progress(number, total, name, what)`), so that a long validation is not silent."""
    if progress:
        progress(list(STEPS).index(name) + 1, len(STEPS), name, STEPS[name])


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
            self.stop_loss, self.take_profit = Strategy.stop_level(like), like.take_profit

    def on_bar(self, bar):
        return next(self.values)


def fill_detail(cls, params, prices, config, detail):
    """Does the sign of the result depend on guessing what happened first inside a bar?"""
    built = cls(**params)  # levels may be class attributes or set from the parameters in setup()
    if not (built.stop_level() or built.take_profit):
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
    one_level = not (built.stop_level() and built.take_profit)  # with a single level, the two assumed orders are the same run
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


def judge_perturbation(values, real, runs, config, resampled=None, block=stats.RESAMPLE_BLOCK):
    """`values`: Sharpe ratio on each noisy history; `real`: on the real prices; `resampled`: on histories made of shuffled blocks (information only).

    Fails only when the Sharpe ratio is not positive on enough noisy histories. Where the real result sits in the cloud is told, not judged:
    noise also dilutes a real effect, so a real result above the cloud is not by itself a sign of overfitting.
    """
    share = float((values > 0).mean())
    quantiles = [float(q) for q in np.quantile(values, [0.05, 0.5, 0.95])]
    position = float((values < real).mean())
    inside = real <= quantiles[2]
    status = "pass" if share >= config["validate"]["min_positive_perturbations"] else "fail"
    text = f"Sharpe stays positive on {share:.0%} of {runs} noisy histories (median {quantiles[1]:.2f}, 5% worst {quantiles[0]:.2f})"
    text += f"; the real Sharpe {real:.2f} is above {position:.0%} of them"
    if not inside:
        text += " (above the top 5% of the cloud: noise lowers it, which can mean it leans on exact prices or that a real effect is diluted)"
    extra = {}
    if resampled is not None and len(resampled):
        beaten = float((resampled < real).mean())
        extra = {"resampled_runs": int(len(resampled)), "resampled_beaten": beaten, "resampled_median": float(np.median(resampled))}
        text += (f". For information, on {len(resampled)} histories rebuilt from shuffled blocks of {block} bars (no trend or timing left) "
                 f"the real Sharpe is above {beaten:.0%} of them (median {np.median(resampled):.2f})")
    return check("perturbed_prices", status, text, share_positive=share, quantiles=quantiles, real_sharpe=float(real), real_position=position,
                 inside_cloud=bool(inside), distribution=charts.histogram(values), **extra)


def perturbation(cls, params, prices, config, rng):
    runs, noise = config["validate"]["perturbations"], config["validate"]["noise"]
    periods = periods_of(prices, config)
    real = engine.run(prices, cls(**params), **costs(config)).equity
    paths = [engine.run(stats.perturb(prices, noise, rng), cls(**params), **costs(config)).equity for _ in range(runs)]
    values = np.array([engine.metrics(e, periods)["sharpe"] for e in paths])
    shuffled = np.array([engine.metrics(engine.run(stats.block_resample(prices, rng), cls(**params), **costs(config)).equity, periods)["sharpe"]
                         for _ in range(resamples_of(config))])
    found = judge_perturbation(values, engine.metrics(real, periods)["sharpe"], runs, config, shuffled)
    found["fan"] = charts.fan("Equity on noisy price histories", [charts.day(d) for d in prices.index], np.array([e.to_numpy() for e in paths]),
                              real.to_numpy(), "real prices", "The result should sit inside the cloud, and the cloud above where it started.")  # for the web page
    return found


def resamples_of(config):
    """Histories rebuilt from shuffled blocks: half as many as noisy ones, at least 10."""
    return max(config["validate"]["perturbations"] // 2, 10)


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


def judge_deflated(mine, sharpes, config, periods, trials, cut, declared, recorded=None):
    """`mine`: returns of the validated parameters before the split; `sharpes`: per-bar Sharpe ratio of every variant.

    `recorded`: what `optimize` and `hyperopt` wrote down for this strategy (`trials.recorded`); more combinations tried than the grid holds
    raise the hurdle. The spread of the Sharpe ratios comes from the grid when it has several variants, else from the recorded ones.
    """
    if mine.std() <= 1e-12:
        return check("deflated_sharpe", "fail", "never takes a position before the split", trials=trials)
    count, source = trials, ""
    if recorded and recorded["count"] > trials:
        count = recorded["count"]
        source = f" ({count} recorded by {trials_of.describe(recorded)}, more than the {trials} in the grid)"
    elif recorded:
        source = f" (the {recorded['count']} recorded by {trials_of.describe(recorded)} do not exceed it)"
    approximate = ""
    if len(sharpes) > 1:
        probability, bar = stats.deflated_sharpe(mine, sharpes, count)
    elif recorded and len(recorded["sharpes"]) > 1:  # no grid: the recorded Sharpe ratios give the spread (searches of exits or on several pairs, so only approximate)
        probability, bar = stats.deflated_sharpe(mine, [s / np.sqrt(periods) for s in recorded["sharpes"]], count)
        approximate = ": the spread comes from the recorded searches, which may have run on other markets or exits, so it is approximate"
    else:  # a single trial: probability that the true Sharpe ratio is above zero
        probability, bar = stats.deflated_sharpe(mine, [-1e-12, 1e-12])
        if count > 1:
            approximate = f": {count} recorded combinations could not be deflated, none has a measured Sharpe ratio to give their spread"
    ok = probability >= config["validate"]["min_deflated_sharpe"]
    extra = {"distribution": charts.histogram(np.asarray(sharpes) * np.sqrt(periods))} if len(sharpes) > 1 else {}
    return check("deflated_sharpe", "pass" if ok else "fail",
                 f"{probability:.1%} probability of beating what luck gives over {count} combination(s), before {cut:%Y-%m-%d}{source}"
                 + ("" if declared or recorded else " (no grid declared: trials you ran elsewhere are not counted)") + approximate,
                 probability=probability, luck_sharpe=float(bar * np.sqrt(periods)), trials=count, grid_trials=trials,
                 recorded_trials=None if not recorded else recorded["count"], **extra)


def deflated(cls, params, prices, config, recorded=None):
    """Corrects the in-sample Sharpe ratio for the number of parameter combinations that could have been tried."""
    cut, periods = split_point(prices, config), periods_of(prices, config)
    train = prices.loc[prices.index < cut]
    trials = [s for s in (build(cls, c) for c in combinations(cls.grid, cls.params)) if s is not None]
    sharpes = [engine.metrics(engine.run(train, s, **costs(config)).equity, periods)["sharpe"] / np.sqrt(periods) for s in trials]
    mine = engine.returns(engine.run(train, cls(**params), **costs(config)).equity)
    return judge_deflated(mine, sharpes, config, periods, len(trials), cut, bool(cls.grid), recorded)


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


def gate_trades(count, minimum):
    return count >= minimum, f"{count} closed trades"


def gate_beats_hold(mine, hold):
    return mine > hold, f"{mine:+.1%} against {hold:+.1%} for buying and holding"


def gate_return_drawdown(ret, drawdown, factor):
    """The rule of thumb that the return should be at least `factor` times the worst fall (`drawdown` is negative)."""
    return ret > 0 and ret >= -factor * drawdown, f"{ret:+.0%} for a worst drawdown of {drawdown:.0%}"


MIN_EVENTS = 30  # closed trades below which a Sharpe interval means little: the returns come from a handful of events


def years(x):
    return f"{x:.1f} year{'' if round(x, 1) == 1.0 else 's'}"


def track_figures(equity, periods, market=None, targets=None, trades=None):
    """What the length of the history allows to say: the Sharpe ratio with its interval, the years needed to tell it from 0, and (one market)
    alpha and beta against the asset. Figures to read, not checks: they never change a verdict."""
    r = engine.returns(equity)
    found = {"sharpe": stats.sharpe_interval(r.to_numpy(), periods), "years_needed": stats.min_track_record(r.to_numpy(), periods),
             "years": float(len(r) / periods)}
    if market is not None:
        m = engine.returns(market).reindex(r.index)
        found["alpha_beta"] = stats.alpha_beta(r.to_numpy(), m.to_numpy(), periods)
    if targets is not None:
        found["time_in_position"] = float((np.abs(np.asarray(targets)) > 1e-12).mean())
    if trades is not None:
        found["trades"] = int(trades)
    return found


def figures_text(found):
    """The figures above in plain words."""
    lines = []
    sharpe = found.get("sharpe")
    if sharpe:
        need = found["years_needed"]
        lines.append(f"Sharpe ratio {sharpe['sharpe']:.2f}, {sharpe['level']:.0%} interval {sharpe['low']:.2f} to {sharpe['high']:.2f}, from {years(found['years'])} of data; "
                     + (f"about {years(need)} would be needed to tell it from 0 at 95%." if need else "it is not above 0, so no length of history would show it."))
        if found.get("trades") is not None and found["trades"] < MIN_EVENTS:
            lines.append(f"Warning: only {found['trades']} closed trades (fewer than {MIN_EVENTS}): the interval treats every day as an independent draw, but the result comes "
                         "from a handful of events, so it is far too narrow to mean much.")
    ab = found.get("alpha_beta")
    if ab:
        line = f"Against the asset: beta {ab['beta']:.2f}, alpha {ab['alpha_year']:+.1%} a year" + (f" (t = {ab['t_alpha']:.1f})" if ab["t_alpha"] is not None else "")
        if "time_in_position" in found:
            line += f", in a position {found['time_in_position']:.0%} of the time"
        if ab["t_alpha"] is None or abs(ab["t_alpha"]) < 2:
            line += ". Alpha cannot be told from 0"
            if abs(ab["beta"]) > 0.3 or ab["explained"] > 0.3:  # only when the asset really explains the returns
                line += f": the return is largely what the exposure to the asset explains (beta {ab['beta']:.2f}, {ab['explained']:.0%} of the variance)"
        lines.append(line + ".")
    if lines:
        lines.append("(Both assume independent returns, which positions held for days make too optimistic: indicative, they do not change the verdict.)")
    return "\n".join(lines)


def judge_gates(config, count, mine, hold, later, counted="closed trades", skipped=None, equity=None, periods=365.25, targets=None):
    """Five plain gates, each with its own verdict: enough trades, ahead of buying and holding net of costs, positive after the split,
    a return at least twice the worst drawdown, and a history long enough to tell the Sharpe ratio from 0.

    `count`: closed trades; `mine`, `hold`: total returns over the whole data, both after fees and slippage (holding pays them once);
    `later`: the `out_of_sample` check; `equity`: the account over the whole data. They are shown next to the checks and are NOT part of
    the verdict of `validate`: a strategy that passes all of them is not shown to work, and one that misses a gate is not thereby rejected.
    """
    settings = config["validate"]
    minimum, factor, floor = settings["min_trades"], settings["min_return_to_drawdown"], settings["min_track_record_years"]
    rules = [("min_trades", f"at least {minimum} {counted}"), ("beats_buy_and_hold", "ahead of buying and holding, fees and slippage paid by both"),
             ("positive_after_split", "positive risk-adjusted return after the split date"),
             ("return_vs_drawdown", f"return at least {factor:g} times the worst drawdown"),
             ("track_record", f"history long enough to tell the Sharpe ratio from 0 at 95% (and at least {floor:g} years)")]
    if skipped:
        return [{"gate": name, "status": "skipped", "rule": rule, "found": skipped} for name, rule in rules]
    enough, found = gate_trades(count, minimum)
    ahead, versus = gate_beats_hold(mine, hold)
    if later["status"] in ("skipped", "n/a"):
        unseen = ("skipped", later["summary"])
    else:
        unseen = ("pass" if later["sharpe"] > 0 else "fail", f"Sharpe {later['sharpe']:+.2f} after the split date")
    if equity is None:
        shape, length = ("skipped", "no account curve given"), ("skipped", "no account curve given")
    else:
        fine, text = gate_return_drawdown(float(equity.iloc[-1] / equity.iloc[0] - 1), engine.max_drawdown(equity), factor)
        shape = ("pass" if fine else "fail", text)
        figures = track_figures(equity, periods)
        need = figures["years_needed"]
        if count < MIN_EVENTS:
            length = ("fail", f"only {count} {counted.split(' (')[0]}: too few for the interval to mean anything ({years(figures['years'])} of data)")
        elif need is None:
            length = ("fail", f"{years(figures['years'])} of data, and the Sharpe ratio is not above 0")
        else:
            length = ("pass" if figures["years"] >= max(need, floor) else "fail", f"{years(figures['years'])} of data; {years(max(need, floor))} needed")
    results = [("pass" if enough else "fail", found.replace("closed trades", counted)), ("pass" if ahead else "fail", versus), unseen, shape, length]
    return [{"gate": name, "status": status, "rule": rule, "found": found} for (name, rule), (status, found) in zip(rules, results)]


def gates(cls, params, prices, config, detail, later):
    """(the gates, the figures about the length of the history and the exposure) from one run over the whole data."""
    run = engine.run(prices, cls(**params), detail=detail, **costs(config))
    hold = engine.run(prices, Replay([1.0] * len(prices)), **costs(config))
    total = lambda r: float(r.equity.iloc[-1] / r.equity.iloc[0] - 1)  # noqa: E731
    periods = periods_of(prices, config)
    return (judge_gates(config, len(run.rounds), total(run), total(hold), later, equity=run.equity, periods=periods),
            track_figures(run.equity, periods, hold.equity, run.targets, len(run.rounds)))


def validate(cls, prices, config, params=None, detail=None, recorded=None, progress=None):
    params = {**cls.params, **(params or {})}
    rng = np.random.default_rng(config["seed"])
    if len(prices) < 100:
        raise UsageError("validation needs at least 100 bars")
    note(progress, "causality")
    checks = [causality(cls, params, prices, config, rng)]
    if checks[0]["status"] == "fail":
        checks += [check(n, "skipped", "figures are meaningless while the strategy fails the causality check")
                   for n in ("costs", "fill_detail", "random_timing", "perturbed_prices", "out_of_sample", "deflated_sharpe", "overfitting")]
    else:
        for name, run in (("costs", lambda: cost_stress(cls, params, prices, config, detail)), ("fill_detail", lambda: fill_detail(cls, params, prices, config, detail)),
                          ("random_timing", lambda: random_control(cls, params, prices, config, rng, detail)),
                          ("perturbed_prices", lambda: perturbation(cls, params, prices, config, rng)),
                          ("out_of_sample", lambda: out_of_sample(cls, params, prices, config)),
                          ("deflated_sharpe", lambda: deflated(cls, params, prices, config, recorded)), ("overfitting", lambda: overfitting(cls, prices, config))):
            note(progress, name)
            checks.append(run())
    failed = [c["check"] for c in checks if c["status"] == "fail"]
    later = next(c for c in checks if c["check"] == "out_of_sample")
    broken = "figures are meaningless while the strategy fails the causality check" if checks[0]["status"] == "fail" else None
    listed, figures = (judge_gates(config, 0, 0, 0, later, skipped=broken), {}) if broken else gates(cls, params, prices, config, detail, later)
    result = {"strategy": cls.__name__, "params": params, "start": str(prices.index[0].date()), "end": str(prices.index[-1].date()),
              "verdict": "rejected" if failed else "not rejected", "failed": failed, "checks": checks, "gates": listed, "figures": figures}
    result["summary"] = plain_verdict(result, cls.__name__)
    return result
