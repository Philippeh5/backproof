"""Backtesting one strategy on several pairs, with a limit of open trades, a stake per trade, a table of targets, a stop and a
trailing stop. The rules, bar after bar, are in docs/backtesting.md; each is checked by a test."""
from collections import namedtuple

import numpy as np
import pandas as pd

from backproof import protections
from backproof import freqtrade_compat as compat
from backproof.engine import Bar
from backproof.workspace import UsageError

Settings = namedtuple("Settings", "cash fee slippage max_open stake roi stoploss trailing positive offset only_offset protections pairlist", defaults=((), None))
Trade = namedtuple("Trade", "pair side entered left entry exit units stake fees profit ratio reason minutes enter_tag exit_tag", defaults=(None, None))
Result = namedtuple("Result", "trades open equity skipped start_point wanted", defaults=(None,))
EXIT_ATTRIBUTES = ("stoploss", "minimal_roi", "trailing_stop", "trailing_stop_positive", "trailing_stop_positive_offset", "trailing_only_offset_is_reached")
MAX_CELLS = 5_000_000


def exit_rules(strategy, stake, max_open, cash, fee, slippage, protect=False, step=None):
    """Settings from a strategy's attributes (already checked by the strategy itself)."""
    roi = sorted((int(k), float(v)) for k, v in (strategy.minimal_roi or {}).items())
    override = getattr(strategy, "max_open_trades", None)  # set by the `trades` space of a hyperopt
    max_open = override if isinstance(override, int) and not isinstance(override, bool) and override >= 1 else max_open
    return Settings(cash, fee, slippage, max_open, stake, roi, strategy.stoploss, bool(strategy.trailing_stop), strategy.trailing_stop_positive,
                    float(strategy.trailing_stop_positive_offset or 0.0), bool(strategy.trailing_only_offset_is_reached),
                    tuple(protections.parse(getattr(strategy, "protections", None), step or pd.Timedelta(days=1))) if protect else ())


def refuse_pairs_only(strategy, single_market=False):
    """Attributes that only the multi-pair backtest applies must not be ignored by the engines that do not.
    The one-market engine applies the plain `stoploss` itself (`Strategy.stop_level`)."""
    named = [n for n in (*EXIT_ATTRIBUTES, "use_custom_stoploss") if getattr(strategy, n, None) not in (None, False, 0.0, {}) and not (single_market and n == "stoploss")]
    if named:
        raise UsageError(f"{type(strategy).__name__} sets {', '.join(named)}, which only the multi-pair backtest applies: "
                         f"run `backproof backtest -s {type(strategy).__name__} --pairs A/B C/D` or remove them here")


def refuse_slippage_model(config):
    """The slippage model is applied by the single-market and several-market engines; this one would ignore it."""
    if config.get("slippage_model"):
        raise UsageError("the slippage model (slippage_model, --slippage-model) is not applied by the multi-pair backtest, hyperopt, paper and trade: "
                         "set slippage_model to false for them, or use backtest, validate, stress, optimize or walk-forward on one market")


def required_roi(roi, minutes):
    """The target in force after `minutes` in the trade: the value of the latest step reached; None before the first step."""
    level = None
    for step, value in roi:
        if minutes >= step:
            level = value
    return level


def trail_level(s, entry, ref, rules):
    """Stop level of a trade of side `s`, from the extreme price `ref` of the earlier bars."""
    initial = entry * (1 + s * rules.stoploss)
    if not rules.trailing:
        return initial, "stop_loss"
    gained = s * (ref / entry - 1)
    distance = abs(rules.stoploss)
    if rules.positive is not None and gained >= rules.offset:
        distance = rules.positive
    elif rules.only_offset:
        return initial, "stop_loss"
    trailed = ref * (1 - s * distance)
    better = trailed > initial if s > 0 else trailed < initial
    return (trailed, "trailing_stop_loss") if better else (initial, "stop_loss")


def inside_bar(trade, bar, minutes, rules):
    """(price, reason) if the trade ends inside this bar, else None."""
    s, entry = trade["side"], trade["entry"]
    stop, why = trail_level(s, entry, trade["ref"], rules) if rules.stoploss is not None else (None, None)
    custom = trade.get("cstop")
    if custom is not None and (stop is None or (custom > stop if s > 0 else custom < stop)):  # a custom stop only ever tightens
        stop, why = custom, ("trailing_stop_loss" if s * (custom / entry - 1) > 0 else "stop_loss")
    want = required_roi(rules.roi, minutes)
    target = None if want is None else entry * (1 + s * want)
    opening, high, low = bar[0], bar[1], bar[2]
    if stop is not None and s * (opening - stop) <= 0:
        return opening, why
    if target is not None and s * (opening - target) >= 0:
        return opening, "roi"
    adverse, favourable = (low, high) if s > 0 else (high, low)
    if stop is not None and s * (adverse - stop) <= 0:
        return stop, why
    if target is not None and s * (favourable - target) >= 0:
        return target, "roi"
    return None


def run(frames, make, rules, start=None, pairlist=None):
    """`frames`: {pair: price table}, in the order of priority. `make(pair)` gives that pair's own strategy. Bars before `start` only
    feed the strategies."""
    pairs = list(frames)
    pairlist = pairlist if pairlist is not None else rules.pairlist
    if sum(len(f) for f in frames.values()) > MAX_CELLS:
        raise UsageError(f"{sum(len(f) for f in frames.values()):,} bars in all: above {MAX_CELLS:,}; use fewer pairs or a shorter period")
    union = frames[pairs[0]].index
    for f in frames.values():
        union = union.union(f.index)
    values = {p: frames[p][["open", "high", "low", "close", "volume"]].to_numpy() for p in pairs}
    at = {p: frames[p].index.get_indexer(union) for p in pairs}
    strategies = {p: make(p) for p in pairs}
    for p in pairs:
        strategies[p].pair = p  # `metadata["pair"]` of a Freqtrade-style strategy
        strategies[p].prepare(frames[p].copy())
    tags = {p: (None, None) for p in pairs}  # (enter_tag, exit_tag) of the last decision
    step_ = pd.Series(union).diff().median() if len(union) > 1 else pd.Timedelta(days=1)
    locked, locked_all = {}, None  # protections: pair -> until, and all pairs -> until
    cash, held, wanted, trades = rules.cash, {}, {p: 0 for p in pairs}, []
    fresh = {p: True for p in pairs}  # a strategy written like Freqtrade's enters on the bar of its entry signal only, not again while the signal state lasts
    last, skipped, equity, active_from = {}, {"no_slot": 0, "no_cash": 0, "protected": 0, "refused": 0, "not_listed": 0, "unfilled": 0}, {}, None
    start = None if start is None else pd.Timestamp(start)

    def close(p, level, why, date, exit_tag=None):
        nonlocal cash, locked_all
        confirm = getattr(strategies[p], "confirm_trade_exit", None)
        if confirm is not None and why not in ("stop_loss", "trailing_stop_loss"):  # a stop cannot be refused; any other exit can, and is asked again at the next bar
            t0 = held[p]
            if not confirm(pair=p, trade=compat.TradeView(p, t0, date), order_type="market", amount=t0["units"], rate=level, time_in_force="GTC", exit_reason=why, current_time=date):
                skipped["refused"] += 1
                return
        t = held.pop(p)
        fill = level * (1 - t["side"] * rules.slippage)
        value = t["stake"] + t["side"] * t["units"] * (fill - t["entry"])
        fee = abs(t["units"] * fill) * rules.fee
        cash += value - fee
        profit = value - fee - t["stake"] - t["fee"]
        trades.append(Trade(p, t["side"], t["date"], date, t["entry"], fill, t["units"], t["stake"], t["fee"] + fee, profit, profit / t["stake"], why,
                            int((date - t["date"]) / pd.Timedelta(minutes=1)), t.get("tag"), exit_tag if why == "exit_signal" else None))
        if rules.protections:
            for pair_, until in protections.locks(rules.protections, trades, trades[-1], step_, union[0]):
                if pair_ is None:
                    locked_all = max(until, locked_all) if locked_all is not None else until
                else:
                    locked[pair_] = max(until, locked.get(pair_, until))

    for i, date in enumerate(union):
        live = start is None or date >= start
        if live and active_from is None:
            active_from = date
        present = [p for p in pairs if at[p][i] >= 0]
        if live:
            for p in present:  # 1. exits asked at the previous close, then entries, pair by pair
                if p in held and held[p].get("force"):
                    close(p, values[p][at[p][i]][0], held[p]["force"], date)
                elif p in held and held[p].get("adjust") is not None and wanted[p] == held[p]["side"]:
                    delta, tag = held[p].pop("adjust")
                    t, opening = held[p], values[p][at[p][i]][0]
                    if delta > 0:  # add to the position at this open
                        add = min(delta, cash / (1 + rules.fee))
                        if add <= 0:
                            skipped["no_cash"] += 1
                            continue
                        fill = opening * (1 + t["side"] * rules.slippage)
                        fee = add * rules.fee
                        cash -= add + fee
                        t["units"] += add / fill
                        t["stake"] += add
                        t["fee"] += fee
                        t["entry"] = t["stake"] / t["units"]
                        t["adds"] = t.get("adds", 0) + 1
                    elif delta < 0:
                        f = min(-delta / (opening * t["units"]), 1.0)
                        if f >= 1 - 1e-9:
                            close(p, opening, "exit_signal", date, tag)
                        else:  # a part of the position leaves: a closed trade of its own, the rest goes on
                            fill = opening * (1 - t["side"] * rules.slippage)
                            value = t["stake"] * f + t["side"] * t["units"] * f * (fill - t["entry"])
                            fee = abs(t["units"] * f * fill) * rules.fee
                            cash += value - fee
                            profit = value - fee - t["stake"] * f - t["fee"] * f
                            trades.append(Trade(p, t["side"], t["date"], date, t["entry"], fill, t["units"] * f, t["stake"] * f, t["fee"] * f + fee, profit,
                                                profit / (t["stake"] * f), "partial_exit", int((date - t["date"]) / pd.Timedelta(minutes=1)), t.get("tag"), tag))
                            for key in ("units", "stake", "fee"):
                                t[key] *= 1 - f
                            t["cuts"] = t.get("cuts", 0) + 1
                elif p in held and wanted[p] != held[p]["side"]:
                    close(p, values[p][at[p][i]][0], "exit_signal", date, tags[p][1])
            for p in present:
                if p in held or wanted[p] == 0 or not fresh[p]:
                    continue
                if pairlist is not None and p not in pairlist.at(date):
                    skipped["not_listed"] += 1
                    continue
                if (locked_all is not None and date < locked_all) or date < locked.get(p, date):
                    skipped["protected"] += 1
                    continue
                if len(held) >= rules.max_open:
                    skipped["no_slot"] += 1
                    continue
                side, opening = wanted[p], values[p][at[p][i]][0]
                price_of = getattr(strategies[p], "custom_entry_price", None)
                limit_fill = False
                if price_of is not None:  # a limit entry at the price the strategy names: filled only if the bar reaches it (no slippage on a limit order)
                    wish = price_of(pair=p, trade=None, current_time=date, proposed_rate=opening, entry_tag=tags[p][0], side="long" if side > 0 else "short")
                    if wish is not None and np.isfinite(wish) and wish > 0:
                        bar_ = values[p][at[p][i]]
                        reached = (wish >= opening or bar_[2] <= wish) if side > 0 else (wish <= opening or bar_[1] >= wish)
                        if not reached:
                            skipped["unfilled"] += 1
                            continue
                        opening, limit_fill = (opening if (wish >= opening if side > 0 else wish <= opening) else float(wish)), True
                fill = opening if limit_fill else opening * (1 + side * rules.slippage)
                stake = cash / (rules.max_open - len(held)) / (1 + rules.fee) if rules.stake == "unlimited" else rules.stake
                sized = getattr(strategies[p], "custom_stake_amount", None)
                if sized is not None:  # the strategy proposes another stake; 0 means no trade, None keeps the proposal, and it never exceeds the cash
                    got = sized(pair=p, current_time=date, current_rate=opening, proposed_stake=stake, min_stake=0.0, max_stake=cash / (1 + rules.fee), leverage=1.0, entry_tag=tags[p][0], side="long" if side > 0 else "short")
                    if got is not None:
                        stake = min(float(got), cash / (1 + rules.fee))
                if stake <= 0 or cash < stake * (1 + rules.fee) * (1 - 1e-12):
                    skipped["no_cash"] += 1
                    continue
                ask = getattr(strategies[p], "confirm_trade_entry", None)
                if ask is not None and not ask(pair=p, order_type="market", amount=stake / fill, rate=fill, time_in_force="GTC", current_time=date, entry_tag=tags[p][0], side="long" if side > 0 else "short"):
                    skipped["refused"] += 1
                    continue
                fee = stake * rules.fee
                cash -= stake + fee
                held[p] = {"side": side, "entry": fill, "units": stake / fill, "stake": stake, "fee": fee, "date": date, "ref": fill, "tag": tags[p][0], "hi": fill, "lo": fill, "cstop": None}
            for p in [q for q in present if q in held]:  # 2. inside the bar
                t, bar = held[p], values[p][at[p][i]]
                if getattr(strategies[p], "use_custom_stoploss", False):  # called at the open of the bar; the new level applies inside this bar and only tightens
                    wish = strategies[p].custom_stoploss(pair=p, trade=compat.TradeView(p, t, date), current_time=date, current_rate=bar[0], current_profit=t["side"] * (bar[0] / t["entry"] - 1), after_fill=False)
                    if wish is not None and np.isfinite(wish):
                        level = bar[0] * (1 + t["side"] * float(wish))
                        t["cstop"] = level if t["cstop"] is None else (max(t["cstop"], level) if t["side"] > 0 else min(t["cstop"], level))
                found = inside_bar(t, bar, int((date - t["date"]) / pd.Timedelta(minutes=1)), rules)
                if found:
                    close(p, found[0], found[1], date)
                else:
                    t["ref"] = max(t["ref"], bar[1]) if t["side"] > 0 else min(t["ref"], bar[2])  # used from the next bar on
                    t["hi"], t["lo"] = max(t["hi"], bar[1]), min(t["lo"], bar[2])
                    if getattr(strategies[p], "position_adjustment_enable", False) and not t.get("force"):  # looked at the close; done at the next open
                        cap = getattr(strategies[p], "max_entry_position_adjustment", -1)
                        wish = strategies[p].adjust_trade_position(trade=compat.TradeView(p, t, date), current_time=date, current_rate=bar[3], current_profit=t["side"] * (bar[3] / t["entry"] - 1), min_stake=0.0, max_stake=cash,
                                                                   current_entry_rate=bar[3], current_exit_rate=bar[3], current_entry_profit=t["side"] * (bar[3] / t["entry"] - 1),
                                                                   current_exit_profit=t["side"] * (bar[3] / t["entry"] - 1))
                        tag = None
                        if isinstance(wish, tuple):
                            wish, tag = wish
                        if wish and np.isfinite(wish) and not (wish > 0 and 0 <= cap <= t.get("adds", 0)):
                            t["adjust"] = (float(wish), tag)
                    if hasattr(strategies[p], "custom_exit"):  # looked at the close of the bar; the exit is at the next open, like a signal
                        why = strategies[p].custom_exit(pair=p, trade=compat.TradeView(p, t, date), current_time=date, current_rate=bar[3], current_profit=t["side"] * (bar[3] / t["entry"] - 1))
                        if why:
                            t["force"] = why if isinstance(why, str) else "custom_exit"
        for p in present:
            last[p] = values[p][at[p][i]][3]
        if live:  # 3. valued at the close
            equity[date] = cash + sum(t["stake"] + t["side"] * t["units"] * (last[p] - t["entry"]) for p, t in held.items())
        for p in present:  # 4. the strategy decides for the next bar
            row = values[p][at[p][i]]
            answer = strategies[p].on_bar(Bar(date, *row))
            wanted[p] = int(np.sign(answer)) if live and answer is not None and np.isfinite(answer) else 0
            fresh[p] = getattr(strategies[p], "entry_event", True) is not False
            tags[p] = (getattr(strategies[p], "enter_tag_now", None), getattr(strategies[p], "exit_tag_now", None))
    if not equity:
        raise UsageError("no bar in the period asked for")
    series = pd.Series(equity)
    gap = pd.Series(series.index).diff().median()
    begin = series.index[0] - (gap if pd.notna(gap) else pd.Timedelta(days=1))
    series = pd.concat([pd.Series([float(rules.cash)], index=[begin]), series])
    unclosed = [{"pair": p, "side": t["side"], "entered": t["date"], "entry": t["entry"], "stake": t["stake"],
                 "unrealised": t["side"] * t["units"] * (last[p] - t["entry"]) - t["fee"]} for p, t in held.items()]
    return Result(trades, unclosed, series, skipped, begin, {p: w for p, w in wanted.items() if w})


def trade_stats(trades):
    """Figures on closed trades, in money: profit factor is the money won over the money lost; ratios without meaning are None."""
    profit = np.array([t.profit for t in trades], dtype=float)
    won, lost = profit[profit > 0], profit[profit < 0]
    whole = [t for t in trades if t.reason != "partial_exit"]  # a part of a position that left is not a trade of its own for the count, the win rate and the extremes
    won_whole = sum(t.profit > 0 for t in whole)
    return {"closed_trades": len(whole), "win_rate": float(won_whole / len(whole)) if len(whole) else None,
            "profit_factor": float(won.sum() / -lost.sum()) if len(lost) else None, "profit": float(profit.sum()) if len(trades) else 0.0,
            "average_minutes": float(np.mean([t.minutes for t in whole])) if whole else None,
            "best": float(max(t.ratio for t in whole)) if whole else None, "worst": float(min(t.ratio for t in whole)) if whole else None}


def more_stats(trades, equity):
    """Figures a trader asks for beyond the headline ones: expectancy, SQN, streaks, time in a trade, drawdown dates, long/short split."""
    out = {}
    trades = [t for t in trades if t.reason != "partial_exit"]  # whole trades only: a cut is a part of one
    if len(trades):
        ratio = np.array([t.ratio for t in trades], float)
        profit = np.array([t.profit for t in trades], float)
        wins, losses = ratio[ratio > 0], ratio[ratio <= 0]
        out["expectancy"] = float(profit.mean())
        out["expectancy_ratio"] = float(ratio.mean())  # the average gain per trade, as a fraction of its stake
        out["sqn"] = float(np.sqrt(min(len(ratio), 100)) * ratio.mean() / ratio.std(ddof=1)) if len(ratio) > 2 and ratio.std(ddof=1) > 0 else None
        for key, want in (("max_consecutive_wins", True), ("max_consecutive_losses", False)):
            best = run = 0
            for r in ratio:
                run = run + 1 if (r > 0) == want else 0
                best = max(best, run)
            out[key] = best
        out["average_win"], out["average_loss"] = (float(wins.mean()) if len(wins) else None), (float(losses.mean()) if len(losses) else None)
        winners, losers = [t.minutes for t in trades if t.ratio > 0], [t.minutes for t in trades if t.ratio <= 0]
        out["minutes_winners"], out["minutes_losers"] = (float(np.mean(winners)) if winners else None), (float(np.mean(losers)) if losers else None)
        out["long_trades"], out["short_trades"] = sum(t.side > 0 for t in trades), sum(t.side < 0 for t in trades)
        out["long_profit"], out["short_profit"] = float(sum(t.profit for t in trades if t.side > 0)), float(sum(t.profit for t in trades if t.side < 0))
    if equity is not None and len(equity) > 2:
        peak = equity.cummax()
        under = equity < peak
        fall = (equity / peak - 1.0)
        trough = fall.idxmin()
        top = equity.loc[:trough].idxmax()
        out["drawdown_from"], out["drawdown_low"] = str(top), str(trough)
        out["drawdown_days"] = float((trough - top) / pd.Timedelta(days=1))
        longest, start, last = pd.Timedelta(0), None, equity.index[0]  # the longest time from a peak until the account is back at it
        for date, flag in under.items():
            if flag and start is None:
                start = last
            if not flag:
                last = date
            if not flag and start is not None:
                longest, start = max(longest, date - start), None
        if start is not None:
            longest = max(longest, equity.index[-1] - start)
        out["longest_under_water_days"] = float(longest / pd.Timedelta(days=1))
        daily = equity.groupby(equity.index.normalize()).last().pct_change().dropna()
        if len(daily):
            out["best_day"], out["worst_day"] = float(daily.max()), float(daily.min())
    return out


def by_pair(trades, frames, start=None):
    """Per pair: the closed trades, and what buying and holding did over the same period (from `start`, not from the warm-up bars)."""
    rows = []
    for p, f in frames.items():
        mine = [t for t in trades if t.pair == p]
        period = f if start is None else f[f.index >= start]
        rows.append({"pair": p, **trade_stats(mine), "market": float(period.close.iloc[-1] / period.close.iloc[0] - 1) if len(period) > 1 else None})
    return rows


def by_reason(trades):
    out = {}
    for t in trades:
        out.setdefault(t.reason, []).append(t)
    return [{"reason": r, "trades": len(ts), "profit": float(sum(t.profit for t in ts)), "win_rate": float(np.mean([t.profit > 0 for t in ts]))}
            for r, ts in sorted(out.items())]


def by_tag(trades):
    """Closed trades grouped by the entry tag and the exit tag of the strategy; empty when it uses none."""
    out = {}
    for t in trades:
        if t.enter_tag or t.exit_tag:
            out.setdefault((t.enter_tag or "—", t.exit_tag or "—"), []).append(t)
    return [{"enter_tag": e, "exit_tag": x, "trades": len(ts), "profit": float(sum(t.profit for t in ts)), "win_rate": float(np.mean([t.profit > 0 for t in ts]))}
            for (e, x), ts in sorted(out.items())]


def breakdown(trades, how):
    """Closed profit per day, week or month of the exit."""
    if not trades:
        return []
    frame = pd.DataFrame({"left": [t.left for t in trades], "profit": [t.profit for t in trades]})
    rule = {"day": "D", "week": "W", "month": "ME"}[how]
    grouped = frame.set_index("left").resample(rule)["profit"].agg(["count", "sum"])
    return [{"period": str(d.date()), "trades": int(c), "profit": float(s)} for d, (c, s) in grouped.iterrows() if c]


def decisions(strategy, frame):
    """What a strategy answers on each bar of a table, in order."""
    strategy.prepare(frame.copy())
    return np.array([float(strategy.on_bar(Bar(d, *row)) or 0.0) for d, row in zip(frame.index, frame[["open", "high", "low", "close", "volume"]].to_numpy())])


def causality(make, frame, config, rng):
    """The look-ahead check of `validate`, on decisions only: an answer must not change when the data after it is removed or altered."""
    from backproof.validate import check
    full = decisions(make(), frame)
    n = len(frame)
    cuts = sorted({int(x) for x in np.linspace(max(n // 5, 2), n - 2, min(config["validate"]["cut_points"], 4))})
    for k in cuts:
        altered = frame.copy()
        factor = np.exp(rng.normal(0, 0.2, n - k))
        for column in ("open", "high", "low", "close", "volume"):
            altered.iloc[k:, altered.columns.get_loc(column)] *= factor
        for how, part in (("removed", frame.iloc[:k]), ("altered", altered)):
            seen = decisions(make(), part)[:k]
            different = ~np.isclose(full[:k], seen)
            if different.any():
                return check("causality", "fail", f"LOOK-AHEAD: the decision of {frame.index[int(np.argmax(different))]:%Y-%m-%d} changes when later data is {how}")
    return check("causality", "pass", f"decisions never depended on later data ({len(cuts)} cut points)")


def _named(strategy, pair):
    strategy.pair = pair
    return strategy


def causality_all(make, frames, config):
    """The look-ahead check on the decisions of every pair; the first pair that fails is named."""
    from backproof.validate import check
    for pair, frame in frames.items():
        found = causality(lambda pair=pair: _named(make(), pair), frame, config, np.random.default_rng(config["seed"]))
        if found["status"] == "fail":
            return check("causality", "fail", f"{pair}: {found['summary']}")
    return check("causality", "pass", f"decisions of {len(frames)} pair(s) never depended on later data")
