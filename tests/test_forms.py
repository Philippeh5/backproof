"""One description of the settings serves the questions in the terminal and the web form: values follow the strategy and backproof.json unless set."""
import json

import pytest

from backproof import forms
from backproof.workspace import UsageError, Workspace, create

from test_cli import run


@pytest.fixture()
def ws(tmp_path):
    create(tmp_path)
    return Workspace(tmp_path)


def test_only_what_is_set_goes_into_the_command(ws):
    assert forms.command_text("backtest", {"strategy": "SmaCross"}) == "backproof backtest -s SmaCross"
    assert forms.command_text("hyperopt", {"strategy": "X", "epochs": 50, "pairs": ["BTC/USDT", "ETH/USDT"], "exit.stoploss": -0.1, "param.fast": 5}) == \
        "backproof hyperopt -s X --pairs BTC/USDT ETH/USDT --epochs 50 --set stoploss=-0.1 --param fast=5"
    assert forms.argv("ai", {})[:3] == ["backtest", "-s", "AdaptiveModel"]
    assert forms.argv("trade", {"strategy": "X", "live": True})[-1] == "--live"
    assert "--live" not in forms.argv("trade", {"strategy": "X", "live": False})
    assert "--epochs" not in forms.argv("backtest", {"strategy": "X", "epochs": 5})  # a field of another mode is dropped
    with pytest.raises(UsageError):
        forms.argv("backtest", {})
    with pytest.raises(UsageError):
        forms.argv("mine", {"strategy": "X"})


def test_defaults_come_from_the_strategy_then_the_settings_file(ws):
    shown = forms.defaults(ws, "backtest", "SmaCross")
    assert shown["max_open_trades"] == (3, "backproof.json") and shown["timeframe"][1] in ("strategy", "backproof.json")
    assert shown["param.fast"][1] == "strategy"
    assert forms.defaults(ws, "hyperopt", "SmaCross")["epochs"] == (100, "built in")
    assert forms.defaults(ws, "ai")["param.model"] == ("ridge", "strategy")  # the ai form is the AdaptiveModel strategy


@pytest.mark.parametrize("kind,text,expected", [("int", "5", 5), ("float", "0.3", 0.3), ("stake", "unlimited", "unlimited"), ("stake", "100", 100.0), ("list", "A/B, C/D", ["A/B", "C/D"]),
                                                 ("bool", "yes", True), ("bool", "", False), ("text", "20240101-20240601", "20240101-20240601")])
def test_answers_are_converted(kind, text, expected):
    assert forms.parse(kind, text) == expected


@pytest.mark.parametrize("kind,text", [("int", "five"), ("float", "nan"), ("float", "inf"), ("list", ""), ("list", "a;rm -rf"), ("text", "a b"), ("text", "x" * 200), ("bool", "maybe")])
def test_bad_answers_are_refused_with_a_reason(kind, text):
    with pytest.raises(UsageError):
        forms.parse(kind, text)


def test_the_terminal_asks_only_what_the_command_line_left_open(ws):
    asked = []
    answers = iter(["ETH/USDT BTC/USDT", "", "", "20240101-20240601", "", "5"])  # pairs, then stake kept, timeframe kept...

    def read(prompt):
        asked.append(prompt)
        return next(answers, "")

    words = forms.ask(ws, "backtest", ["-s", "SmaCross", "--timeframe", "1h"], read=read, write=lambda t: None)
    assert not any("Bar length" in q for q in asked) and any("Pairs" in q for q in asked)  # --timeframe was typed: not asked
    assert "--pairs" in words and "ETH/USDT" in words and "-s" not in words
    assert "(backproof.json)" in " ".join(asked)  # the default and where it comes from are shown


def test_a_wrong_answer_is_asked_again(ws):
    said, answers = [], iter(["many", "7", ""])
    words = forms.ask(ws, "hyperopt", ["-s", "SmaCross", "--pairs", "A/B", "--timeframe", "1d", "--timerange", "20240101-", "--stake-amount", "10", "--max-open-trades", "1"],
                      read=lambda p: next(answers, ""), write=said.append)
    assert said and "number" in said[0] and words == ["--epochs", "7"]


def test_the_command_alone_needs_no_question(ws):
    code, out = run(ws.root, "form", "--json", "backtest", "-s", "SmaCross", "--pairs", "BTC/USDT", "--print", "--no-ask")
    assert code == 0 and json.loads(out)["command"] == "backproof backtest -s SmaCross --pairs BTC/USDT"
    code, out = run(ws.root, "form", "ai", "--print", "--no-ask")
    assert code == 0 and "-s AdaptiveModel" in out
    code, out = run(ws.root, "form", "--json", "hyperopt", "--no-ask")
    assert code == 2 and "name the strategy" in json.loads(out)["error"]


def test_the_web_form_builds_commands_from_checked_values_and_never_trade_or_live(ws):
    from backproof import web
    app = web.App(ws)
    made = app.form_command({"mode": "hyperopt", "strategy": "SmaCross", "values": {"epochs": "20", "pairs": "BTC/USDT ETH/USDT", "exit.stoploss": "-0.1", "param.fast": 5}})
    assert made["command"] == "backproof hyperopt -s SmaCross --pairs BTC/USDT ETH/USDT --epochs 20 --set stoploss=-0.1 --param fast=5"
    assert app.form_command({"mode": "trade", "strategy": "SmaCross", "values": {}})["command"] == "backproof trade -s SmaCross"
    with pytest.raises(UsageError, match="never started"):
        app.start({"command": "form", "mode": "trade", "strategy": "SmaCross", "values": {}})
    for bad in ({"live": True}, {"strategy": "X"}, {"epochs": "9999"}, {"exit.stoploss": "__import__('os')"}, {"pairs": "A/B; rm -rf /"}, {"unknown": 1}, {"param.x y": 1}):
        with pytest.raises(UsageError):
            app.form_command({"mode": "hyperopt", "strategy": "SmaCross", "values": bad})
    with pytest.raises(UsageError):
        app.form_command({"mode": "trade", "strategy": "SmaCross", "values": {"live": True}})


def test_the_spec_lists_fields_defaults_and_the_parameters_of_the_strategy(ws):
    code, out = run(ws.root, "form-spec", "hyperopt", "-s", "SmaCross", "--json")
    spec = json.loads(out)
    assert code == 0 and {"epochs", "pairs", "stake_amount"} <= {f["name"] for f in spec["fields"]}
    assert any(p["name"] == "fast" for p in spec["params"]) and spec["strategy"] == "SmaCross"
    assert json.loads(run(ws.root, "form-spec", "ai", "--json")[1])["strategy"] == "AdaptiveModel"


@pytest.mark.parametrize("body", [
    {"mode": "trade", "strategy": "S", "values": {"pairs": "BTC/USDT --live"}},
    {"mode": "trade", "strategy": "--live", "values": {}},
    {"mode": "trade", "strategy": "S", "values": {"timeframe": "--live"}},
    {"mode": "trade", "strategy": "S", "values": {"param.--live": 1}},
    {"mode": "backtest", "strategy": "S", "values": {"pairs": "BTC/USDT --dir /tmp/x"}},
    {"mode": "trade", "strategy": "S", "values": {"max_open_trades": "-3"}},
    {"mode": "trade", "strategy": 5, "values": {}},
    {"mode": "trade", "strategy": "S", "values": {"stake_amount": "-5"}},
    {"strategy": "S", "values": {}},
])
def test_no_word_of_the_web_form_can_become_an_option(ws, body):
    from backproof import web
    with pytest.raises(UsageError):
        web.App(ws).form_command(body)


def test_a_wrong_mode_in_the_web_spec_is_a_400_not_a_500(ws):
    from backproof import web
    with pytest.raises(UsageError):
        web.App(ws).form_spec("live", None)
    with pytest.raises(UsageError):
        web.App(ws).start({"command": "form", "strategy": "S", "values": {}})


def test_validate_is_a_mode_of_the_form_and_the_web_runs_it_and_flags_become_booleans(ws):
    assert forms.command_text("validate", {"strategy": "SmaCross", "pairs": ["BTC/USDT"], "timerange": "20240101-", "enable_protections": True}) == \
        "backproof validate -s SmaCross --pairs BTC/USDT --timerange 20240101- --enable-protections"
    from backproof import web
    made = web.App(ws).form_command({"mode": "validate", "strategy": "SmaCross", "values": {"pairs": "BTC/USDT", "enable_dynamic_pairlist": True}})
    assert made["command"] == "backproof validate -s SmaCross --pairs BTC/USDT --enable-dynamic-pairlist"
    assert "--epochs" not in forms.argv("validate", {"strategy": "X", "epochs": 5})


def test_a_zero_is_a_value_and_odd_numbers_and_choices_are_refused(ws):
    assert forms.command_text("backtest", {"strategy": "S", "fee": 0}) == "backproof backtest -s S --fee 0"
    assert forms.command_text("hyperopt", {"strategy": "S", "holdout": 0, "random_state": 0}) == "backproof hyperopt -s S --random-state 0 --holdout 0"
    from backproof import web
    app = web.App(ws)
    assert app.form_command({"mode": "hyperopt", "strategy": "S", "values": {"holdout": 0, "fee": 0}})["command"] == "backproof hyperopt -s S --fee 0.0 --holdout 0.0"
    for bad in ({"fee": "1_0"}, {"fee": "-1.0"}, {"fee": "0.5"}, {"holdout": "5.0"}, {"export": "../../x"}, {"breakdown": "year"}, {"exit.stoploss": "1e999"}, {"param.fast": "NaN"}):
        with pytest.raises(UsageError):
            app.form_command({"mode": "backtest", "strategy": "S", "values": bad})
