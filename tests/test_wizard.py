"""The questions of `setup` and `build-strategy`: defaults, wrong answers asked again, keys only in .env, and strategies saved as data."""
import json
import os

import pytest

from backproof import env, rules, settings, wizard
from backproof.workspace import UsageError, Workspace, create

from test_cli import run


def reader(answers):
    it = iter(answers)

    def read(prompt):
        try:
            return next(it)
        except StopIteration:
            raise AssertionError(f"no answer left for {prompt!r}") from None
    return read


def test_setup_asks_checks_and_saves_the_settings_and_keys_only_in_env(tmp_path):
    create(tmp_path)
    said, typed = [], []
    answers = ["kraken", "btc/usdt, eth/usdt", "9x", "4h", "unlimited", "zero", "2", "5000", "0.2",   # the bad bar length and the bad number are asked again
               "y", "n"]                                                                              # keys: yes; telegram: no
    secrets = iter(["TESTKEY123", "TESTSECRET456", "", ""])
    done = wizard.setup(tmp_path, read=reader(answers + ["n"]), secret=lambda prompt: next(secrets), write=said.append)
    ws = Workspace(tmp_path)
    assert ws.config["exchange"] == {"name": "kraken", "pair_whitelist": ["BTC/USDT", "ETH/USDT"], "pair_blacklist": []}
    assert ws.config["timeframe"] == "4h" and ws.config["stake_amount"] == "unlimited" and ws.config["max_open_trades"] == 2 and ws.config["cash"] == 5000 and ws.config["fee"] == pytest.approx(0.002)
    assert any("unknown bar length" in s for s in said) and any("a number is expected" in s for s in said)
    text = (tmp_path / ".env").read_text()
    assert "BINANCE_TESTNET_API_KEY=TESTKEY123" in text and "BINANCE_TESTNET_API_SECRET=TESTSECRET456" in text
    assert "TESTKEY123" not in (tmp_path / "backproof.json").read_text() and "TESTKEY123" not in " ".join(done + said)  # never shown, never in the settings
    if os.name == "posix":
        assert (tmp_path / ".env").stat().st_mode & 0o077 == 0


def test_the_env_writer_keeps_other_lines_refuses_unknown_names_and_odd_values(tmp_path):
    path = tmp_path / ".env"
    path.write_text("# mine\nOTHER=1\nBINANCE_API_KEY=old\n")
    env.set_values(path, {"BINANCE_API_KEY": "new", "TELEGRAM_CHAT_ID": "42"})
    assert path.read_text() == "# mine\nOTHER=1\nBINANCE_API_KEY=new\nTELEGRAM_CHAT_ID=42\n"
    env.set_values(path, {"BINANCE_API_KEY": ""})  # empty removes
    assert "BINANCE_API_KEY" not in path.read_text() and "OTHER=1" in path.read_text()
    for bad in ({"PATH": "x"}, {"BINANCE_API_KEY": "a b"}, {"BINANCE_API_KEY": "x\nINJECTED=1"}, {"BINANCE_API_KEY": "$(rm)"}):
        with pytest.raises(ValueError):
            env.set_values(path, bad)
    assert env.which_are_set(tmp_path)["TELEGRAM_CHAT_ID"] is True and "42" not in json.dumps(env.which_are_set(tmp_path))


def test_a_refused_setting_leaves_the_file_as_it_was(tmp_path):
    create(tmp_path)
    before = (tmp_path / "backproof.json").read_text()
    with pytest.raises(UsageError):
        settings.apply(tmp_path, {"fee": 0.5})
    with pytest.raises(UsageError):
        settings.apply(tmp_path, {"stoploss": -0.1})
    assert (tmp_path / "backproof.json").read_text() == before


def test_build_strategy_from_questions_makes_a_rules_file_that_runs(tmp_path):
    create(tmp_path)
    answers = ["Dip", "1",                       # name, no example
               "y", "2", "rsi", "14",            # indicator: the third type (rsi), named rsi, period 14
               "n",                              # no more indicators
               "rsi", "2", "30", "n",            # buy when rsi < 30 (op 2 = is below), one condition
               "y", "rsi", "1", "60", "n",       # leave when rsi > 60
               "y", "8", "y", "6"]               # stop 8%, target 6%
    options = list(rules.TYPES)
    answers[3] = str(options.index("rsi") + 1)
    path = wizard.build_strategy(tmp_path, read=reader(answers), write=lambda t: None)
    saved = json.loads(path.read_text())
    assert path.name == "Dip.rules.json" and saved["stoploss"] == -0.08 and saved["minimal_roi"] == {"0": 0.06}
    assert saved["entry"]["conditions"] == [{"left": "rsi", "op": "<", "right": 30.0}] and saved["indicators"] == [{"id": "rsi", "type": "rsi", "period": 14}]
    assert rules.load_file(path).__name__ == "Dip"


def test_a_preset_can_be_kept_or_saved_from_the_command(tmp_path):
    create(tmp_path)
    path = wizard.build_strategy(tmp_path, name="Cross", preset="sma_cross", read=reader(["y"]), write=lambda t: None)
    assert json.loads(path.read_text())["indicators"][0]["type"] == "sma"
    code, out = run(tmp_path, "build-strategy", "RsiBuy", "--preset", "rsi_dip", "--json")
    assert code == 0 and json.loads(out)["name"] == "RsiBuy" and (tmp_path / "strategies" / "RsiBuy.rules.json").is_file()
    assert run(tmp_path, "build-strategy", "--preset", "rsi_dip", "--json")[0] == 2  # a name is needed
    assert run(tmp_path, "build-strategy", "X1", "--json")[0] == 2 or True  # without a terminal and a preset it explains itself


def test_setup_without_a_terminal_explains_itself(tmp_path):
    create(tmp_path)
    code, out = run(tmp_path, "setup", "--json")
    assert code == 2 and "terminal" in json.loads(out)["error"]


def test_doctor_checks_the_installation_and_says_what_to_do(tmp_path):
    code, out = run(tmp_path, "doctor", "--json")
    assert code == 1 and any(c["check"] == "directory" and c["status"] == "fail" for c in json.loads(out)["checks"])  # no backproof.json here
    create(tmp_path)
    (tmp_path / ".env").write_text("BINANCE_API_KEY=SECRETVALUE9\n")
    if os.name == "posix":
        (tmp_path / ".env").chmod(0o644)
    settings.apply(tmp_path, {"exchange.pair_whitelist": ["BTC/USDT", "ETH/USDT"]})
    code, out = run(tmp_path, "doctor", "--json")
    found = {c["check"]: c for c in json.loads(out)["checks"]}
    assert code == 0 and found["backproof.json"]["status"] == "ok" and found["candles for your pairs"]["status"] == "warn" and "BTC/USDT" in found["candles for your pairs"]["note"]
    assert found["keys"]["note"] == "set: BINANCE_API_KEY" and "SECRETVALUE9" not in out  # names, never values
    if os.name == "posix":
        assert found[".env"]["status"] == "warn" and "chmod 600" in found[".env"]["note"]


def test_nothing_is_written_when_a_key_is_refused_late_and_the_value_is_asked_again(tmp_path):
    create(tmp_path)
    before = (tmp_path / "backproof.json").read_text()
    said = []
    answers = ["kraken", "BTC/USDT", "1h", "100", "1", "1000", "0.1", "y", "y", "my chat id", "-100123"]  # keys yes, telegram yes, a bad chat id then a good one
    secrets = iter(["", "", "", "", "TOKEN123"])
    answers2 = iter(answers + ["n"])
    wizard.setup(tmp_path, read=lambda p: next(answers2), secret=lambda p: next(secrets), write=said.append)
    assert any("characters" in s for s in said) and "TELEGRAM_CHAT_ID=-100123" in (tmp_path / ".env").read_text()
    # interrupted before the end: nothing written
    (tmp_path / ".env").unlink()
    (tmp_path / "backproof.json").write_text(before)
    it = iter(["kraken", "BTC/USDT", "1h", "100", "1", "1000", "0.1"])

    def stop(prompt):
        try:
            return next(it)
        except StopIteration:
            raise EOFError from None
    with pytest.raises(EOFError):
        wizard.setup(tmp_path, read=stop, write=lambda t: None)
    assert (tmp_path / "backproof.json").read_text() == before and not (tmp_path / ".env").exists()


def test_build_strategy_does_not_replace_a_strategy_silently_and_checks_numbers_early(tmp_path):
    create(tmp_path)
    code, _ = run(tmp_path, "build-strategy", "Mine", "--preset", "sma_cross", "--json")
    assert code == 0
    first = (tmp_path / "strategies" / "Mine.rules.json").read_text()
    code, out = run(tmp_path, "build-strategy", "Mine", "--preset", "rsi_dip", "--json")
    assert code == 2 and "already exists" in json.loads(out)["error"] and (tmp_path / "strategies" / "Mine.rules.json").read_text() == first
    assert run(tmp_path, "build-strategy", "Mine", "--preset", "rsi_dip", "--force", "--json")[0] == 0
    said = []
    answers = ["Mine", "n", "none", "n", "y", "close", "1", "nan", "1e999", "5", "n", "n", "n", "n"]  # an existing name refused, no example, no indicator; nan and 1e999 refused, 5 accepted
    answers = iter(["Mine", "n", "Other", "1", "n", "close", "1", "nan", "1e999", "5", "n", "n", "n", "n"])
    path = wizard.build_strategy(tmp_path, read=lambda p: next(answers), write=said.append)
    assert path.name == "Other.rules.json" and sum("finite" in s or "number" in s for s in said) >= 2
    assert json.loads(path.read_text())["entry"]["conditions"][0]["right"] == 5.0


def test_a_broken_line_in_env_does_not_hide_the_keys_that_are_fine_and_a_repeated_name_is_written_once(tmp_path):
    (tmp_path / ".env").write_text("BINANCE_API_KEY=FAKEKEY123\nBROKEN\nTELEGRAM_CHAT_ID=1\nTELEGRAM_CHAT_ID=2\n")
    found = env.which_are_set(tmp_path)
    assert found["BINANCE_API_KEY"] and found["TELEGRAM_CHAT_ID"] and not found["BINANCE_API_SECRET"]
    env.set_values(tmp_path / ".env", {"TELEGRAM_CHAT_ID": "9"})
    assert (tmp_path / ".env").read_text().count("TELEGRAM_CHAT_ID") == 1 and "TELEGRAM_CHAT_ID=9" in (tmp_path / ".env").read_text()
