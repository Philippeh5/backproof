import json
import subprocess
import sys

import pytest

from backproof.workspace import create


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    root = tmp_path_factory.mktemp("cli")
    create(root)
    config = json.loads((root / "backproof.json").read_text())
    config["validate"].update(random_runs=30, perturbations=15)
    (root / "backproof.json").write_text(json.dumps(config))
    return root


def run(home, *args):
    p = subprocess.run([sys.executable, "-m", "backproof", "--dir", str(home), *args], capture_output=True, text=True, timeout=600)
    assert "Traceback" not in p.stderr, p.stderr
    return p.returncode, p.stdout


OFFLINE = [["show-config"], ["list-strategies"], ["list-data"], ["backtest", "-s", "SmaCross"], ["compare", "-s", "SmaCross", "Momentum"],
           ["optimize", "-s", "Momentum"], ["walk-forward", "-s", "Momentum"], ["price", "--spot", "100", "--strike", "100", "--days", "365", "--vol", "0.2"],
           ["iv", "--premium", "8", "--spot", "100", "--strike", "100", "--days", "365"], ["surface"], ["pairs", "DEMO_B", "DEMO_A"], ["var"],
           ["regimes"], ["skill"], ["overfit", "-s", "Momentum", "--blocks", "8"], ["ml-cv", "--models", "ridge"],
           ["cointegration", "DEMO_A", "DEMO_B"], ["portfolio", "DEMO_A", "DEMO_B", "DEMO_C"],
           ["garch"], ["hedge", "--scenarios", "500"], ["stress", "-s", "SmaCross"], ["backtest", "-s", "CrossMomentum", "--symbols", "DEMO_A", "DEMO_B"],
           ["optimize", "-s", "CrossMomentum", "--symbols", "DEMO_A", "DEMO_B"], ["walk-forward", "-s", "CrossMomentum", "--symbols", "DEMO_A", "DEMO_B"],
           ["overfit", "-s", "CrossMomentum", "--symbols", "DEMO_A", "DEMO_B", "--blocks", "8"]]


@pytest.mark.parametrize("args", OFFLINE, ids=lambda a: a[0])
def test_command_prints_json_and_text(home, args):
    code, out = run(home, *args, "--json")
    assert code == 0, out
    json.loads(out)
    code, out = run(home, *args)
    assert code == 0 and out.strip()


def test_validate_several_markets_from_the_command_line(home):
    code, out = run(home, "validate", "-s", "CrossMomentum", "--symbols", "DEMO_A", "DEMO_B", "DEMO_C", "--json")
    assert code in (0, 1) and len(json.loads(out)["checks"]) == 8, out


def test_validate_exit_code_follows_the_verdict(home):
    code, out = run(home, "validate", "-s", "Cheater", "--json")
    assert code == 1 and json.loads(out)["failed"] == ["causality"]
    assert (home / "results" / "validate_Cheater_DEMO_A.md").is_file()


@pytest.mark.parametrize("args", [
    ["backtest", "-s", "Nope"], ["backtest", "-s", "SmaCross", "--symbol", "NOPE"], ["backtest", "-s", "SmaCross", "--param", "fast=abc"],
    ["backtest", "-s", "SmaCross", "--param", "speed=1"], ["backtest", "-s", "SmaCross", "--param", "fast=300"],
    ["backtest", "-s", "SmaCross", "--start", "2040-01-01"], ["validate", "-s", "SmaCross", "--start", "2026-10-01"],
    ["price", "--spot", "0", "--strike", "1", "--days", "1", "--vol", "1"], ["surface", "--file", "../backproof.json"],
    ["pairs", "DEMO_B", "DEMO_A", "--entry", "0.1"], ["cointegration", "DEMO_A", "DEMO_A"], ["portfolio", "DEMO_A"],
    ["portfolio", "DEMO_A", "NOPE"], ["backtest", "-s", "CrossMomentum"], ["backtest", "-s", "SmaCross", "--symbols", "DEMO_A", "DEMO_B"],
    ["backtest", "-s", "CrossMomentum", "--symbols", "DEMO_A"], ["optimize", "-s", "CrossMomentum"],
    ["optimize", "-s", "SmaCross", "--symbols", "DEMO_A", "DEMO_B"], ["walk-forward", "-s", "CrossMomentum", "--symbols", "DEMO_A", "NOPE"], ["hedge", "--days", "0"],
    ["garch", "--start", "2025-06-01"],
    ["hedge", "--scenarios", "200000", "--steps", "5000"], ["hedge", "--moneyness", "0"], ["hedge", "--moneyness", "-1"], ["garch", "--horizon", "100000000"], ["overfit", "-s", "BuyAndHold"], ["ml-cv", "--groups", "2"], ["new-strategy", "bad name"], ["walk-forward", "-s", "BuyAndHold"],
], ids=lambda a: " ".join(a)[:50])
def test_user_mistakes_exit_2_with_a_message(home, args):
    code, out = run(home, *args, "--json")
    assert code == 2 and json.loads(out)["error"], (code, out)


def test_missing_workspace_and_bad_config(tmp_path):
    code, out = run(tmp_path, "list-data", "--json")
    assert code == 2 and "init" in json.loads(out)["error"]
    (tmp_path / "backproof.json").write_text('{"fees": 1}')
    assert "unknown settings" in run(tmp_path, "list-data", "--json")[1]


def test_init_never_overwrites(tmp_path):
    run(tmp_path, "init", str(tmp_path / "w"))
    mine = tmp_path / "w" / "strategies" / "examples.py"
    mine.write_text("# mine")
    code, out = run(tmp_path, "init", str(tmp_path / "w"), "--json")
    assert code == 0 and json.loads(out)["created"] == [] and mine.read_text() == "# mine"
