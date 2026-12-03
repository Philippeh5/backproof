"""Kelly, trees, the frontier, the Kalman hedge ratio and paper trading, from the command line."""
import json
import shutil

import numpy as np
import pytest

from backproof.quant import options
from backproof.workspace import create

from test_cli import home, run  # noqa: F401  (the command line fixture)


def ok(home, *args):
    code, out = run(home, *args, "--json")
    assert code == 0, out
    return json.loads(out)


def refused(home, *args):
    code, out = run(home, *args, "--json")
    assert code == 2, out
    return json.loads(out)["error"]


def test_kelly_for_a_bet_a_strategy_and_an_asset(home):
    assert ok(home, "kelly", "--win-rate", "0.6", "--odds", "1")["kelly_fraction"] == pytest.approx(0.2)
    assert ok(home, "kelly", "--win-rate", "0.4", "--odds", "1")["kelly_fraction"] == 0.0
    asset = ok(home, "kelly", "--symbol", "DEMO_A")
    assert 0 <= asset["kelly_fraction"] <= 5 and asset["half_kelly"] == pytest.approx(asset["kelly_fraction"] / 2)
    assert 0 <= ok(home, "kelly", "-s", "SmaCross")["kelly_fraction"] <= 5
    assert "odds" in refused(home, "kelly", "--win-rate", "0.6")
    assert "between 0 and 1" in refused(home, "kelly", "--win-rate", "1.5", "--odds", "1")
    assert "positive edge" in run(home, "kelly", "--win-rate", "0.3", "--odds", "1")[1]


def test_the_tree_agrees_with_black_scholes_and_prices_early_exercise(home):
    european = ok(home, "tree", "--spot", "100", "--strike", "105", "--days", "270", "--vol", "0.3", "--rate", "0.04", "--style", "european", "--steps", "800")
    exact = float(options.bs_price(100.0, 105.0, 270 / 365, 0.04, 0.3, "call"))
    assert european["tree_price"] == pytest.approx(exact, abs=0.02) and european["black_scholes"] == pytest.approx(exact)
    american = ok(home, "tree", "--spot", "100", "--strike", "110", "--days", "365", "--vol", "0.2", "--rate", "0.08", "--type", "put", "--steps", "400")
    assert american["early_exercise_premium"] > 0.05 and american["style"] == "american"
    assert "steps" in refused(home, "tree", "--spot", "100", "--strike", "100", "--days", "30", "--vol", "0.2", "--steps", "2")
    assert refused(home, "tree", "--spot", "100", "--strike", "100", "--days", "30", "--vol", "-1")


def test_the_frontier_gives_long_only_weights_that_sum_to_one(home):
    found = ok(home, "frontier", "DEMO_A", "DEMO_B", "DEMO_C")
    for row in found["portfolios"]:
        weights = list(row["weights"].values())
        assert sum(weights) == pytest.approx(1, abs=1e-6) and min(weights) >= -1e-9
    low, best = found["portfolios"]
    assert low["volatility"] <= best["volatility"] + 1e-9 and best["sharpe"] >= low["sharpe"] - 1e-9
    vols = [p["volatility"] for p in found["frontier"]]
    assert vols == sorted(vols) and 10 <= len(vols) <= 25
    free = ok(home, "frontier", "DEMO_A", "DEMO_B", "--allow-short")
    assert free["long_only"] is False and "hindsight" in run(home, "frontier", "DEMO_A", "DEMO_B")[1]
    assert "at least two" in refused(home, "frontier", "DEMO_A")
    assert refused(home, "frontier", "DEMO_A", "DEMO_A")


def test_the_kalman_hedge_ratio_command(home):
    found = ok(home, "kalman", "DEMO_A", "DEMO_B")
    assert np.isfinite(found["hedge_ratio_now"]) and found["forecast_error_std"] > 0 and found["process"] == 1e-5
    assert ok(home, "kalman", "DEMO_A", "DEMO_B", "--process", "0.001")["process"] == 0.001
    assert refused(home, "kalman", "DEMO_A", "DEMO_A")


@pytest.fixture(scope="module")
def paper_home(tmp_path_factory):
    root = tmp_path_factory.mktemp("paper")
    create(root)
    for new, old in (("BTCUSDT", "DEMO_A"), ("ETHUSDT", "DEMO_B")):
        shutil.copy(root / "data" / f"{old}.csv", root / "data" / f"{new}.csv")
    return root


def paper(root, *extra):
    return run(root, "paper", "-s", "SmaCross", "--pairs", "BTC/USDT", "ETH/USDT", "--no-download", "--stake-amount", "500", "--since", "20230101", *extra, "--json")


def test_paper_trading_tells_the_backtest_story_and_sends_nothing(paper_home):
    code, out = paper(paper_home, "--once")
    story = json.loads(out)
    assert code == 0 and story["valid"] and story["closed"] and story["as_of"].startswith("2025-11-04")
    backtest = json.loads(run(paper_home, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "ETH/USDT", "--stake-amount", "500", "--timerange", "20230101-", "--json")[1])
    assert [round(t["profit"], 6) for t in story["closed"]] == [round(t["profit"], 6) for t in backtest["trades"]]
    assert (paper_home / "results" / "paper_SmaCross_BTC_USDT_ETH_USDT.json").is_file() or list((paper_home / "results").glob("paper_*.json"))
    text = run(paper_home, "paper", "-s", "SmaCross", "--pairs", "BTC/USDT", "ETH/USDT", "--no-download", "--stake-amount", "500", "--since", "20230101", "--once")[1]
    assert "No order was sent anywhere" in text


def test_a_second_cycle_reports_nothing_new_and_a_stop_file_ends_the_loop(paper_home, capfd):
    paper(paper_home, "--once")
    capfd.readouterr()
    code, _ = run(paper_home, "paper", "-s", "SmaCross", "--pairs", "BTC/USDT", "ETH/USDT", "--no-download", "--stake-amount", "500", "--since", "20230101",
                  "--max-runs", "2", "--every", "0")
    assert code == 0
    (paper_home / "STOP").write_text("")
    try:
        code, out = run(paper_home, "paper", "-s", "SmaCross", "--pairs", "BTC/USDT", "--no-download", "--stake-amount", "500", "--since", "20230101", "--every", "0")
        assert code == 0 and out.count("[2025-") == 1  # one cycle, then the kill switch
    finally:
        (paper_home / "STOP").unlink()


def test_paper_trading_refuses_an_unlimited_stake_and_unknown_pairs(paper_home):
    code, out = run(paper_home, "paper", "-s", "SmaCross", "--pairs", "BTC/USDT", "--no-download", "--once", "--json")
    assert code == 2 and "stake amount" in json.loads(out)["error"]
    code, out = run(paper_home, "paper", "-s", "SmaCross", "--pairs", "XRP/USDT", "--no-download", "--stake-amount", "10", "--once", "--json")
    assert code == 2 and "download-data" in json.loads(out)["error"]


def test_convert_data_round_trips_csv_through_json_without_changing_a_value(tmp_path):
    import pandas as pd
    from test_cli import run as cli
    from backproof.workspace import create
    create(tmp_path)
    before = pd.read_csv(tmp_path / "data" / "DEMO_A.csv", parse_dates=["date"], index_col="date")
    code, out = cli(tmp_path, "convert-data", "--format-to", "json", "--pairs", "DEMO_A", "--json")
    assert code == 0 and __import__("json").loads(out)["converted"] == ["DEMO_A"] and (tmp_path / "data" / "DEMO_A.json").is_file()
    (tmp_path / "data" / "DEMO_A.csv").rename(tmp_path / "data" / "DEMO_A.old")
    code, out = cli(tmp_path, "convert-data", "--format-from", "json", "--format-to", "csv", "--pairs", "DEMO_A", "--json")
    after = pd.read_csv(tmp_path / "data" / "DEMO_A.csv", parse_dates=["date"], index_col="date")
    pd.testing.assert_frame_equal(before[after.columns], after, check_freq=False)
    code, out = cli(tmp_path, "convert-data", "--format-from", "json", "--format-to", "csv", "--pairs", "DEMO_A", "--json")
    assert __import__("json").loads(out)["skipped"] == ["DEMO_A"]  # not replaced without --overwrite
    pytest = __import__("pytest")
    arrow = pytest.importorskip("pyarrow")
    code, out = cli(tmp_path, "convert-data", "--format-to", "parquet", "--pairs", "DEMO_A", "--json")
    assert code == 0 and (tmp_path / "data" / "DEMO_A.parquet").is_file()


def test_convert_data_leaves_the_options_file_alone(tmp_path):
    from test_cli import run as cli
    from backproof.workspace import create
    create(tmp_path)
    code, out = cli(tmp_path, "convert-data", "--format-to", "json", "--json")  # no --pairs: every price file, but not demo_options.csv
    assert code == 0 and "demo_options" not in __import__("json").loads(out)["converted"]


def test_paper_runs_with_other_options_keep_their_own_story(paper_home):
    one = json.loads(run(paper_home, "paper", "-s", "SmaCross", "--pairs", "BTC/USDT", "--stake-amount", "100", "--since", "20250101", "--no-download", "--once", "--json")[1])
    two = json.loads(run(paper_home, "paper", "-s", "SmaCross", "--pairs", "BTC/USDT", "--stake-amount", "200", "--since", "20250101", "--no-download", "--once", "--json")[1])
    assert one["report"] != two["report"]
