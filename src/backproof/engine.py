"""Event-driven backtester, for daily or intraday bars.

A strategy receives one finished bar at a time and answers with a target exposure between -1 (fully short) and 1 (fully
long). The order is filled at the NEXT bar's open with fee and slippage, so a decision can never use the price it trades at.
Short positions pay no borrowing or funding cost: results with shorts are optimistic.

Stops and targets (`stop_loss`, or the plain `stoploss` of a rules strategy, and `take_profit`, as fractions of the entry price) act inside a bar. A single bar does not say
which of the two was reached first, so the stop is assumed to come first and such bars are counted as ambiguous. Give finer
`detail` bars to replay what happened inside each bar.
"""
from collections import namedtuple

import numpy as np
import pandas as pd

from backproof.workspace import UsageError

Bar = namedtuple("Bar", "date open high low close volume")
Result = namedtuple("Result", "equity targets trades fees stops takes ambiguous rounds", defaults=(0, 0, 0, ()))
Round = namedtuple("Round", "entered left result side", defaults=(1,))  # one position, from flat or the other side until closed
DAY = pd.Timedelta(days=1)


def periods_per_year(prices, days="auto"):
    """Bars per year, used to annualise ratios.

    "auto" counts them from the dates: about 365 for a market open every day, 261 for weekdays, and the real number of bars
    for intraday session data. A number is the trading days per year, multiplied by the bars in a day for intraday data.
    """
    if len(prices) < 2:
        return 365.25 if days == "auto" else days
    if days == "auto":
        span = (prices.index[-1] - prices.index[0]) / pd.Timedelta(days=365.25)
        return float((len(prices) - 1) / span)
    step = prices.index.to_series().diff().median()
    return days * max(int(round(DAY / step)), 1) if step < DAY else days * min(DAY / step, 1)


def exit_level(side, entry, stop, take, high, low, opening, take_first=False):
    """(price, kind, ambiguous) if a stop or target is reached inside this bar, else None.

    The stop is assumed to come first, unless `take_first` asks for the flattering order. A bar that opens beyond a level has
    reached that one first, whatever the assumption.
    """
    stop_price = entry * (1 - side * stop) if stop else None
    take_price = entry * (1 + side * take) if take else None
    adverse, favourable = (low, high) if side > 0 else (high, low)
    stopped = stop_price is not None and side * (adverse - stop_price) <= 0
    taken = take_price is not None and side * (favourable - take_price) >= 0
    stop_gap = stopped and side * (opening - stop_price) <= 0
    take_gap = taken and side * (opening - take_price) >= 0
    both = stopped and taken and not (stop_gap or take_gap)
    if taken and (take_gap or (not stop_gap and (take_first or not stopped))):
        return (opening if take_gap else take_price), "take", both
    if stopped:  # a gap beyond the stop fills at the open, which is worse than the stop
        return (opening if stop_gap else stop_price), "stop", both
    return None


def run(prices, strategy, cash=10_000.0, fee=0.001, slippage=0.0005, trade_from=None, detail=None, take_first=False, slippage_model=None):
    """Backtest. Bars before `trade_from` only feed the strategy; no order is placed for them.

    `slippage_model`: a `backproof.slippage.Model`; its extra slippage (volatility and order size, known at the previous close) is
    added to `slippage` on every fill, stops and targets included.

    `detail`: finer bars of the same market, used only to replay stops and targets inside each bar.
    `take_first`: when a bar reaches both, assume the target came first (only used to measure how much the order matters).
    """
    from backproof import trades as pairs_mode
    pairs_mode.refuse_pairs_only(strategy, single_market=True)
    strategy.prepare(prices.copy())
    known = None if slippage_model is None else slippage_model.known(prices)

    def rate(i, order):  # the slippage of an order placed after bar i-1 closed
        return slippage if known is None else slippage + float(slippage_model.extra(known[0][i - 1], known[1][i - 1], order))
    units, target, pending, trades, paid = 0.0, 0.0, None, 0, 0.0
    start = None if trade_from is None else pd.Timestamp(trade_from)
    equity, targets = [], []
    stop, take = strategy.stop_level(), getattr(strategy, "take_profit", None)
    entry, stops, takes, ambiguous = None, 0, 0, 0
    rounds, opened = [], None  # opened: (date, account value just before the position was taken)
    fine = None
    if detail is not None and (stop or take):
        step = prices.index.to_series().diff().median()
        starts = detail.index.searchsorted(prices.index)
        ends = detail.index.searchsorted(prices.index[1:].append(pd.DatetimeIndex([prices.index[-1] + step])))
        fine = (detail[["open", "high", "low"]].to_numpy(), starts, ends)
    for i, row in enumerate(prices.itertuples()):
        bar = Bar(row.Index, row.open, row.high, row.low, row.close, row.volume)
        if pending is not None:  # 1. fill the previous decision at today's open
            total = cash + units * bar.open
            delta = pending * max(total, 0) / bar.open - units
            slip = rate(i, delta * bar.open)
            price = bar.open * (1 + slip if delta > 0 else 1 - slip)
            if delta > 0 and units >= 0:  # a long never spends more than the cash it has, fee included
                delta = min(delta, max(cash, 0) / (price * (1 + fee)))
            cost = abs(delta) * price * fee
            before, held_cash = units, cash
            cash -= delta * price + cost
            units += delta
            paid += cost
            trades += abs(delta) > 1e-12  # asking to stay flat after a stop is not a trade
            pending = None
            was, now = abs(before) >= 1e-12, abs(units) >= 1e-12
            if was and (not now or np.sign(units) != np.sign(before)):  # closed, possibly turned to the other side
                value = cash if not now else held_cash + before * price - abs(before) * price * fee
                rounds.append(Round(opened[0], bar.date, value / opened[1] - 1, int(np.sign(before))))
                opened = (bar.date, value) if now else None
            elif now and not was:
                opened = (bar.date, held_cash)
            if abs(units) < 1e-12:
                entry = None
            elif entry is None or np.sign(units) != np.sign(before):
                entry = price  # adding to a position keeps the first entry price
        if entry is not None and (stop or take):  # 1b. stops and targets inside the bar
            inside = [(bar.open, bar.high, bar.low)]
            replayed = fine is not None and fine[2][i] > fine[1][i]
            if replayed:
                inside = fine[0][fine[1][i]:fine[2][i]]
            side = np.sign(units)
            for opening, high, low in inside:
                hit = exit_level(side, entry, stop, take, high, low, opening, take_first)
                if hit:
                    level, kind, both = hit
                    price = level * (1 - side * rate(i, units * level))
                    cost = abs(units) * price * fee
                    cash += units * price - cost
                    paid += cost
                    trades += 1
                    units, entry = 0.0, None  # no new order until the strategy changes its answer
                    rounds.append(Round(opened[0], bar.date, cash / opened[1] - 1, int(side)))
                    opened = None
                    stops += kind == "stop"
                    takes += kind == "take"
                    ambiguous += bool(both)
                    break
        value = cash + units * bar.close  # 2. mark to market
        if value <= 0:  # ruined: the account is closed
            side_held = int(np.sign(units)) or 1
            cash, units, value = 0.0, 0.0, 0.0
            if opened:
                rounds.append(Round(opened[0], bar.date, -1.0, side_held))
                opened = None
        equity.append(value)
        wanted = strategy.on_bar(bar)  # 3. decide, for tomorrow
        if isinstance(wanted, (str, bytes)) or (wanted is not None and np.ndim(wanted) != 0):
            raise UsageError(f"{type(strategy).__name__}.on_bar must return a number between -1 and 1, not {type(wanted).__name__}")
        wanted = 0.0 if wanted is None or not np.isfinite(wanted) else float(np.clip(wanted, -1, 1))
        if start is not None and bar.date < start:
            wanted = 0.0
        targets.append(wanted)
        if wanted != target:
            target = pending = wanted
    series = pd.Series(equity, index=prices.index)
    targets = pd.Series(targets, index=prices.index)
    if start is not None:
        series, targets = series.loc[start:], targets.loc[start:]
    return Result(series, targets, int(trades), float(paid), int(stops), int(takes), int(ambiguous), tuple(rounds))


def compound(cash, returns, start):
    """Equity from the returns of consecutive bars, beginning with `cash` at the close of the bar before the first one."""
    return pd.concat([pd.Series([float(cash)], index=[start]), cash * (1 + returns).cumprod()])


def trade_stats(rounds):
    """Figures on closed positions. A ratio that has no meaning (no trade, or no losing one) is None, not zero."""
    results = np.array([r.result for r in rounds], dtype=float)
    won, lost = results[results > 0], results[results < 0]
    return {"round_trips": len(results),
            "win_rate": float(len(won) / len(results)) if len(results) else None,
            "profit_factor": float(won.sum() / -lost.sum()) if len(lost) else None,
            "average_win": float(won.mean()) if len(won) else None,
            "average_loss": float(lost.mean()) if len(lost) else None}


def max_drawdown(equity):
    values = np.asarray(equity, dtype=float)
    return float((values / np.maximum.accumulate(values) - 1).min())


def returns(equity):
    return equity.pct_change().replace([np.inf, -np.inf], np.nan).dropna()


def metrics(equity, periods=365.25):
    r = returns(equity)
    years = max(len(r), 1) / periods
    total = equity.iloc[-1] / equity.iloc[0] - 1
    std = r.std() if len(r) > 1 else 0.0
    downside = np.sqrt((np.minimum(r, 0) ** 2).mean()) if len(r) else 0.0
    cagr = float((1 + total) ** (1 / years) - 1) if total > -1 else -1.0
    drawdown = max_drawdown(equity)
    return {
        "return": float(total),
        "cagr": cagr,
        "volatility": float(std * np.sqrt(periods)),
        "sharpe": float(r.mean() / std * np.sqrt(periods)) if std > 1e-12 else 0.0,
        "sortino": float(r.mean() / downside * np.sqrt(periods)) if downside > 1e-12 else 0.0,
        "max_drawdown": drawdown,
        "calmar": float(cagr / -drawdown) if drawdown < -1e-12 and np.isfinite(cagr) else None,
    }
