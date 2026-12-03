"""The web page's onboarding: settings, keys (write only, off by default), strategies without code, coverage and the guide."""
import json
import os
import shutil
import threading
import urllib.error
import urllib.request

import pytest

from backproof import web
from backproof.workspace import Workspace, create


def serve(tmp_path, allow_keys=False):
    create(tmp_path)
    httpd = web.server(Workspace(tmp_path), 0, (), allow_keys)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def call(url, body=None):
    request = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers={"X-Backproof": "1"} if body is not None else {})
    try:
        with urllib.request.urlopen(request, timeout=60) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


@pytest.fixture()
def site(tmp_path):
    httpd, url = serve(tmp_path)
    yield url, tmp_path
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture()
def key_site(tmp_path):
    httpd, url = serve(tmp_path, allow_keys=True)
    yield url, tmp_path
    httpd.shutdown()
    httpd.server_close()


CROSS = {"name": "Cross", "description": "two averages", "indicators": [{"id": "fast", "type": "sma", "period": 5}, {"id": "slow", "type": "sma", "period": 20}],
         "entry": {"match": "all", "conditions": [{"left": "fast", "op": "crosses_above", "right": "slow"}]},
         "exit": {"match": "all", "conditions": [{"left": "fast", "op": "crosses_below", "right": "slow"}]}, "stoploss": -0.1}


def test_settings_are_shown_saved_and_checked(site):
    url, root = site
    code, shown = call(url + "/api/settings")
    assert code == 200 and shown["settings"]["max_open_trades"] == 3 and shown["keys_enabled"] is False and "binance" in shown["exchanges"] and "1h" in shown["timeframes"]
    code, out = call(url + "/api/save-settings", {"changes": {"exchange.pair_whitelist": ["BTC/USDT", "ETH/USDT"], "max_open_trades": 2, "fee": 0.001, "timeframe": "4h"}})
    assert code == 200 and out["settings"]["exchange.pair_whitelist"] == ["BTC/USDT", "ETH/USDT"]
    assert json.loads((root / "backproof.json").read_text())["max_open_trades"] == 2 and call(url + "/api/overview")[1]["exchange"] == "binance"
    before = (root / "backproof.json").read_text()
    for bad in ({"fee": 0.5}, {"max_open_trades": 0}, {"timeframe": "7m"}, {"stoploss": -0.1}, {"exchange.pair_whitelist": "BTC/USDT"}, {"exchange.pair_whitelist": ["BTC USDT"]}):
        assert call(url + "/api/save-settings", {"changes": bad})[0] == 400, bad
    assert (root / "backproof.json").read_text() == before
    assert call(url + "/api/save-settings", {"changes": {}})[0] == 400


def test_keys_are_refused_unless_the_page_was_started_for_it_and_are_never_shown_back(site, key_site):
    url, root = site
    code, out = call(url + "/api/save-keys", {"values": {"BINANCE_TESTNET_API_KEY": "SECRETVALUE1"}})
    assert code == 400 and "--allow-keys" in out["error"] and not (root / ".env").exists()
    url, root = key_site
    code, out = call(url + "/api/save-keys", {"values": {"BINANCE_TESTNET_API_KEY": "SECRETVALUE1", "TELEGRAM_CHAT_ID": "42"}})
    assert code == 200 and out["keys"]["BINANCE_TESTNET_API_KEY"] is True and "SECRETVALUE1" not in json.dumps(out)
    assert "BINANCE_TESTNET_API_KEY=SECRETVALUE1" in (root / ".env").read_text()
    if os.name == "posix":
        assert (root / ".env").stat().st_mode & 0o077 == 0
    shown = json.dumps(call(url + "/api/settings")[1]) + json.dumps(call(url + "/api/overview")[1])
    assert "SECRETVALUE1" not in shown and '"keys_enabled": true' in shown
    for bad in ({"PATH": "x"}, {"BINANCE_API_KEY": "a b"}, {"BINANCE_API_KEY": "x\nEVIL=1"}, {"BINANCE_API_KEY": 5}):
        assert call(url + "/api/save-keys", {"values": bad})[0] == 400, bad
    assert "EVIL" not in (root / ".env").read_text()


def test_a_strategy_without_code_is_described_saved_listed_edited_and_deleted(site):
    url, root = site
    code, out = call(url + "/api/describe-rules", {"spec": CROSS})
    assert code == 200 and out["text"].startswith("Buy when fast crosses above slow") and out["parameters"]["fast_period"] == 5
    code, out = call(url + "/api/describe-rules", {"spec": {"name": "Xy"}})
    assert code == 200 and "say when to buy" in out["error"]  # a half-written strategy is an answer, not a failure
    code, out = call(url + "/api/save-rules", {"spec": CROSS})
    assert code == 200 and out["saved"] == "Cross.rules.json" and (root / "strategies" / "Cross.rules.json").is_file()
    assert "Cross" in call(url + "/api/overview")[1]["builder_made"] and any(s["name"] == "Cross" for s in call(url + "/api/overview")[1]["strategies"])
    code, out = call(url + "/api/rules?name=Cross")
    assert code == 200 and out["spec"]["stoploss"] == -0.1
    assert call(url + "/api/save-rules", {"spec": CROSS, "overwrite": False})[0] == 400  # not over an existing one unless asked
    assert call(url + "/api/delete-rules", {"name": "Cross"})[0] == 200 and not (root / "strategies" / "Cross.rules.json").exists()
    assert call(url + "/api/delete-rules", {"name": "SmaCross"})[0] == 400  # a Python strategy is not deleted from here


@pytest.mark.parametrize("name", ["../x", "a/b", "..", "x.py", "SmaCross"])
def test_the_strategy_files_cannot_be_reached_by_a_crafted_name(site, name):
    url, root = site
    assert call(url + "/api/rules?name=" + name)[0] == 400
    assert call(url + "/api/delete-rules", {"name": name})[0] == 400
    assert call(url + "/api/save-rules", {"spec": {**CROSS, "name": name}})[0] == 400
    assert not list(root.glob("*.rules.json")) and not list((root / "strategies").glob("..*"))


def test_hostile_rules_are_refused(site):
    url, root = site
    for spec in ({**CROSS, "entry": {"match": "all", "conditions": [{"left": "__import__('os')", "op": ">", "right": 1}]}}, {**CROSS, "indicators": [{"id": "x", "type": "exec", "code": "1"}]},
                 {**CROSS, "description": "x" * 40000}, "close > 1", [1]):
        assert call(url + "/api/save-rules", {"spec": spec})[0] == 400
    assert not list((root / "strategies").glob("*.rules.json"))


def test_coverage_says_which_candle_files_exist(site):
    url, root = site
    shutil.copy(root / "data" / "DEMO_A.csv", root / "data" / "BTCUSDT.csv")
    code, out = call(url + "/api/coverage?pairs=BTC/USDT+ETH/USDT&timeframe=1d")
    assert code == 200 and out["pairs"][0]["rows"] > 100 and out["pairs"][1]["rows"] == 0 and out["pairs"][0]["first"]
    assert call(url + "/api/coverage?pairs=NOPE&timeframe=1d")[0] == 400 and call(url + "/api/coverage?pairs=BTC/USDT&timeframe=7m")[0] == 400


def test_the_guide_pages_exist_and_nothing_else_is_served(site):
    url, _ = site
    for name in web.HELP_PAGES:
        code, page = call(url + f"/api/help?name={name}")
        assert code == 200 and page["text"].startswith("# ") and len(page["pages"]) == len(web.HELP_PAGES)
    for bad in ("../app", "..%2Fapp", "nope", "start.md"):
        assert call(url + f"/api/help?name={bad}")[0] == 400


def test_a_validate_run_can_be_started_from_the_form(site):
    url, root = site
    shutil.copy(root / "data" / "DEMO_A.csv", root / "data" / "BTCUSDT.csv")
    code, out = call(url + "/api/form-command", {"mode": "validate", "strategy": "SmaCross", "values": {"pairs": "BTC/USDT", "timerange": "20200101-"}})
    assert code == 200 and out["command"] == "backproof validate -s SmaCross --pairs BTC/USDT --timerange 20200101-"


def test_parallel_settings_saves_neither_lose_updates_nor_see_each_others_invalid_file(site):
    url, root = site
    results = []

    def save(changes):
        results.append((tuple(changes), call(url + "/api/save-settings", {"changes": changes})[0]))
    for round_ in range(8):
        threads = [threading.Thread(target=save, args=({"seed": round_ + 1},)), threading.Thread(target=save, args=({"fee": 9},)),
                   threading.Thread(target=save, args=({"max_open_trades": round_ + 2},)), threading.Thread(target=save, args=({"cash": 1000 + round_},))]
        [t.start() for t in threads]
        [t.join() for t in threads]
        config = json.loads((root / "backproof.json").read_text())
        assert config.get("fee", 0.001) != 9  # the refused value never stays on disk
        assert config["seed"] == round_ + 1 and config["max_open_trades"] == round_ + 2 and config["cash"] == 1000 + round_  # no valid update is lost
    assert all(code == 400 for keys, code in results if keys == ("fee",)) and all(code == 200 for keys, code in results if keys != ("fee",))
    assert not list(root.glob("*.part"))


def test_a_pair_pattern_with_a_nested_repeat_is_refused_and_a_long_list_is_capped(site):
    url, root = site
    for bad in ({"exchange.pair_whitelist": ["(a+)+$"]}, {"exchange.pair_whitelist": ["x" * 90]}, {"exchange.pair_whitelist": ["BTC/USDT"] * 3000}):
        assert call(url + "/api/save-settings", {"changes": bad})[0] == 400
    assert call(url + "/api/save-settings", {"changes": {"exchange.pair_whitelist": [".*/USDT", "BTC/USDT", "BTC/USDT"]}})[1]["settings"]["exchange.pair_whitelist"] == [".*/USDT", "BTC/USDT"]
