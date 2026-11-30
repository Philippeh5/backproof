"""Mistakes a first-time user actually made, each of which once passed silently or crashed."""
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from backproof import data, engine, strategy, validate
from backproof.workspace import UsageError

from conftest import make_prices
from test_cli import home, run  # noqa: F401  (the command line fixture)


def finer(prices, factor=4, scale=1.0):
    index = pd.date_range(prices.index[0], periods=len(prices) * factor, freq=(prices.index[1] - prices.index[0]) / factor)
    frame = prices.loc[prices.index.repeat(factor)].set_axis(index) * 1.0
    frame[["open", "high", "low", "close"]] *= scale
    return frame


def test_detail_of_another_market_or_too_coarse_or_partial_is_refused(ws):
    prices = data.load(ws, "DEMO_A").iloc[:200]
    data.check_detail(prices, finer(prices), "x")
    with pytest.raises(UsageError, match="same market"):
        data.check_detail(prices, finer(prices, scale=0.4), "x")
    with pytest.raises(UsageError, match="not finer"):
        data.check_detail(prices, prices, "x")
    with pytest.raises(UsageError, match="covers"):
        data.check_detail(prices, finer(prices).iloc[:20], "x")


@pytest.mark.parametrize("command", [["backtest"], ["validate"]])
@pytest.mark.parametrize("detail", ["DEMO_B", "DEMO_A"])
def test_both_commands_refuse_a_wrong_detail_file(home, command, detail):
    code, out = run(home, *command, "-s", "DipBuyer", "--detail", detail, "--json")
    assert code == 2 and detail in json.loads(out)["error"], out


@pytest.mark.parametrize("value", ["2025-13-01", "yesterday", "03/04/2024", "2024"])
def test_unclear_dates_are_refused(home, value):
    for option in ("--start", "--end"):
        code, out = run(home, "backtest", "-s", "SmaCross", option, value, "--json")
        assert code == 2 and "YYYY-MM-DD" in json.loads(out)["error"], out


@pytest.mark.parametrize("row,word", [("2020-01-02,1,2,1,x,1", "number"), ("2020-01-02,5,2,1,5,1", "high"), ("2020-01-02,1,2,1,1,lots", "volume"),
                                      ("not-a-date,1,2,1,1,1", "date")])
def test_broken_files_are_explained(ws, row, word):
    path = ws.data / "BROKEN.csv"
    path.write_text("date,open,high,low,close,volume\n2020-01-01,1,2,1,1,1\n" + row + "\n")
    try:
        with pytest.raises(UsageError, match=word):
            data.load(ws, "BROKEN")
    finally:
        path.unlink()


def test_symbol_hints(ws):
    for typed in ("demo_a", "DEMO_A.csv"):
        with pytest.raises(UsageError, match="did you mean DEMO_A"):
            data.load(ws, typed)


def candle(day):
    t = int(datetime(2024, 1, day, tzinfo=timezone.utc).timestamp() * 1000)
    return [t, "10", "12", "9", "11", "100", t + 86_399_999]


def test_a_new_download_never_shortens_a_history(ws, monkeypatch):
    path = ws.data / "KEEP.csv"
    monkeypatch.setattr(data, "_get", lambda url: [candle(d) for d in range(1, 8)])
    data.download(ws, "KEEP", "2024-01-01")
    monkeypatch.setattr(data, "_get", lambda url: [candle(d) for d in range(6, 10)])
    out = data.download(ws, "KEEP", "2024-01-06")
    assert (out["rows"], out["first"], out["last"], out["kept_from_before"]) == (9, "2024-01-01", "2024-01-09", 5)
    assert len(data.load(ws, "KEEP")) == 9
    path.unlink()


def test_a_download_that_would_leave_a_hole_is_refused(ws, monkeypatch):
    path = ws.data / "HOLE.csv"
    monkeypatch.setattr(data, "_get", lambda url: [candle(d) for d in range(1, 4)])
    data.download(ws, "HOLE", "2024-01-01")
    before = path.read_text()
    monkeypatch.setattr(data, "_get", lambda url: [candle(d) for d in range(6, 9)])
    with pytest.raises(UsageError, match="hole"):
        data.download(ws, "HOLE", "2024-01-06")
    assert path.read_text() == before
    monkeypatch.setattr(data, "_get", lambda url: [candle(d) for d in range(4, 6)])
    assert data.download(ws, "HOLE", "2024-01-04")["rows"] == 5  # the very next candle is no hole
    path.unlink()


def test_levels_set_from_parameters_are_seen_everywhere(ws, quick):
    base = strategy.get(ws, "DipBuyer")

    class FromParams(base):
        params = {**base.params, "stop": 0.02, "target": 0.006}
        stop_loss = take_profit = None

        def setup(self):
            super().setup()
            self.stop_loss, self.take_profit = self.p["stop"], self.p["target"]

    prices = data.load(ws, "DEMO_A")
    found = validate.fill_detail(FromParams, {}, prices, quick, None)
    assert found["status"] != "n/a" and "target_first" in found["returns"]
    original = engine.run(prices, FromParams())
    replay = engine.run(prices, validate.Replay(original.targets, like=FromParams()))
    pd.testing.assert_series_equal(original.equity, replay.equity)


def test_overfitting_says_why_it_warns(quick, monkeypatch):
    found = {"pbo": 0.43, "splits": 924, "share_unseen_loss": 0.01, "chosen_sharpe_seen": 0.05, "chosen_sharpe_unseen": 0.02}
    monkeypatch.setattr(validate.overfit, "pbo", lambda returns, blocks: found)
    out = validate.judge_overfitting(np.zeros((500, 4)), 4, quick, 365.25)
    assert out["status"] == "warn" and "warns from 25%" in out["summary"]
    assert out["chosen_sharpe_seen"] == pytest.approx(0.05 * np.sqrt(365.25))


def test_counts_are_numbers_and_overfitting_sharpes_are_annualised(home):
    code, out = run(home, "backtest", "-s", "DipBuyer", "--json")
    found = json.loads(out)
    assert code == 0 and all(type(found[k]) is int for k in ("trades", "stops", "targets_reached", "ambiguous_bars"))
    shown = json.loads(run(home, "overfit", "-s", "SmaCross", "--json")[1])
    assert abs(shown["chosen_sharpe_seen"]) > 0.2, shown  # per bar it would be around 0.04
    checked = json.loads(run(home, "validate", "-s", "SmaCross", "--json")[1])
    same = next(c for c in checked["checks"] if c["check"] == "overfitting")
    assert same["chosen_sharpe_seen"] == pytest.approx(shown["chosen_sharpe_seen"])


def test_other_settings_do_not_replace_the_standard_report(home):
    standard = json.loads(run(home, "backtest", "-s", "SmaCross", "--json")[1])["report"]
    other = json.loads(run(home, "backtest", "-s", "SmaCross", "--param", "fast=10", "--json")[1])["report"]
    again = json.loads(run(home, "backtest", "-s", "SmaCross", "--param", "fast=10", "--json")[1])["report"]
    assert standard.endswith("backtest_SmaCross_DEMO_A.md") and other != standard and again == other


def test_messages(home):
    code, out = run(home, "backtest", "-s", "CrossMomentum", "--json")
    assert code == 2 and "--symbols" in json.loads(out)["error"]
    code, out = run(home, "optimize", "-s", "SmaCross", "--top", "3")
    assert "showing 3" in out
    code, out = run(home, "validate", "-s", "Cheater")
    assert code == 1 and "Not being rejected" not in out


def test_a_single_level_does_not_talk_about_an_order(ws, quick):
    cls = type("OnlyStop", (strategy.get(ws, "DipBuyer"),), {"take_profit": None})
    found = validate.fill_detail(cls, cls.params, data.load(ws, "DEMO_A"), quick, None)
    assert "target first" not in found["summary"] and "target_first" not in found.get("returns", {})
