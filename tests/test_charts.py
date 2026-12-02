"""The charts: what they show must match the figures they come from."""
import json

import numpy as np
import pandas as pd
import pytest

from backproof import charts, engine

from conftest import make_prices
from test_cli import home, run  # noqa: F401  (the command line fixture)


def test_candles_show_the_latest_bars_and_where_trades_happened():
    prices = make_prices(np.linspace(100, 130, 400))
    rounds = (engine.Round(prices.index[10], prices.index[20], 0.1, 1),  # too old to be shown
              engine.Round(prices.index[390], prices.index[395], -0.02, -1))
    graph = charts.candles("x", prices, rounds)
    assert len(graph["x"]) == charts.CANDLES and graph["bars"][-1][3] == 130
    assert [(m["what"], m["side"], m["at"]) for m in graph["marks"]] == [("entry", "sell", 140), ("exit", "buy", 145)]
    assert graph["marks"][1]["result"] == -0.02 and graph["marks"][0]["price"] == pytest.approx(prices.open.iloc[390])


def test_monthly_returns_compound_to_the_total():
    equity = pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, 0.01, 800))), index=pd.date_range("2020-03-15", periods=800))
    graph = charts.monthly(equity)
    values = [v for row in graph["values"] for v in row if v is not None]
    assert np.prod(1 + np.array(values)) == pytest.approx(equity.iloc[-1] / equity.iloc[0], rel=1e-4)
    assert graph["y"][0] == "2020" and graph["values"][0][:2] == [None, None]


def test_a_fan_keeps_order_of_its_bands_and_the_real_path():
    paths = np.random.default_rng(0).normal(0, 1, (500, 2000)).cumsum(axis=1)
    graph = charts.fan("x", list(range(2000)), paths, paths[0], "real")
    assert len(graph["x"]) == charts.POINTS and graph["series"][0]["values"][-1] == pytest.approx(paths[0, -1], abs=1e-5)
    low, middle, high = (np.array(graph["bands"][k]) for k in ("p5", "p50", "p95"))
    assert (low <= middle).all() and (middle <= high).all()


WANTED = {("backtest", "-s", "DipBuyer"): {"candles", "line", "heatmap", "histogram"}, ("validate", "-s", "SmaCross"): {"band", "histogram", "bars"},
          ("stress", "-s", "DipBuyer"): {"candles", "band", "histogram"}, ("overfit", "-s", "SmaCross"): {"histogram"},
          ("surface",): {"xy", "heatmap"}, ("var",): {"line", "histogram"}, ("hedge", "--scenarios", "500"): {"bars", "histogram"},
          ("cointegration", "DEMO_A", "DEMO_B"): {"line"}, ("portfolio", "DEMO_A", "DEMO_B", "DEMO_C"): {"heatmap", "line"},
          ("pairs", "DEMO_B", "DEMO_A"): {"line"}, ("ml-cv", "--models", "ridge"): {"bars"}, ("kelly", "--win-rate", "0.6", "--odds", "1"): {"xy"},
          ("frontier", "DEMO_A", "DEMO_B"): {"xy", "bars"}, ("kalman", "DEMO_A", "DEMO_B"): {"line"}}


@pytest.mark.parametrize("command", list(WANTED), ids=lambda c: c[0])
def test_the_stored_report_has_its_charts(home, command):
    code, out = run(home, *command, "--json")
    found = json.loads(out)
    stored = json.loads(open(found["report"].replace(".md", ".json"), encoding="utf-8").read(), parse_constant=lambda c: pytest.fail(c))
    assert code in (0, 1) and WANTED[command] <= {g["type"] for g in stored["charts"]}
    assert "charts" not in found and "fan" not in out and '"paths": [' not in out
