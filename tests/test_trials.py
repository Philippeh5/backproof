import json

import numpy as np
import pytest

from backproof import cli, data, strategy, trials, validate
from backproof.workspace import Workspace, create


@pytest.fixture()
def home(tmp_path):
    create(tmp_path)
    return tmp_path


def test_a_combination_counts_once_however_often_it_is_tried(home):
    ws = Workspace(home)
    trials.record(ws, "S", {trials.key_of({"a": 1}): 0.5, trials.key_of({"a": 2}): None}, "optimize")
    trials.record(ws, "S", {trials.key_of({"a": 1}): 0.5, trials.key_of({"a": 3}): 1.0}, "optimize")
    found = trials.recorded(ws, "S")
    assert found["count"] == 3 and sorted(found["sharpes"]) == [0.5, 1.0] and found["sources"] == {"optimize": 2}
    assert trials.recorded(ws, "Other") is None
    assert trials.key_of({"a": 1}, {"stoploss": -0.1}) != trials.key_of({"a": 1})
    assert trials.key_of({"a": 1}, where="BTC") != trials.key_of({"a": 1}, where="ETH") and trials.key_of({"a": 1}, where="BTC") == trials.key_of({"a": 1}, where="BTC")


def test_a_broken_file_is_reported_not_overwritten(home):
    ws = Workspace(home)
    ws.results.mkdir(exist_ok=True)
    (ws.results / trials.FILE).write_text("not json")
    with pytest.raises(Exception, match="not valid"):
        trials.recorded(ws, "S")


def test_optimize_writes_the_count_and_validate_reads_it(home, capsys):
    assert cli.main(["--dir", str(home), "optimize", "-s", "SmaCross", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "tried" not in out
    found = trials.recorded(Workspace(home), "SmaCross")
    assert found["count"] == out["combinations"] and found["sources"] == {"optimize": 1}
    assert cli.main(["--dir", str(home), "optimize", "-s", "SmaCross", "--json"]) == 0  # the same grid again: not new trials
    capsys.readouterr()
    assert trials.recorded(Workspace(home), "SmaCross")["count"] == out["combinations"]
    assert cli.main(["--dir", str(home), "optimize", "-s", "SmaCross", "--symbol", "DEMO_B", "--json"]) == 0  # another market: new trials
    capsys.readouterr()
    assert trials.recorded(Workspace(home), "SmaCross")["count"] == 2 * out["combinations"]
    assert cli.main(["--dir", str(home), "validate", "-s", "SmaCross", "--json"]) in (0, 1)
    checks = {c["check"]: c for c in json.loads(capsys.readouterr().out)["checks"]}
    assert checks["deflated_sharpe"]["recorded_trials"] == 2 * out["combinations"] and checks["deflated_sharpe"]["trials"] == 2 * out["combinations"]


def test_more_recorded_trials_than_the_grid_raise_the_hurdle(home):
    ws = Workspace(home)
    cls = strategy.get(ws, "SmaCross")
    prices = data.load(ws, "DEMO_A")
    config = {**ws.config, "validate": {**ws.config["validate"], "random_runs": 20, "perturbations": 10}}
    alone = validate.deflated(cls, cls.params, prices, config)
    many = {"count": 5000, "sharpes": list(np.random.default_rng(0).normal(0.3, 0.6, 400)), "sources": {"hyperopt": 1}}
    more = validate.deflated(cls, cls.params, prices, config, many)
    assert more["trials"] == 5000 and more["recorded_trials"] == 5000 and alone["trials"] == more["grid_trials"]
    assert more["luck_sharpe"] > alone["luck_sharpe"] and more["probability"] <= alone["probability"]
    assert "5000 recorded by 1 run of hyperopt" in more["summary"]


def test_without_a_grid_the_recorded_sharpes_give_the_spread(home):
    returns = np.random.default_rng(1).normal(0.001, 0.01, 800)
    recorded = {"count": 300, "sharpes": list(np.random.default_rng(2).normal(0.2, 0.5, 300)), "sources": {"hyperopt": 1}}
    from datetime import datetime
    import pandas as pd
    cut = pd.Timestamp(datetime(2020, 1, 1))
    config = Workspace(home).config
    plain = validate.judge_deflated(returns, [0.0], config, 365, 1, cut, False)
    searched = validate.judge_deflated(returns, [0.0], config, 365, 1, cut, False, recorded)
    assert searched["luck_sharpe"] > plain["luck_sharpe"] and "approximate" in searched["summary"]
    unmeasured = validate.judge_deflated(returns, [0.0], config, 365, 1, cut, False, {"count": 300, "sharpes": [], "sources": {"hyperopt": 1}})
    assert "could not be deflated" in unmeasured["summary"]
