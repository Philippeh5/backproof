"""The path of the README and docs/getting-started.md, replayed offline from an empty home directory."""
import json
import os
import subprocess
import sys

import pytest

from backproof import engine
from backproof.strategy import Strategy

from conftest import make_prices


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    return tmp_path_factory.mktemp("empty_home")


def bp(home, *args, cwd=None):
    env = {k: v for k, v in os.environ.items() if k not in ("BACKPROOF_DIR", "BACKPROOF_DEBUG")}
    env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"), PYTHONPATH=os.pathsep.join(sys.path))
    done = subprocess.run([sys.executable, "-m", "backproof", *args], capture_output=True, text=True, cwd=cwd or home, env=env, timeout=900)
    assert "Traceback" not in done.stderr, done.stderr
    return done


def test_the_readme_path_works_offline(home):
    work = home / "my_research"
    assert bp(home, "init", "my_research").returncode == 0
    quick = json.loads((work / "backproof.json").read_text())
    quick["validate"].update(random_runs=30, perturbations=15)  # the same checks, fewer draws: the path, not the statistics
    (work / "backproof.json").write_text(json.dumps(quick))
    assert bp(home, "doctor", cwd=work).returncode == 0
    built = bp(home, "build-strategy", "MyDip", "--preset", "rsi_dip", cwd=work)
    assert built.returncode == 0 and "works offline" in built.stdout
    for args in (["backtest", "-s", "MyDip"], ["form", "backtest", "-s", "MyDip", "--no-ask"], ["backtest", "-s", "SmaCross"]):
        done = bp(home, *args, cwd=work)
        assert done.returncode == 0 and "Sharpe" in done.stdout, (args, done.stdout, done.stderr)
    for name in ("MyDip", "SmaCross"):
        done = bp(home, "validate", "-s", name, cwd=work)
        assert done.returncode in (0, 1) and "Verdict" in done.stdout, (name, done.stdout, done.stderr)
        assert "stoploss, which only the multi-pair" not in done.stderr


def test_a_price_file_given_as_a_pair_says_what_to_do(home):
    work = home / "my_research"
    if not work.exists():
        assert bp(home, "init", "my_research").returncode == 0
    done = bp(home, "backtest", "-s", "SmaCross", "--pairs", "DEMO_A", cwd=work)
    assert done.returncode == 2 and "price file, not a pair" in done.stderr and "--symbol DEMO_A" in done.stderr


class Buy(Strategy):
    def on_bar(self, bar):
        return 1.0


def test_the_plain_stoploss_of_a_rules_strategy_acts_like_stop_loss():
    closes = [100, 100, 100, 90, 90, 90, 95, 100]
    prices = make_prices(closes, opens=[100, 100, 100, 100, 90, 90, 90, 95])
    plain, rules_style = type("A", (Buy,), {"stop_loss": 0.05}), type("B", (Buy,), {"stoploss": -0.05})
    one, two = engine.run(prices, plain()), engine.run(prices, rules_style())
    assert one.stops == two.stops >= 1 and one.equity.equals(two.equity)
    assert rules_style().stop_level() == 0.05 and Buy().stop_level() is None


def test_trailing_and_roi_are_still_refused_on_one_market():
    from backproof.workspace import UsageError
    prices = make_prices([100] * 30)
    for attributes in ({"minimal_roi": {"0": 0.1}}, {"stoploss": -0.1, "trailing_stop": True}, {"use_custom_stoploss": True}):  # a custom stoploss is not ignored in silence
        with pytest.raises(UsageError, match="multi-pair"):
            engine.run(prices, type("C", (Buy,), attributes)())


def test_validate_tells_what_it_is_doing_on_stderr(home):
    work = home / "my_research"
    if not work.exists():
        assert bp(home, "init", "my_research").returncode == 0
    quick = json.loads((work / "backproof.json").read_text())
    quick["validate"].update(random_runs=30, perturbations=15)
    (work / "backproof.json").write_text(json.dumps(quick))
    done = bp(home, "validate", "-s", "SmaCross", "--json", cwd=work)
    lines = [line for line in done.stderr.splitlines() if line.startswith("[")]
    assert [line.split("]")[0] for line in lines] == [f"[{i}/8" for i in range(1, 9)], done.stderr
    assert "random_timing" in done.stderr and json.loads(done.stdout)["checks"]  # stdout stays machine-readable


def test_demo_data_is_announced_and_real_data_is_not(home):
    from backproof import report
    assert report.demo_names("DEMO_A") == ["DEMO_A"] and report.demo_names(["BTCUSDT", "demo_b"]) == ["demo_b"] and report.demo_names("BTCUSDT") == []
    assert report.demo_banner("BTCUSDT") == "" and "invented" in report.demo_banner("DEMO_A") and "DEMO_A, DEMO_B are invented" in report.demo_banner(["DEMO_A", "DEMO_B"])
    work = home / "my_research"
    if not work.exists():
        assert bp(home, "init", "my_research").returncode == 0
    shutil_copy = __import__("shutil").copy
    shutil_copy(work / "data" / "DEMO_A.csv", work / "data" / "BTCUSDT.csv")
    for command in (["backtest"], ["stress"], ["compare", "-s", "SmaCross"], ["optimize"], ["walk-forward"], ["overfit"]):
        args = [*command, "-s", "SmaCross"] if command[0] != "compare" else command
        shown = bp(home, *args, cwd=work)
        assert shown.returncode == 0 and shown.stdout.startswith("> **DEMONSTRATION DATA: DEMO_A is invented"), (command, shown.stdout[:200])
        assert json.loads(bp(home, *args, "--json", cwd=work).stdout)["demo_data"] is True
        real = bp(home, *args, "--symbol", "BTCUSDT", "--json", cwd=work)  # a file that is not a DEMO_ one
        assert json.loads(real.stdout)["demo_data"] is False
    assert "DEMONSTRATION" not in bp(home, "backtest", "-s", "SmaCross", "--symbol", "BTCUSDT", cwd=work).stdout
    report_file = (work / "results" / "backtest_SmaCross_DEMO_A.md").read_text()
    assert "DEMONSTRATION DATA" in report_file  # the saved report carries it too


def test_the_verdict_is_said_in_a_sentence_with_the_report_and_a_note_on_stderr(home):
    from backproof import validate
    rejected = {"failed": ["random_timing", "costs"]}
    sentence = validate.plain_verdict(rejected, "S")
    assert sentence.startswith("Rejected:") and "(random_timing)" in sentence and "(costs)" in sentence and "`backproof stress -s S`" in sentence
    assert validate.plain_verdict({"failed": []}, "S").startswith("Not rejected:") and "does not show that it will make money" in validate.plain_verdict({"failed": []}, "S")
    assert set(validate.MEANING) == set(validate.STEPS)  # a phrase for every check
    work = home / "my_research"
    if not work.exists():
        assert bp(home, "init", "my_research").returncode == 0
    quick = json.loads((work / "backproof.json").read_text())
    quick["validate"].update(random_runs=30, perturbations=15)
    (work / "backproof.json").write_text(json.dumps(quick))
    done = bp(home, "validate", "-s", "Cheater", cwd=work)  # always rejected: look-ahead
    assert done.returncode == 1 and "exit code 1 means the verdict is REJECTED" in done.stderr
    assert "Rejected: do not rely on this backtest" in done.stdout and "Report written to results" in done.stdout
    data = json.loads(bp(home, "validate", "-s", "Cheater", "--json", cwd=work).stdout)
    assert data["summary"].startswith("Rejected:") and "positive_after_split" in [g["gate"] for g in data["gates"]]
    names = [line.split("|")[1].strip() for line in done.stdout.splitlines() if line.startswith("| ")]
    assert names.count("out_of_sample") + names.count("positive_after_split") == 2 and names.count("out_of_sample") == 1  # two different names


def test_signal_test_works_on_the_default_market_like_the_other_commands(home):
    work = home / "my_research"
    if not work.exists():
        assert bp(home, "init", "my_research").returncode == 0
    done = bp(home, "signal-test", "-s", "SmaCross", "--runs", "200", cwd=work)
    assert done.returncode == 0 and "Signal test of SmaCross" in done.stdout and "DEMONSTRATION DATA" in done.stdout, (done.stdout, done.stderr)
    data = json.loads(bp(home, "signal-test", "-s", "SmaCross", "--runs", "200", "--json", cwd=work).stdout)
    assert data["signals"] >= 5 and data["demo_data"] is True
    other = bp(home, "signal-test", "-s", "SmaCross", "--symbol", "DEMO_B", "--runs", "200", cwd=work)
    assert other.returncode == 0 and "DEMO_B" in other.stdout


def test_a_forgotten_or_misspelled_strategy_gets_a_helpful_answer(home):
    work = home / "my_research"
    if not work.exists():
        assert bp(home, "init", "my_research").returncode == 0
    forgot = bp(home, "validate", cwd=work)
    assert forgot.returncode == 2 and "which strategy?" in forgot.stderr and "SmaCross" in forgot.stderr and "usage:" not in forgot.stderr
    typo = bp(home, "backtest", "-s", "SmaCros", cwd=work)
    assert typo.returncode == 2 and "Did you mean SmaCross?" in typo.stderr
    assert "Did you mean" not in bp(home, "backtest", "-s", "Zzzz", cwd=work).stderr
    short = bp(home, "list-strategies", cwd=work).stdout
    assert "| Parameters |" not in short and "deliberate cheat" in short and "Buys on the first bar" in short
    assert "| Parameters |" in bp(home, "list-strategies", "--long", cwd=work).stdout
    assert all(s["doc"] for s in json.loads(bp(home, "list-strategies", "--json", cwd=work).stdout)["strategies"] if s["name"] in ("Cheater", "BuyAndHold"))


def test_help_is_grouped_and_help_all_is_complete(home):
    short = bp(home, "--help").stdout
    assert short.index("Start here:") < short.index("Try an idea:") < short.index("Data:") < short.index("Quantitative tools and the rest:")
    assert "start " in short and "kelly" in short and "positional arguments" not in short
    full = bp(home, "--help-all").stdout
    assert "positional arguments" in full and "kelly" in full and "start" in full
    from backproof import cli
    listed = {c for _, names in cli.GROUPS for c in names}
    parser = cli.build_parser()
    commands = {c.dest for action in parser._subparsers._group_actions for c in action._choices_actions}
    assert all(name in short for name in commands), commands - set(short.split())  # nothing is lost by grouping
    assert listed <= commands, listed - commands  # no group names a command that does not exist
    assert "usage: backproof validate" in bp(home, "validate", "--help").stdout


def test_explain_and_glossary(home):
    from backproof import glossary, validate
    assert set(validate.STEPS) <= set(glossary.entries())
    assert "random timings" in bp(home, "explain", "random_timing").stdout or "random times" in bp(home, "explain", "random_timing").stdout
    assert "Sharpe ratio" in bp(home, "explain", "Sharpe").stdout and "Sharpe" in bp(home, "explain", "deflated", "sharpe").stdout
    assert "Deflated" in bp(home, "explain", "deflated-sharpe").stdout
    missing = bp(home, "explain", "zzzz")
    assert missing.returncode == 2 and "glossary" in missing.stderr
    table = bp(home, "glossary").stdout
    assert all(name in table for name in validate.STEPS) and "gates" in table and "drawdown" in table.lower()


def test_start_is_a_working_five_minute_tour(home):
    done = bp(home, "start", "tour")
    assert done.returncode == 0, done.stderr
    assert "1. A backtest" in done.stdout and "2. Trying to break it" in done.stdout and "QUICK RUN" in done.stdout and "DEMONSTRATION DATA" in done.stdout
    assert "What now" in done.stdout and "backproof explain" in done.stdout and "exit code 1" not in done.stderr
    assert (home / "tour" / "results" / "backtest_SmaCross_DEMO_A.md").is_file()
    again = bp(home, "start", "tour", "--json")
    assert again.returncode == 0 and json.loads(again.stdout)["validate"]["verdict"] in ("rejected", "not rejected")


def test_quick_and_explain_options_of_validate(home):
    work = home / "tour"
    quick = bp(home, "validate", "-s", "SmaCross", "--quick", "--explain", cwd=work)
    import re
    applied = re.search(r"\((\d+) random timings, (\d+) noisy histories\)", quick.stdout)  # the numbers really used, not fixed ones
    settings = json.loads((work / "backproof.json").read_text())["validate"]
    assert applied and (int(applied[1]), int(applied[2])) == (min(settings.get("random_runs", 300), 60), min(settings.get("perturbations", 200), 30))
    assert "QUICK RUN" in quick.stdout and "| What it asks |" in quick.stdout and "does it survive noise on the prices?" in quick.stdout
    assert "QUICK RUN" not in bp(home, "validate", "-s", "SmaCross", "--help", cwd=work).stdout


def test_validate_shows_the_history_figures_and_counts_looks(home):
    work = home / "looks"
    assert bp(home, "init", "looks").returncode == 0
    quick = json.loads((work / "backproof.json").read_text())
    quick["validate"].update(random_runs=30, perturbations=15)
    (work / "backproof.json").write_text(json.dumps(quick))
    first = bp(home, "validate", "-s", "SmaCross", cwd=work)
    assert "What the history allows" in first.stdout and "interval" in first.stdout and "beta" in first.stdout and "has been validated" not in first.stdout
    assert "return_vs_drawdown" in first.stdout and "track_record" in first.stdout
    again = bp(home, "validate", "-s", "SmaCross", cwd=work)  # the very same run: not a new look
    assert "has been validated" not in again.stdout
    changed = bp(home, "validate", "-s", "SmaCross", "--param", "fast=10", cwd=work)
    assert "has been validated 2 times" in changed.stdout and "backproof trials -s SmaCross" in changed.stdout
    journal = bp(home, "trials", "-s", "SmaCross", cwd=work)
    assert journal.returncode == 0 and "| 2 | 3 |" in journal.stdout, journal.stdout
    data = json.loads(bp(home, "validate", "-s", "SmaCross", "--json", cwd=work).stdout)
    assert data["figures"]["sharpe"]["years"] > 6 and data["looks"]["distinct"] == 2 and "alpha_beta" in data["figures"]
    assert "which strategy?" in bp(home, "trials", cwd=work).stderr
    unknown = bp(home, "trials", "-s", "Inconnue", cwd=work)
    assert unknown.returncode == 2 and "unknown strategy 'Inconnue'" in unknown.stderr and "SmaCross" in unknown.stderr
    no_quick_look = bp(home, "validate", "-s", "SmaCross", "--quick", cwd=work)  # only the draws differ from the earlier runs: not a new look
    assert "has been validated 3 times" not in no_quick_look.stdout
