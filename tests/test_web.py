import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from backproof import web


@pytest.fixture(scope="module")
def site(ws):
    httpd = web.server(ws, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def call(url, body=None, headers=None, raw=None):
    payload = raw if raw is not None else None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=payload, headers=headers if headers is not None else ({"X-Backproof": "1"} if payload else {}))
    try:
        with urllib.request.urlopen(request, timeout=120) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_pages_answer_and_only_to_the_local_name(site):
    for path in ("/", "/app.js", "/style.css", "/api/overview", "/api/jobs"):
        assert call(site + path)[0] == 200, path
    assert call(site + "/api/overview", headers={"Host": "evil.example"})[0] == 403


@pytest.mark.parametrize("path", ["/api/report?name=../backproof", "/api/report?name=.x", "/picture/../backproof.json", "/../pyproject.toml", "/api/x"])
def test_no_file_outside_results(site, path):
    assert call(site + path)[0] == 404


@pytest.mark.parametrize("body", [
    {"command": "init", "symbol": "DEMO_A"}, {"command": "backtest", "symbol": "../x", "strategy": "SmaCross"},
    {"command": "backtest", "symbol": "DEMO_A", "strategy": "--help"}, {"command": "compare", "symbol": "DEMO_A", "strategies": []},
    {"command": "ml", "symbol": "DEMO_A", "models": ["x"]}, {"command": "optimize", "symbol": "DEMO_A", "strategy": "SmaCross", "detail": "DEMO_B"},
    {"command": "backtest", "strategy": "CrossMomentum", "symbol": "DEMO_A"}, {"command": "backtest", "strategy": "CrossMomentum", "symbols": ["DEMO_A"]},
    {"command": "backtest", "strategy": "CrossMomentum", "symbols": ["DEMO_A", "DEMO_A"]},
    {"command": "backtest", "strategy": "CrossMomentum", "symbols": ["DEMO_A", "--help"]},
    {"command": "compare", "strategies": ["CrossMomentum"], "symbol": "DEMO_A"},
])
def test_bad_runs_are_refused(site, body):
    assert call(site + "/api/run", body)[0] == 400


def test_post_needs_the_page_header_and_valid_json(site):
    assert call(site + "/api/run", {"command": "backtest"}, headers={})[0] == 403
    for raw in (b"[1]", b"nope", b"x" * 5000):
        assert call(site + "/api/run", raw=raw)[0] == 400


def test_a_run_produces_a_readable_report(site):
    code, body = call(site + "/api/run", {"command": "backtest", "symbol": "DEMO_A", "strategy": "SmaCross"})
    assert code == 200
    wanted = json.loads(body)["id"]
    for _ in range(200):
        job = next(j for j in json.loads(call(site + "/api/jobs")[1]) if j["id"] == wanted)
        if job["state"] not in ("waiting", "running"):
            break
        time.sleep(0.3)
    assert job["state"] == "done", job
    found = json.loads(call(site + "/api/report?name=backtest_SmaCross_DEMO_A")[1])
    assert "Sharpe" in found["text"] and call(site + found["picture"])[0] == 200


@pytest.mark.parametrize("body", [{"command": "overfit", "symbol": "DEMO_A", "strategy": "Momentum"},
                                  {"command": "backtest", "strategy": "CrossMomentum", "symbols": ["DEMO_A", "DEMO_B"]},
                                  {"command": "ml-cv", "symbol": "DEMO_A", "models": ["ridge"]}], ids=lambda b: b["command"])
def test_new_checks_run_from_the_page(site, body):
    code, answer = call(site + "/api/run", body)
    assert code == 200, answer
    wanted = json.loads(answer)["id"]
    for _ in range(400):
        job = next(j for j in json.loads(call(site + "/api/jobs")[1]) if j["id"] == wanted)
        if job["state"] not in ("waiting", "running"):
            break
        time.sleep(0.3)
    assert job["state"] == "done", job


def test_one_more_name_is_accepted_exactly_and_nothing_near_it(ws):
    name = "machine.example.net:8445"
    httpd = web.server(ws, 0, (name,))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/api/jobs"
    try:
        assert call(url, headers={"Host": name})[0] == 200 and call(url)[0] == 200
        for near in ("machine.example.net", "machine.example.net:8446", "evil.machine.example.net:8445", "machine.example.net.evil.com:8445",
                     "machine.example.net.:8445", "evil.example"):
            assert call(url, headers={"Host": near})[0] == 403, near
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_without_the_option_only_local_names_answer(site):
    assert call(site + "/api/jobs", headers={"Host": "machine.example.net:8445"})[0] == 403


@pytest.mark.parametrize("junk", ["a b", "a/b", "user@host", "http://x", "", "x:port", "x:1:2", "*"])
def test_a_host_name_is_checked(junk):
    from backproof import cli
    with pytest.raises(Exception):
        cli.host(junk)
    assert cli.host("machine.example.net:8445") == "machine.example.net:8445"


@pytest.mark.parametrize("body", [
    {"command": "download-data", "exchange": "binance", "pairs": ["BTC/USDT"], "timeframes": ["1d"], "days": 30},
    {"command": "download-data", "exchange": "kraken", "pairs": ["BTC/USD", "ETH/USD"], "timeframes": ["1h", "1d"], "days": 3650, "futures": False},
    {"command": "download-data", "exchange": "binanceusdm", "pairs": ["BTC/USDT:USDT"], "timeframes": ["4h"], "days": 5, "futures": True}])
def test_the_download_form_builds_a_safe_command(ws, body):
    args = web.App(ws).download_arguments(body)
    assert args[:2] == ["download-data", "--exchange"] and "--max-pairs" in args and "--days" in args and not any(a.startswith("--erase") for a in args)


@pytest.mark.parametrize("body", [
    {"command": "download-data", "exchange": "coingecko", "pairs": ["bitcoin/usd"], "timeframes": ["1d"], "days": 30},
    {"command": "download-data", "exchange": "twelvedata", "pairs": ["AAPL/STOCK"], "timeframes": ["1d"], "days": 30},
    {"command": "download-data", "exchange": "binance", "pairs": [".*/USDT"], "timeframes": ["1d"], "days": 30},
    {"command": "download-data", "exchange": "binance", "pairs": ["BTC/USDT --erase"], "timeframes": ["1d"], "days": 30},
    {"command": "download-data", "exchange": "binance", "pairs": ["A/B"] * 21, "timeframes": ["1d"], "days": 30},
    {"command": "download-data", "exchange": "binance", "pairs": ["BTC/USDT"], "timeframes": ["1m", "5m", "15m", "30m"], "days": 30},
    {"command": "download-data", "exchange": "binance", "pairs": ["BTC/USDT"], "timeframes": ["7h"], "days": 30},
    {"command": "download-data", "exchange": "binance", "pairs": ["BTC/USDT"], "timeframes": ["1d"], "days": 4000},
    {"command": "download-data", "exchange": "binance", "pairs": ["BTC/USDT"], "timeframes": ["1d"], "days": "30"},
    {"command": "download-data", "exchange": "../x", "pairs": ["BTC/USDT"], "timeframes": ["1d"], "days": 30},
    {"command": "download-data", "exchange": "binance", "pairs": [], "timeframes": ["1d"], "days": 30}])
def test_the_download_form_refuses_what_could_be_abused(site, body):
    assert call(site + "/api/run", body)[0] == 400
