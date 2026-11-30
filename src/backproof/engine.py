"""Event-driven daily backtester.

A strategy receives one finished bar at a time and answers with a target exposure between -1 (fully short) and 1 (fully
long). The order is filled at the NEXT bar's open with fee and slippage, so a decision can never use the price it trades at.
Short positions pay no borrowing or funding cost: results with shorts are optimistic.
"""
from collections import namedtuple

import numpy as np
import pandas as pd

Bar = namedtuple("Bar", "date open high low close volume")
Result = namedtuple("Result", "equity targets trades fees")


def run(prices, strategy, cash=10_000.0, fee=0.001, slippage=0.0005, trade_from=None):
    """Backtest. Bars before `trade_from` only feed the strategy; no order is placed for them."""
    strategy.prepare(prices.copy())
    units, target, pending, trades, paid = 0.0, 0.0, None, 0, 0.0
    start = None if trade_from is None else pd.Timestamp(trade_from)
    equity, targets = [], []
    for row in prices.itertuples():
        bar = Bar(row.Index, row.open, row.high, row.low, row.close, row.volume)
        if pending is not None:  # 1. fill the previous decision at today's open
            total = cash + units * bar.open
            delta = pending * max(total, 0) / bar.open - units
            price = bar.open * (1 + slippage if delta > 0 else 1 - slippage)
            if delta > 0 and units >= 0:  # a long never spends more than the cash it has, fee included
                delta = min(delta, max(cash, 0) / (price * (1 + fee)))
            cost = abs(delta) * price * fee
            cash -= delta * price + cost
            units += delta
            paid += cost
            trades += 1
            pending = None
        value = cash + units * bar.close  # 2. mark to market
        if value <= 0:  # ruined: the account is closed
            cash, units, value = 0.0, 0.0, 0.0
        equity.append(value)
        wanted = strategy.on_bar(bar)  # 3. decide, for tomorrow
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
    return Result(series, targets, trades, paid)


def max_drawdown(equity):
    values = np.asarray(equity, dtype=float)
    return float((values / np.maximum.accumulate(values) - 1).min())


def returns(equity):
    return equity.pct_change().replace([np.inf, -np.inf], np.nan).dropna()


def metrics(equity, periods=365):
    r = returns(equity)
    years = max(len(r), 1) / periods
    total = equity.iloc[-1] / equity.iloc[0] - 1
    std = r.std() if len(r) > 1 else 0.0
    downside = np.sqrt((np.minimum(r, 0) ** 2).mean()) if len(r) else 0.0
    return {
        "return": float(total),
        "cagr": float((1 + total) ** (1 / years) - 1) if total > -1 else -1.0,
        "volatility": float(std * np.sqrt(periods)),
        "sharpe": float(r.mean() / std * np.sqrt(periods)) if std > 1e-12 else 0.0,
        "sortino": float(r.mean() / downside * np.sqrt(periods)) if downside > 1e-12 else 0.0,
        "max_drawdown": max_drawdown(equity),
    }
