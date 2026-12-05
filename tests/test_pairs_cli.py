"""The multi-pair backtest from the command line, and the refusals that keep Freqtrade-named attributes from being ignored."""
import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from backproof import download, trades
from backproof.strategy import Strategy
from backproof.workspace import UsageError, Workspace, create

from test_cli import run

STRATEGY = '''from backproof.strategy import Strategy


class WithExits(Strategy):
    params = {"x": 1}
    grid = {"x": [1, 2]}
    stoploss = -0.10
    minimal_roi = {"0": 0.30, "1440": 0.10}
    trailing_stop = True

    def on_bar(self, bar):
        return 1.0


class Bad(Strategy):
    stoploss = 0.10

    def on_bar(self, bar):
        return 1.0


class Both(Strategy):
    stoploss = -0.1
    stop_loss = 0.1

    def on_bar(self, bar):
        return 1.0


class Peek(Strategy):
    """Looks at tomorrow: must be caught in this mode too."""

    def prepare(self, prices):
        self.up = (prices.close.shift(-1) > prices.close).to_dict()

    def on_bar(self, bar):
        return 1.0 if self.up.get(bar.date) else 0.0
'''


@pytest.fixture(scope="module")
def pairs(tmp_path_factory):
    root = tmp_path_factory.mktemp("pairs")
    create(root)
    for new, old in (("BTCUSDT", "DEMO_A"), ("ETHUSDT", "DEMO_B"), ("SOLUSDT", "DEMO_C")):
        shutil.copy(root / "data" / f"{old}.csv", root / "data" / f"{new}.csv")
    (root / "strategies" / "exits.py").write_text(STRATEGY)
    config = json.loads((root / "backproof.json").read_text())
    config["validate"].update(random_runs=30, perturbations=15)
    (root / "backproof.json").write_text(json.dumps(config))
    return root


def test_the_mode_runs_and_says_what_it_did(pairs):
    code, out = run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "ETH/USDT", "--max-open-trades", "1", "--stake-amount", "500",
                    "--timerange", "20220101-20240101", "--breakdown", "month", "--export", "trades", "--json")
    found = json.loads(out)
    assert code == 0 and found["settings"]["max_open_trades"] == 1 and found["settings"]["stake_amount"] == 500.0
    assert found["start"] >= "2022-01-01" and found["end"] < "2024-01-01" and found["valid"] and found["closed_trades"] > 3
    assert found["metrics"]["return"] != 0 and found["breakdown"]["month"] and found["skipped_entries"]["no_slot"] > 0
    assert found["trades_file"] and len(pd.read_csv(found["trades_file"])) == found["closed_trades"]
    assert all(t["stake"] == 500.0 for t in found["trades"]) and "causality" in found
    text = run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--timerange", "20220101-")[1]
    assert "checked by `backproof validate`" in text and "Look-ahead check: decisions of 1 pair(s)" in text


def test_the_timerange_ends_before_its_last_day_like_a_download(pairs):
    found = json.loads(run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--timerange", "20220101-20220301", "--json")[1])
    assert found["end"] == "2022-02-28" and found["start"] == "2022-01-01"
    assert download.window(timerange="20220101-20220301")[1] == pd.Timestamp("2022-03-01")


def test_strategy_exits_are_applied_here_and_refused_everywhere_else(pairs):
    code, out = run(pairs, "backtest", "-s", "WithExits", "--pairs", "BTC/USDT", "--json")
    found = json.loads(out)
    assert code == 0 and {r["reason"] for r in found["by_reason"]} & {"stop_loss", "roi", "trailing_stop_loss"}
    for command in (["backtest", "-s", "WithExits"], ["validate", "-s", "WithExits"], ["stress", "-s", "WithExits"], ["optimize", "-s", "WithExits"],
                    ["walk-forward", "-s", "WithExits"], ["compare", "-s", "WithExits", "SmaCross"]):
        code, out = run(pairs, *command, "--json")
        error = json.loads(out)["error"]
        assert code == 2 and "minimal_roi" in error and "--pairs" in error, (command, error)  # the plain stoploss is applied by the one-market engine; roi and trailing are not


@pytest.mark.parametrize("name,word", [("Bad", "stoploss"), ("Both", "not both")])
def test_nonsense_exit_attributes_are_refused(pairs, name, word):
    code, out = run(pairs, "backtest", "-s", name, "--pairs", "BTC/USDT", "--json")
    assert code == 2 and word in json.loads(out)["error"]


def test_a_strategy_that_looks_ahead_is_reported_invalid(pairs):
    code, out = run(pairs, "backtest", "-s", "Peek", "--pairs", "BTC/USDT", "--json")
    found = json.loads(out)
    assert code == 1 and found["valid"] is False and found["causality"]["status"] == "fail"
    assert "INVALID" in run(pairs, "backtest", "-s", "Peek", "--pairs", "BTC/USDT")[1]


@pytest.mark.parametrize("extra,word", [(["--symbol", "DEMO_A"], "--symbol"), (["--detail", "DEMO_B"], "--detail"), (["--start", "2022-01-01"], "--timerange"),
                                        (["--stake-amount", "-5"], "stake"), (["--stake-amount", "lots"], "stake"), (["--timeframe", "7h"], "bar length"),
                                        (["--pairs", ".*/USDT"], "name the pairs"), (["--pairs", "XRP/USDT"], "download-data")])
def test_what_does_not_fit_this_mode_is_refused_by_name(pairs, extra, word):
    base = ["backtest", "-s", "SmaCross", "--pairs", "BTC/USDT"]
    code, out = run(pairs, *base, *extra, "--json")
    assert code == 2 and word in json.loads(out)["error"]


def test_a_several_market_strategy_is_not_run_with_pairs(pairs):
    code, out = run(pairs, "backtest", "-s", "CrossMomentum", "--pairs", "BTC/USDT", "--json")
    assert code == 2 and "--symbols" in json.loads(out)["error"]


def test_reports_of_different_settings_do_not_overwrite_each_other(pairs):
    one = json.loads(run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--json")[1])["report"]
    two = json.loads(run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--max-open-trades", "2", "--json")[1])["report"]
    three = json.loads(run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "ETH/USDT", "--json")[1])["report"]
    assert len({one, two, three}) == 3


@pytest.mark.parametrize("setting,word", [({"stoploss": -0.1}, "strategy class"), ({"dry_run_wallet": 1000}, "cash"), ({"stake_currency": "USDT"}, "pairs"),
                                          ({"max_open_trades": 0}, "max_open_trades"), ({"stake_amount": -1}, "stake_amount"), ({"timeframe": "7h"}, "timeframe"),
                                          ({"dry_run": True}, "not supported yet")])
def test_freqtrade_settings_are_honoured_or_refused_by_name(tmp_path, setting, word):
    create(tmp_path)
    config = json.loads((tmp_path / "backproof.json").read_text())
    config.update(setting)
    (tmp_path / "backproof.json").write_text(json.dumps(config))
    with pytest.raises(UsageError, match=word):
        Workspace(tmp_path)


def test_the_settings_file_gives_slots_and_stake(pairs, tmp_path):
    config = json.loads((pairs / "backproof.json").read_text())
    config.update(max_open_trades=1, stake_amount=250)
    config["exchange"] = {"name": "binance", "pair_whitelist": ["BTC/USDT", "ETH/USDT"], "pair_blacklist": []}
    other = tmp_path / "ws"
    shutil.copytree(pairs, other)
    (other / "backproof.json").write_text(json.dumps(config))
    found = json.loads(run(other, "backtest", "-s", "SmaCross", "--timeframe", "1d", "--json")[1])
    assert found["pairs"] == ["BTC/USDT", "ETH/USDT"] and found["settings"]["max_open_trades"] == 1 and found["settings"]["stake_amount"] == 250


def test_strategy_attributes_are_checked_when_it_is_built():
    class Ok(Strategy):
        stoploss = -0.05
        minimal_roi = {"0": 0.1}
        trailing_stop = True
        trailing_stop_positive = 0.01

        def on_bar(self, bar):
            return 0

    Ok()
    for attrs in ({"stoploss": -1.5}, {"stoploss": 0.1}, {"minimal_roi": {"x": 1}}, {"minimal_roi": {"0": -1}}, {"trailing_stop": True, "stoploss": None},
                  {"trailing_stop_positive": 0.01, "trailing_stop": False}, {"timeframe": "7h"}, {"minimal_roi": {"0": 0.1}, "take_profit": 0.1}):
        with pytest.raises(ValueError):
            type("Bad", (Ok,), attrs)()
    assert trades.required_roi([(0, 0.1), (60, 0.05)], 59) == 0.1 and trades.required_roi([(30, 0.1)], 10) is None


@pytest.fixture(autouse=True)
def no_saved_parameters(pairs):
    """`hyperopt` saves the best epoch next to the strategy and later runs use it: each test starts without it."""
    (Path(pairs) / "strategies" / "SmaCross.json").unlink(missing_ok=True)
    yield
    (Path(pairs) / "strategies" / "SmaCross.json").unlink(missing_ok=True)


def hyperopt(pairs, *extra):
    code, out = run(pairs, "hyperopt", "-s", "SmaCross", "--pairs", "BTC/USDT", "ETH/USDT", "--epochs", "12", "--min-trades", "3", "--random-state", "4", "--disable-param-export", *extra, "--json")
    return code, json.loads(out)


def test_hyperopt_is_reproducible_and_the_best_command_gives_the_same_result(pairs):
    code, one = hyperopt(pairs, "--holdout", "0", "--spaces", "buy", "roi", "stoploss")
    _, two = hyperopt(pairs, "--holdout", "0", "--spaces", "buy", "roi", "stoploss")
    assert code == 0 and one["all"] == two["all"] and one["unseen"] and one["holdout_from"] is None
    best = one["best"]
    shown = json.loads(run(pairs, "hyperopt-show", "--name", Path(one["report"]).stem, "--json")[1])
    import shlex
    args = shlex.split(shown["command"])[2:]  # after `backproof backtest`
    code, out = run(pairs, "backtest", *args, "--json")
    assert code == 0, (shown["command"], out)
    again = json.loads(out)
    assert again["closed_trades"] == best["trades"] and again["profit"] == pytest.approx(best["profit"])  # the same run, found again


def test_hyperopt_keeps_data_out_of_the_search_and_says_so(pairs):
    code, found = hyperopt(pairs, "--spaces", "buy", "roi", "stoploss", "trailing")
    assert code == 0 and found["holdout_from"] and len(found["unseen"]) <= 5 and found["luck"] is None or 0 <= found["luck"]["probability"] <= 1
    text = run(pairs, "hyperopt", "-s", "SmaCross", "--pairs", "BTC/USDT", "--epochs", "8", "--min-trades", "3")[1]
    assert "did not choose them" in text and "deflated Sharpe" in text
    assert "no data was kept out" in run(pairs, "hyperopt", "-s", "SmaCross", "--pairs", "BTC/USDT", "--epochs", "8", "--min-trades", "3", "--holdout", "0")[1].lower()


def test_hyperopt_results_can_be_listed_and_shown(pairs):
    hyperopt(pairs)
    listed = json.loads(run(pairs, "hyperopt-list", "--json")[1])
    assert listed and listed[0]["strategy"] == "SmaCross"
    shown = json.loads(run(pairs, "hyperopt-show", "--json")[1])
    assert "--param" in shown["command"] and shown["epoch"]["params"]
    assert run(pairs, "hyperopt-show", "--name", "nope", "--json")[0] == 2
    assert "Sharpe" in run(pairs, "list-hyperoptloss")[1]


@pytest.mark.parametrize("extra,word", [(["--hyperopt-loss", "Fancy"], "unknown loss"), (["--spaces", "sellx"], "unknown space"),
                                        (["--holdout", "0.95"], "holdout"), (["--set", "stoploss=lots"], "JSON"), (["--set", "color=1"], "expected name=value"),
                                        (["--spaces", "trailing"], "needs a stoploss")])
def test_hyperopt_refuses_by_name(pairs, extra, word):
    code, out = run(pairs, "hyperopt", "-s", "SmaCross", "--pairs", "BTC/USDT", "--epochs", "3", *extra, "--json")
    assert code == 2 and word in json.loads(out)["error"]


def test_exit_settings_can_be_given_on_the_command_line_and_are_checked(pairs):
    found = json.loads(run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--set", "stoploss=-0.05", "--set", 'minimal_roi={"0": 0.2}', "--json")[1])
    assert found["settings"]["stoploss"] == -0.05 and found["settings"]["minimal_roi"] == {"0": 0.2} and {r["reason"] for r in found["by_reason"]} & {"stop_loss", "roi"}
    code, out = run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--set", "stoploss=0.05", "--json")
    assert code == 2 and "stoploss" in json.loads(out)["error"]


def test_the_printed_command_reproduces_an_epoch_even_when_data_was_kept_out(pairs):
    import shlex
    code, found = hyperopt(pairs, "--spaces", "buy", "roi", "stoploss")
    assert code == 0 and found["holdout_from"] and found["timerange_of_the_search"].endswith(found["holdout_from"].replace("-", ""))
    shown = json.loads(run(pairs, "hyperopt-show", "--name", Path(found["report"]).stem, "--json")[1])
    assert "--exchange binance" in shown["command"] and "--timerange" in shown["command"]
    again = json.loads(run(pairs, "backtest", *shlex.split(shown["command"])[2:], "--json")[1])
    assert again["closed_trades"] == found["best"]["trades"] and again["profit"] == pytest.approx(found["best"]["profit"])


def test_exit_settings_given_by_hand_are_used_in_every_epoch(pairs):
    code, found = hyperopt(pairs, "--spaces", "buy", "--set", "stoploss=-0.05", "--holdout", "0")
    assert code == 0 and found["set_by_hand"] == {"stoploss": -0.05}
    again = json.loads(run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "ETH/USDT", "--set", "stoploss=-0.05", "--max-open-trades", "3",
                           "--param", f"fast={found['best']['params']['fast']}", "--param", f"slow={found['best']['params']['slow']}", "--json")[1])
    assert again["closed_trades"] == found["best"]["trades"] and again["settings"]["stoploss"] == -0.05
    assert found["best"]["exits"] == {}  # nothing was searched besides the grid


@pytest.mark.parametrize("flag,space", [("stoploss=-0.1", "stoploss"), ('minimal_roi={"0": 0.1}', "roi"), ("trailing_stop=true", "trailing")])
def test_an_exit_cannot_be_both_fixed_and_searched(pairs, flag, space):
    code, out = run(pairs, "hyperopt", "-s", "SmaCross", "--pairs", "BTC/USDT", "--epochs", "3", "--set", flag, "--spaces", space, "stoploss", "--json")
    assert code == 2 and "fix it by hand or search it" in json.loads(out)["error"]


def test_hyperopt_will_not_search_a_strategy_that_looks_ahead(pairs):
    code, out = run(pairs, "hyperopt", "-s", "Peek", "--pairs", "BTC/USDT", "--epochs", "3", "--spaces", "stoploss", "--json")
    assert code == 2 and "look-ahead" in json.loads(out)["error"]


def test_the_adaptive_model_strategy_runs_on_pairs_and_in_hyperopt(pairs):
    code, out = run(pairs, "backtest", "-s", "AdaptiveModel", "--pairs", "BTC/USDT", "ETH/USDT", "--stake-amount", "500", "--json")
    found = json.loads(out)
    assert code == 0 and found["valid"] and found["closed_trades"] > 0
    code, out = run(pairs, "hyperopt", "-s", "AdaptiveModel", "--pairs", "BTC/USDT", "--epochs", "4", "--min-trades", "2", "--spaces", "buy", "--stake-amount", "500", "--json")
    assert code == 0 and len(json.loads(out)["all"]) == 4


def test_the_market_column_starts_when_trading_starts(pairs):
    import pandas as pd
    whole = json.loads(run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--json")[1])
    later = json.loads(run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--timerange", "20240101-", "--json")[1])
    frame = pd.read_csv(pairs / "data" / "BTCUSDT.csv", index_col="date", parse_dates=True)
    wanted = frame.close.iloc[-1] / frame.close[frame.index >= "2024-01-01"].iloc[0] - 1
    assert later["per_pair"][0]["market"] == pytest.approx(wanted) and whole["per_pair"][0]["market"] != later["per_pair"][0]["market"]


def test_the_best_epoch_is_saved_and_used_by_the_next_runs_until_the_file_is_deleted(pairs):
    folder = Path(pairs)
    saved = folder / "strategies" / "SmaCross.json"
    before = json.loads(run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--json")[1])
    code, out = run(pairs, "hyperopt", "-s", "SmaCross", "--pairs", "BTC/USDT", "ETH/USDT", "--epochs", "12", "--min-trades", "3", "--random-state", "4", "--holdout", "0", "--json")
    found = json.loads(out)
    try:
        assert code == 0 and saved.is_file() and found["exported_parameters"] == str(saved)
        stored = json.loads(saved.read_text())
        assert stored["params"] == found["best"]["params"] and stored["written_by"] == "backproof hyperopt"
        after = json.loads(run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--json")[1])
        assert after["settings"]["stoploss"] == stored["exits"].get("stoploss", before["settings"]["stoploss"])  # the exits of the best epoch apply here
        assert after["params"] == {**before["params"], **stored["params"]}
        typed = json.loads(run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--param", "fast=7", "--json")[1])
        assert typed["params"]["fast"] == 7  # what is typed still wins
        saved.write_text(json.dumps({"params": {"nope": 1}}))
        assert run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--json")[0] == 2  # a file that does not fit the strategy is refused by name
        saved.write_text(json.dumps({"params": {"fast": 3}}))  # not written by hyperopt: never overwritten
        again = json.loads(run(pairs, "hyperopt", "-s", "SmaCross", "--pairs", "BTC/USDT", "--epochs", "6", "--min-trades", "3", "--holdout", "0", "--json")[1])
        assert again["exported_parameters"] is None and json.loads(saved.read_text()) == {"params": {"fast": 3}}
    finally:
        saved.unlink(missing_ok=True)


def test_a_hyperopt_run_leaves_a_report_the_web_page_can_open_with_charts(pairs):
    code, found = hyperopt(pairs, "--holdout", "0", "--spaces", "buy", "roi", "stoploss")
    stem = Path(found["report"]).stem
    assert code == 0 and (Path(pairs) / "results" / f"{stem}.md").is_file() and found["charts"] and found["charts"][0]["type"] == "xy"
    from backproof import web
    from backproof.workspace import Workspace
    page = web.App(Workspace(pairs)).report(stem)
    assert page and "Hyperopt of SmaCross" in page["text"] and page["data"]["charts"]


def test_fee_changes_the_result_for_one_run_and_is_checked(pairs):
    cheap = json.loads(run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--fee", "0", "--json")[1])
    dear = json.loads(run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--fee", "0.01", "--json")[1])
    assert cheap["profit"] > dear["profit"] and cheap["settings"]["fee"] == 0 and dear["settings"]["fee"] == 0.01
    assert run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--fee", "0.5", "--json")[0] == 2
    assert json.loads((Path(pairs) / "backproof.json").read_text())["fee"] == 0.001  # the file is not changed


def test_reports_can_be_listed_and_shown_again(pairs):
    run(pairs, "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT")
    listed = json.loads(run(pairs, "list-reports", "--json")[1])
    assert any(r["name"].startswith("backtest_SmaCross") for r in listed)
    code, out = run(pairs, "show-report", listed[0]["name"], "--json")
    assert code == 0 and json.loads(out)["name"] == listed[0]["name"]
    name = next(r["name"] for r in listed if r["name"].startswith("backtest_SmaCross"))
    assert "SmaCross on 1 pairs" in run(pairs, "show-report", name)[1]
    assert run(pairs, "show-report", "nope", "--json")[0] == 2


def test_recursive_analysis_tells_a_strategy_that_depends_on_its_history_from_one_that_does_not(pairs):
    folder = Path(pairs)
    (folder / "strategies" / "RecursiveEma.rules.json").write_text(json.dumps({
        "name": "RecursiveEma", "indicators": [{"id": "e", "type": "ema", "period": 30}],
        "entry": {"match": "all", "conditions": [{"left": "close", "op": ">", "right": "e"}]}, "exit": {"match": "all", "conditions": [{"left": "close", "op": "<", "right": "e"}]}}))
    try:
        steady = json.loads(run(pairs, "recursive-analysis", "-s", "SmaCross", "--pairs", "BTC/USDT", "--json")[1])
        assert steady["stable"] and 50 <= steady["warm_up_bars"] <= 110 and steady["rows"]  # the 100-bar average forgets what came before it; only its own warm-up differs
        code, out = run(pairs, "recursive-analysis", "-s", "RecursiveEma", "--pairs", "BTC/USDT", "--json")
        found = json.loads(out)
        assert found["rows"] and all(r["bars_differing"] >= 0 for r in found["rows"]) and code in (0, 1)  # an EMA keeps a trace of its start: it may differ for some bars
        assert max(r["bars_until_same"] for r in found["rows"]) < 400  # and the trace fades
    finally:
        (folder / "strategies" / "RecursiveEma.rules.json").unlink(missing_ok=True)


def test_signal_test_separates_a_signal_with_information_from_a_random_one(pairs, tmp_path):
    import numpy as np
    import pandas as pd
    folder = Path(pairs)
    rng = np.random.default_rng(11)
    n = 1500
    shock = rng.normal(0, 0.01, n)
    close = 100 * np.exp(np.cumsum(shock))
    idx = pd.date_range("2020-01-01", periods=n, freq="D", name="date")
    opening = np.r_[close[0], close[:-1]]
    pd.DataFrame({"open": opening, "high": np.maximum(opening, close) * 1.001, "low": np.minimum(opening, close) * 0.999, "close": close, "volume": 1.0}, index=idx).to_csv(folder / "data" / "XYZUSDT.csv")
    # a signal built to be right: it is long when the NEXT days rise (it looks ahead on purpose, so the test must find "information")
    (folder / "strategies" / "Oracle.py").write_text("from backproof.strategy import Strategy\n\n\nclass Oracle(Strategy):\n    def prepare(self, prices):\n        c = prices['close'].to_numpy()\n"
                                                      "        self.up = {d: (c[min(i + 3, len(c) - 1)] > c[i]) for i, d in enumerate(prices.index)}\n\n    def on_bar(self, bar):\n        return 1.0 if self.up[bar.date] else 0.0\n")
    (folder / "strategies" / "Coin.py").write_text("from backproof.strategy import Strategy\n\n\nclass Coin(Strategy):\n    def setup(self):\n        import random\n        self.r = random.Random(5)\n\n    def on_bar(self, bar):\n        return 1.0 if self.r.random() < 0.5 else 0.0\n")
    try:
        good = json.loads(run(pairs, "signal-test", "-s", "Oracle", "--pairs", "XYZ/USDT", "--json")[1])
        bad = json.loads(run(pairs, "signal-test", "-s", "Coin", "--pairs", "XYZ/USDT", "--json")[1])
        assert good["p_value"] < 0.05 and good["excess_return"] > 0 and "some information" in good["verdict"]
        assert bad["p_value"] > 0.05 and "no information" in bad["verdict"]
        assert run(pairs, "signal-test", "-s", "SmaCross", "--pairs", "BTC/USDT", "--horizon", "5000", "--json")[0] in (2, 3)
    finally:
        for name in ("Oracle.py", "Coin.py"):
            (folder / "strategies" / name).unlink(missing_ok=True)
        (folder / "data" / "XYZUSDT.csv").unlink(missing_ok=True)
