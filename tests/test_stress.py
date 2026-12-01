"""Trade figures and the stress report, on cases whose answer is known by hand."""
import json

import numpy as np
import pandas as pd
import pytest

from backproof import charts, data, engine, stress, strategy
from backproof.strategy import Strategy

from conftest import make_prices
from test_cli import home, run  # noqa: F401  (the command line fixture)


class Script(Strategy):
    def __init__(self, targets, **levels):
        super().__init__()
        self.targets = iter(targets)
        for name, value in levels.items():
            setattr(self, name, value)

    def on_bar(self, bar):
        return next(self.targets)


def free(prices, s):
    return engine.run(prices, s, fee=0.0, slippage=0.0)


def test_closed_trades_and_their_figures():
    # buy at 100, leave at 110 (+10%); buy at 100, leave at 95 (-5%); open at the end: not counted
    prices = make_prices([100, 100, 110, 100, 100, 95, 100, 120], opens=[100, 100, 100, 110, 100, 100, 95, 100])
    result = free(prices, Script([1, 1, 0, 1, 1, 0, 1, 1]))
    assert [round(r.result, 6) for r in result.rounds] == [0.1, -0.05]
    found = engine.trade_stats(result.rounds)
    assert found["round_trips"] == 2 and found["win_rate"] == 0.5 and found["profit_factor"] == pytest.approx(2.0)


def test_turning_from_long_to_short_closes_one_trade_and_opens_another():
    prices = make_prices([100, 100, 120, 120, 90, 90], opens=[100, 100, 100, 120, 120, 90])
    result = free(prices, Script([1, 1, -1, -1, 0, 0]))
    assert [round(r.result, 6) for r in result.rounds] == [0.2, 0.25]
    assert result.equity.iloc[-1] == pytest.approx(10_000 * 1.2 * 1.25)


def test_a_stop_closes_the_trade_although_the_wanted_position_does_not_change():
    prices = make_prices([100, 100, 90, 90, 90], opens=[100, 100, 100, 90, 90])
    result = free(prices, Script([1] * 5, stop_loss=0.05))
    assert result.stops == 1 and [round(r.result, 6) for r in result.rounds] == [-0.05]


def test_the_compounded_trades_give_the_final_value_when_the_account_ends_flat(ws):
    prices = data.load(ws, "DEMO_A")
    base = strategy.get(ws, "DipBuyer")
    result = engine.run(prices, base())
    assert len(result.rounds) > 20 and result.stops and result.takes
    # long only: at the close of the bar where the last trade was left, the account is all cash and holds every trade's result
    closed = 10_000 * np.prod([1 + r.result for r in result.rounds])
    assert closed == pytest.approx(result.equity.loc[result.rounds[-1].left], rel=1e-9)


def test_ratios_without_meaning_are_none():
    flat = engine.metrics(pd.Series([100.0, 100, 100], index=pd.date_range("2024-01-01", periods=3)))
    assert flat["calmar"] is None
    assert engine.trade_stats(()) == {"round_trips": 0, "win_rate": None, "profit_factor": None, "average_win": None, "average_loss": None}
    assert engine.trade_stats((engine.Round(0, 1, 0.1),))["profit_factor"] is None
    falling = engine.metrics(pd.Series([100.0, 80, 90], index=pd.date_range("2024-01-01", periods=3)), periods=2)
    assert falling["calmar"] == pytest.approx(falling["cagr"] / 0.2)


class Tuned(Strategy):
    params = {"n": 20, "shift": 0.5}

    def on_bar(self, bar):
        return 1.0


def surrounded(monkeypatch, sharpe_of):
    monkeypatch.setattr(stress, "_sharpe", lambda prices, s, *a: {"sharpe": sharpe_of(s.p), "return": 0.0})
    return stress.settings(Tuned, Tuned.params, None, None, None, 2.0, 365)


def test_a_lone_spike_is_fragile_and_a_plateau_is_not_praised(monkeypatch):
    spike = surrounded(monkeypatch, lambda p: -1.0)
    assert spike["status"] == "fragile" and spike["share_positive"] == 0
    plateau = surrounded(monkeypatch, lambda p: 1.8)
    assert plateau["status"] == "info" and "not evidence of skill" in plateau["summary"] and len(plateau["variants"]) == 8
    assert stress.neighbours(20) == [16, 18, 22, 24] and stress.neighbours(2) == [1, 3] and stress.neighbours("a") == []


def test_trade_order_changes_the_road_not_the_end():
    results = [0.05] * 20 + [-0.05] * 10  # losses all at the end: the deepest road to this result
    found, graph = stress.trade_order(tuple(engine.Round(0, 0, r) for r in results), 0)
    assert found["seen"] == pytest.approx(0.95**10 - 1) and found["median"] > found["seen"] and found["share_deeper"] == 0
    road, drawdowns = graph
    assert sum(drawdowns["counts"]) == stress.SHUFFLES
    ends = {k: v[-1] for k, v in road["bands"].items()}
    assert max(ends.values()) - min(ends.values()) < 1e-5 and road["series"][0]["values"][-1] == pytest.approx(ends["p50"], abs=1e-5)
    assert stress.trade_order((engine.Round(0, 0, 0.1),) * 5, 0)[0]["status"] == "n/a"


def test_each_bar_takes_the_regime_known_before_it(quick):
    rng = np.random.default_rng(0)
    scale = np.where((np.arange(1200) // 100) % 2, 0.04, 0.005)
    prices = make_prices(100 * np.exp(np.cumsum(rng.normal(0, 1, 1200) * scale)))
    equity = pd.Series(10_000.0, index=prices.index)
    found, _ = stress.by_regime(prices, equity, quick, 365)
    rows = {r["regime"]: r for r in found["regimes"]}
    assert rows["calm"]["bars"] + rows["turbulent"]["bars"] == 1198 and 400 < rows["turbulent"]["bars"] < 800
    assert rows["calm"]["return"] == 0 and rows["calm"]["sharpe"] is None
    later = prices.copy()
    later.iloc[-1, later.columns.get_loc("close")] *= 3  # a crash on the last bar must not label itself
    again = {r["regime"]: r["bars"] for r in stress.by_regime(later, equity, quick, 365)[0]["regimes"]}
    assert again == {k: v["bars"] for k, v in rows.items()}


def test_long_lines_are_thinned_without_losing_the_worst_drawdown():
    equity = pd.Series(100.0, index=pd.date_range("2000-01-01", periods=5000))
    equity.iloc[2345] = 50.0
    graph = charts.drawdown("x", {"a": equity})
    assert len(graph["x"]) == charts.POINTS and min(graph["series"][0]["values"]) == -0.5
