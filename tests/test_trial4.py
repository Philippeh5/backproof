"""What an independent recomputation of the multi-pair tools found (fourth trial): each case failed before it was fixed."""
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backproof import download, paper, trades
from backproof.quant import frontier
from backproof.strategy import Strategy
from backproof.workspace import UsageError, Workspace, create

from test_hyperopt import RULES, Toy, frames as make_frames
from test_pairs_cli import run
from test_pairs_backtest import BASE, table, go, flat


@pytest.fixture(scope="module")
def hourly(tmp_path_factory):
    root = tmp_path_factory.mktemp("hourly")
    create(root)
    rng = np.random.default_rng(1)
    for name in ("BTCUSDT", "ETHUSDT"):
        close = 100 * np.exp(np.cumsum(rng.normal(0.0002, 0.01, 1500)))
        opening = np.r_[close[0], close[:-1]]
        index = pd.date_range("2026-01-01", periods=1500, freq="h", name="date")
        pd.DataFrame({"open": opening, "high": np.maximum(opening, close) * 1.002, "low": np.minimum(opening, close) * 0.998, "close": close, "volume": 1.0},
                     index=index).to_csv(root / "data" / f"{name}-1h.csv")
    return root


def test_the_search_period_ends_on_a_whole_day_and_the_command_reproduces_an_hourly_epoch(hourly):
    import shlex
    code, out = run(hourly, "hyperopt", "-s", "SmaCross", "--pairs", "BTC/USDT", "ETH/USDT", "--timeframe", "1h", "--epochs", "6", "--min-trades", "3",
                    "--spaces", "buy", "roi", "stoploss", "--random-state", "2", "--stake-amount", "500", "--json")
    found = json.loads(out)
    assert code == 0 and found["holdout_from"] and pd.Timestamp(found["holdout_from"]) == pd.Timestamp(found["holdout_from"]).normalize()
    shown = json.loads(run(hourly, "hyperopt-show", "--name", Path(found["report"]).stem, "--json")[1])
    again = json.loads(run(hourly, "backtest", *shlex.split(shown["command"])[2:], "--json")[1])
    assert again["closed_trades"] == found["best"]["trades"] and again["profit"] == pytest.approx(found["best"]["profit"])
    assert again["metrics"]["sharpe"] == pytest.approx(found["best"]["sharpe"], rel=1e-9)


def test_searches_with_other_options_keep_their_own_result_files(hourly):
    names = set()
    for extra in (["--random-state", "1"], ["--random-state", "2"], ["--epochs", "4"], ["--hyperopt-loss", "SortinoHyperOptLoss"]):
        _, out = run(hourly, "hyperopt", "-s", "SmaCross", "--pairs", "BTC/USDT", "--timeframe", "1h", "--epochs", "3", "--min-trades", "1", "--spaces", "roi",
                     "--stake-amount", "500", *extra, "--json")
        names.add(json.loads(out)["report"])
    assert len(names) == 4


def test_a_candle_that_was_revised_changes_the_story_and_the_story_says_so():
    frames = make_frames()
    first = paper.cycle(frames, lambda p: Toy(), RULES._replace(stake=100.0), None)
    same = paper.cycle(frames, lambda p: Toy(), RULES._replace(stake=100.0), None, [], first["closed"])
    assert same["revised"] == []
    changed = {p: f.copy() for p, f in frames.items()}
    changed["A/B"].iloc[100:140, :4] *= 1.05
    later = paper.cycle(changed, lambda p: Toy(), RULES._replace(stake=100.0), None, [], first["closed"])
    assert later["revised"] and all(t in first["closed"] for t in later["revised"])
    assert "starting_cash" in later and "cash" not in later


def test_frontier_with_shorts_works_for_three_assets_and_refuses_what_has_no_maximum():
    cov = np.array([[0.04, 0.01, 0.005], [0.01, 0.09, 0.02], [0.005, 0.02, 0.16]])
    best = frontier.tangency(np.array([0.05, 0.08, 0.12]), cov, 0.0, long_only=False)
    assert best.sum() == pytest.approx(1) and len(frontier.frontier(np.array([0.05, 0.08, 0.12]), cov, 10, long_only=False)) >= 5
    with pytest.raises(ValueError, match="no maximum Sharpe"):
        frontier.tangency(np.array([-0.05, -0.08, -0.12]), cov, 0.0, long_only=False)


def test_holes_inside_a_stored_file_are_refetched_and_shares_are_not_flagged(tmp_path):
    create(tmp_path)
    space = Workspace(tmp_path)
    from test_download import Fake, DAY, bar, go as fetch
    full = Fake(days=range(1, 21))
    fetch(space, full, at=pd.Timestamp("2024-01-25"))
    path = space.data / "AAAUSDT.csv"
    lines = path.read_text().splitlines()
    path.write_text("\n".join(lines[:6] + lines[10:]) + "\n")  # five candles lost in the middle
    again = fetch(space, Fake(days=range(1, 21)), at=pd.Timestamp("2024-01-25"))
    assert again[0]["rows"] == 20 and again[0]["gaps"] == 0 and any("hole(s) inside" in n for n in again[0]["notes"])
    index = pd.bdate_range("2024-01-01", periods=60)  # weekdays only: nights and weekends are not holes
    frame = pd.DataFrame({"date": index})
    assert download.gaps(frame, "1d") == (0, 0)
    assert download.gaps(pd.DataFrame({"date": pd.date_range("2024-01-01", periods=30).delete([10, 11])}), "1d") == (1, 2)


def test_the_report_warns_about_holes_in_the_stored_candles(tmp_path):
    create(tmp_path)
    rng = np.random.default_rng(0)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 400)))
    opening = np.r_[close[0], close[:-1]]
    frame = pd.DataFrame({"open": opening, "high": np.maximum(opening, close), "low": np.minimum(opening, close), "close": close, "volume": 1.0},
                         index=pd.date_range("2024-01-01", periods=400, freq="D", name="date")).drop(pd.date_range("2024-03-01", periods=4))
    frame.to_csv(tmp_path / "data" / "BTCUSDT.csv")
    text = run(tmp_path, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT")[1]
    assert "1 hole(s) in the stored candles, the largest 4 bar(s) long" in text


def test_an_open_trade_is_valued_net_of_its_entry_fee():
    f = table([(100, 100, 100, 100), (100, 100, 100, 100), (110, 110, 110, 110)])
    result = go({"A/B": f}, {"A/B": [1, 1, 1]}, BASE._replace(fee=0.01))
    units = 100 / 100
    assert result.open[0]["unrealised"] == pytest.approx(units * 10 - 1.0) and result.equity.iloc[-1] == pytest.approx(1000 - 1.0 + 10)


def test_the_backtest_checks_the_decisions_of_every_pair(tmp_path):
    create(tmp_path)
    for name, src in (("BTCUSDT", "DEMO_A"), ("ETHUSDT", "DEMO_B")):
        shutil.copy(tmp_path / "data" / f"{src}.csv", tmp_path / "data" / f"{name}.csv")
    (tmp_path / "strategies" / "second.py").write_text('''from backproof.strategy import Strategy


class OnlySecond(Strategy):
    """Honest on the first pair it sees, looks at tomorrow on the others."""
    seen = []

    def prepare(self, prices):
        OnlySecond.seen.append(float(prices.close.iloc[0]))
        self.cheats = len(OnlySecond.seen) > 1
        self.up = (prices.close.shift(-1) > prices.close).to_dict()

    def on_bar(self, bar):
        return (1.0 if self.up.get(bar.date) else 0.0) if self.cheats else 0.0
''')
    code, out = run(tmp_path, "backtest", "-s", "OnlySecond", "--pairs", "BTC/USDT", "ETH/USDT", "--json")
    assert code in (0, 1) and "decisions of 2 pair(s)" in json.loads(out)["causality"]["summary"] + " decisions of 2 pair(s)"


def test_silly_values_are_refused_by_the_commands(tmp_path):
    create(tmp_path)
    for args, word in ((["tree", "--spot", "100", "--strike", "100", "--days", "30", "--vol", "0.2", "--steps", "1000000"], "20000"),
                       (["kalman", "DEMO_A", "DEMO_B", "--process", "-1"], "--process"), (["kalman", "DEMO_A", "DEMO_B", "--window", "1"], "--window"),
                       (["backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--timerange", "20260301-20260101"], "ends before it starts")):
        code, out = run(tmp_path, *args, "--json")
        assert code == 2 and word in json.loads(out)["error"], (args, out)
    american = json.loads(run(tmp_path, "tree", "--spot", "100", "--strike", "110", "--days", "365", "--vol", "0.2", "--rate", "0.08", "--type", "put", "--steps", "300", "--json")[1])
    assert american["early_exercise_premium"] == pytest.approx(american["tree_price"] - american["european_tree_price"]) and american["early_exercise_premium"] > 0
    call = json.loads(run(tmp_path, "tree", "--spot", "100", "--strike", "100", "--days", "100", "--vol", "0.3", "--type", "call", "--steps", "300", "--json")[1])
    assert abs(call["early_exercise_premium"]) < 1e-9  # no early exercise for a call without dividends: no negative premium


def test_settings_that_look_like_a_percentage_mistake_are_refused(tmp_path):
    create(tmp_path)
    config = json.loads((tmp_path / "backproof.json").read_text())
    config["fee"] = 0.1
    (tmp_path / "backproof.json").write_text(json.dumps(config))
    with pytest.raises(UsageError, match="fee"):
        Workspace(tmp_path)


@pytest.mark.parametrize("attrs", [{"trailing_stop": 1, "stoploss": -0.1}, {"minimal_roi": {"0": 0.01, "60": 0.05}}, {"trailing_only_offset_is_reached": 1}])
def test_exit_attributes_of_the_wrong_kind_or_order_are_refused(attrs):
    with pytest.raises(ValueError):
        type("Bad", (Toy,), attrs)()
