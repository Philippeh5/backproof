import json
import shutil
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from backproof import data, multi, strategy, validate
from backproof.workspace import Workspace, create

NAMES = ["min_trades", "beats_buy_and_hold", "positive_after_split", "return_vs_drawdown", "track_record"]


def passing(sharpe=0.5):
    return {"status": "pass", "sharpe": sharpe, "summary": "from 2020-01-01: ok"}


def steady(days=1500, daily=0.001, noise=0.004):
    """An account that grows with a little noise: long and clean enough to pass the two gates about its shape and its length."""
    returns = np.random.default_rng(3).normal(daily, noise, days)
    return pd.Series(10_000 * np.cumprod(1 + returns), index=pd.date_range("2019-01-01", periods=days))


def verdicts(gates):
    return {g["gate"]: g["status"] for g in gates}


def test_each_gate_has_its_own_verdict(ws):
    config = ws.config
    account = steady()
    assert verdicts(validate.judge_gates(config, 50, 0.2, 0.1, passing(), equity=account, periods=365)) == dict.fromkeys(NAMES, "pass")
    assert verdicts(validate.judge_gates(config, 49, 0.2, 0.1, passing(), equity=account, periods=365))["min_trades"] == "fail"
    assert verdicts(validate.judge_gates(config, 50, 0.2, 0.1, passing()))["return_vs_drawdown"] == "skipped"  # no account curve given
    assert verdicts(validate.judge_gates(config, 80, 0.1, 0.1, passing()))["beats_buy_and_hold"] == "fail"  # a tie is not ahead
    assert verdicts(validate.judge_gates(config, 80, 0.2, 0.1, passing(-0.1)))["positive_after_split"] == "fail"
    assert verdicts(validate.judge_gates(config, 80, 0.2, 0.1, {"status": "skipped", "summary": "x"}))["positive_after_split"] == "skipped"
    assert set(verdicts(validate.judge_gates(config, 0, 0, 0, passing(), skipped="why")).values()) == {"skipped"}


def test_the_minimum_of_trades_is_a_setting(ws):
    config = {**ws.config, "validate": {**ws.config["validate"], "min_trades": 5}}
    assert verdicts(validate.judge_gates(config, 5, 0.2, 0.1, passing()))["min_trades"] == "pass"


def test_validate_reports_gates_without_changing_the_verdict(ws, quick):
    report = validate.validate(strategy.get(ws, "SmaCross"), data.load(ws, "DEMO_A"), quick)
    assert [g["gate"] for g in report["gates"]] == NAMES
    assert verdicts(report["gates"])["min_trades"] == "fail"  # SmaCross trades rarely on daily bars
    assert report["verdict"] == ("rejected" if report["failed"] else "not rejected") and "min_trades" not in report["failed"]
    cheat = validate.validate(strategy.get(ws, "Cheater"), data.load(ws, "DEMO_A"), quick)
    assert set(verdicts(cheat["gates"]).values()) == {"skipped"}


def test_gates_on_several_markets(ws, quick):
    cls = strategy.get(ws, "CrossMomentum")
    frames = multi.align({s: data.load(ws, s) for s in ("DEMO_A", "DEMO_B")})
    report = multi.validate(cls, frames, quick, None)
    assert [g["gate"] for g in report["gates"]] == NAMES and "orders" in report["gates"][0]["rule"]


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    root = tmp_path_factory.mktemp("gates")
    create(root)
    shutil.copy(root / "data" / "DEMO_A.csv", root / "data" / "BTCUSDT.csv")
    return root


def test_gates_with_several_pairs_and_in_the_text(home):
    def run(*args):
        return subprocess.run([sys.executable, "-m", "backproof", "--dir", str(home), *args], capture_output=True, text=True, timeout=600)
    done = run("validate", "-s", "SmaCross", "--pairs", "BTC/USDT", "--json")
    assert [g["gate"] for g in json.loads(done.stdout)["gates"]] == NAMES, done.stderr
    text = run("validate", "-s", "SmaCross").stdout
    assert "**Gates**" in text and "min_trades" in text and "do not change the verdict" in text
