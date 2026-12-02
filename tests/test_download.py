"""Getting candles from an exchange: with fake exchanges, so nothing here needs a network."""
import json
import os
import subprocess
import sys

import pandas as pd
import pytest

from backproof import cli, download, env, ids, providers
from backproof.providers import Provider
from backproof.providers.coingecko import CoinGecko
from backproof.workspace import UsageError, Workspace, create

DAY = 86_400_000
AT = pd.Timestamp("2024-02-01")


def bar(day, price=10.0):
    """Daily candle opening at midnight of 2024-01-`day` (day 1 is January 1st)."""
    t = int(pd.Timestamp("2024-01-01").value // 1_000_000) + (day - 1) * DAY
    return [t, price, price + 2, price - 1, price + 1, 100.0]


class Fake(Provider):
    name = "fake"

    def __init__(self, days=range(1, 11), markets=None, fail=()):
        self.days, self.calls, self.fail = list(days), [], set(fail)
        self._markets = markets or [{"pair": "AAA/USDT", "base": "AAA", "quote": "USDT", "active": True},
                                    {"pair": "BBB/USDT", "base": "BBB", "quote": "USDT", "active": True},
                                    {"pair": "OLD/USDT", "base": "OLD", "quote": "USDT", "active": False},
                                    {"pair": "CCC/BTC", "base": "CCC", "quote": "BTC", "active": True}]

    def timeframes(self):
        return ["1d", "1h"]

    def markets(self, futures=False):
        return self._markets

    def candles(self, pair, timeframe, start_ms, stop_ms):
        self.calls.append((pair, start_ms, stop_ms))
        if pair in self.fail:
            raise UsageError("the exchange refused")
        return [b for b in map(bar, self.days) if start_ms <= b[0] and b[0] + DAY <= stop_ms]


@pytest.fixture()
def space(tmp_path):
    create(tmp_path)
    return Workspace(tmp_path)


def go(space, provider, pairs=("AAA/USDT",), at=AT, **options):
    return download.run(space, "binance", list(pairs), options.pop("timeframes", ["1d"]), options.pop("first", pd.Timestamp("2024-01-01")),
                        options.pop("last", None), provider=provider, at=at, say=lambda text: None, **options)


def stored(space, name="AAAUSDT"):
    return pd.read_csv(space.data / f"{name}.csv")


def test_a_download_writes_one_file_with_completed_candles(space):
    rows = go(space, Fake(days=range(1, 40)), at=pd.Timestamp("2024-01-10 12:00"))
    frame = stored(space)
    assert rows[0]["file"] == "AAAUSDT" and len(frame) == 9 and frame.date.iloc[-1] == "2024-01-09"  # Jan 10 is not over
    assert frame.columns.tolist() == ["date", "open", "high", "low", "close", "volume"]


def test_an_update_continues_from_the_last_candle_and_leaves_no_hole(space):
    go(space, Fake(days=range(1, 6)), at=pd.Timestamp("2024-01-06"))
    later = Fake(days=range(1, 20))
    rows = go(space, later, first=pd.Timestamp("2024-01-15"), at=pd.Timestamp("2024-01-18"))  # asks for a start far after the data
    frame = stored(space)
    assert len(frame) == 17 and frame.date.iloc[5] == "2024-01-06" and rows[0]["gaps"] == 0
    assert later.calls[0][1] == bar(5)[0] and any("continued from the last stored candle" in n for n in rows[0]["notes"])


def test_a_file_never_gets_shorter(space):
    go(space, Fake(days=range(1, 11)), at=pd.Timestamp("2024-01-12"))
    go(space, Fake(days=range(8, 12)), at=pd.Timestamp("2024-01-12"))
    assert len(stored(space)) == 11 and stored(space).date.iloc[0] == "2024-01-01"  # the new part joined; nothing was dropped


def test_an_earlier_start_needs_prepend(space):
    go(space, Fake(days=range(5, 11)), first=pd.Timestamp("2024-01-05"), at=pd.Timestamp("2024-01-12"))
    plain = go(space, Fake(days=range(1, 11)), first=pd.Timestamp("2024-01-01"), at=pd.Timestamp("2024-01-12"))
    assert len(stored(space)) == 6 and any("--prepend" in n for n in plain[0]["notes"])
    go(space, Fake(days=range(1, 11)), first=pd.Timestamp("2024-01-01"), at=pd.Timestamp("2024-01-12"), prepend=True)
    assert len(stored(space)) == 10 and stored(space).date.iloc[0] == "2024-01-01"


def test_erase_starts_again(space):
    go(space, Fake(days=range(1, 11)), at=pd.Timestamp("2024-01-12"))
    go(space, Fake(days=range(6, 11)), first=pd.Timestamp("2024-01-06"), at=pd.Timestamp("2024-01-12"), erase=True)
    assert len(stored(space)) == 5


def test_a_stop_cannot_leave_half_a_file(space, monkeypatch):
    go(space, Fake(days=range(1, 6)), at=pd.Timestamp("2024-01-06"))
    before = (space.data / "AAAUSDT.csv").read_text()
    monkeypatch.setattr(pd.DataFrame, "to_csv", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        go(space, Fake(days=range(1, 20)), at=pd.Timestamp("2024-01-18"))
    assert (space.data / "AAAUSDT.csv").read_text() == before and not list(space.data.glob(".part-*"))


def test_one_failing_pair_does_not_stop_the_others_and_is_named(space):
    with pytest.raises(UsageError, match=r"BBB/USDT 1d: the exchange refused \(saved: AAA/USDT 1d\)"):
        go(space, Fake(fail={"BBB/USDT"}), pairs=("AAA/USDT", "BBB/USDT"))
    assert (space.data / "AAAUSDT.csv").is_file() and not (space.data / "BBBUSDT.csv").exists()


def test_gaps_in_the_exchange_data_are_reported(space):
    rows = go(space, Fake(days=[1, 2, 3, 7, 8]), at=pd.Timestamp("2024-01-12"))
    assert rows[0]["gaps"] == 1 and any("gap" in n for n in rows[0]["notes"])


def test_patterns_stand_for_markets_and_are_capped(space):
    fake = Fake()
    assert download.expand(fake, [".*/USDT"]) == ["AAA/USDT", "BBB/USDT"]
    assert download.expand(fake, [".*/USDT"], include_inactive=True) == ["AAA/USDT", "BBB/USDT", "OLD/USDT"]
    assert download.expand(fake, [".*/USDT"], blacklist=["BBB/.*"]) == ["AAA/USDT"]
    assert download.expand(fake, ["CCC/BTC", "AAA/USDT"]) == ["CCC/BTC", "AAA/USDT"]
    with pytest.raises(UsageError, match="--max-pairs 2"):
        download.expand(fake, [".*/USDT"], limit=1)
    with pytest.raises(UsageError, match="no pair matches"):
        download.expand(fake, ["ZZZ/.*"])
    with pytest.raises(UsageError, match="not a valid pattern"):
        download.expand(fake, ["(["])


def test_a_huge_request_is_refused_before_it_starts(space):
    with pytest.raises(UsageError, match="--max-bars"):
        go(space, Fake(), timeframes=["1h"], first=pd.Timestamp("2010-01-01"), max_bars=1000)


def test_the_period_is_given_one_way_only():
    at = pd.Timestamp("2024-03-10 15:00")
    assert download.window(days=10, at=at)[0] == pd.Timestamp("2024-02-29")
    assert download.window(timerange="20240101-20240201") == (pd.Timestamp("2024-01-01"), pd.Timestamp("2024-02-01"))
    assert download.window(timerange="20240101-") == (pd.Timestamp("2024-01-01"), None)
    assert download.window(timeframe="1m", at=at)[0] == pd.Timestamp("2024-02-09")
    assert download.window(timeframe="1d", at=at)[0] == pd.Timestamp("2019-01-01")
    for wrong in ({"days": 5, "timerange": "20240101-"}, {"timerange": "2024-01-01"}, {"timerange": "-"}, {"days": 0}, {"start": "yesterday"}):
        with pytest.raises(UsageError):
            download.window(**wrong)


def test_names_round_trip():
    assert ids.stem("binance", "BTC/USDT", "1d") == "BTCUSDT" and ids.stem("binance", "ETH/USDT", "1h") == "ETHUSDT-1h"
    assert ids.stem("kraken", "BTC/USD", "1h") == "kraken.BTC_USD-1h" and ids.stem("binanceusdm", "BTC/USDT:USDT", "4h") == "binanceusdm.BTC_USDT_USDT-4h"
    assert ids.resolve("kraken:BTC/USD@1h") == "kraken.BTC_USD-1h" and ids.resolve("binanceusdm:BTC/USDT:USDT@4h") == "binanceusdm.BTC_USDT_USDT-4h"
    assert ids.resolve("BTCUSDT-1h") == "BTCUSDT-1h"
    assert ids.parse("kraken.BTC_USD-1h") == ("kraken", "BTC/USD", "1h") and ids.parse("binanceusdm.BTC_USDT_USDT-4h") == ("binanceusdm", "BTC/USDT:USDT", "4h")
    assert ids.legacy_pair("BTCUSDT") == "BTC/USDT" and ids.legacy_pair("ethbtc") == "ETH/BTC" and ids.legacy_pair("SOL/USDT") == "SOL/USDT"
    for wrong in ("BTC", "../x/y", "BTC/USDT/EXTRA"):
        with pytest.raises(UsageError):
            ids.legacy_pair(wrong)


def test_the_env_file(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("# keys\nMY_KEY=abc\nexport OTHER='with space'\n\nEMPTY=\n")
    assert env.read(tmp_path / ".env") == {"MY_KEY": "abc", "OTHER": "with space", "EMPTY": ""}
    monkeypatch.setenv("MY_KEY", "from the environment")
    assert env.get(tmp_path, "MY_KEY") == "from the environment" and env.get(tmp_path, "OTHER") == "with space"
    assert env.get(tmp_path, "ABSENT", "x") == "x"
    (tmp_path / ".env").write_text("not a line\n")
    with pytest.raises(ValueError, match="line 1"):
        env.read(tmp_path / ".env")


@pytest.mark.skipif(os.name != "posix", reason="file permissions work differently on Windows")
def test_a_world_readable_env_file_is_flagged(tmp_path, capsys):
    path = tmp_path / ".env"
    path.write_text("A_KEY=1\n")
    os.chmod(path, 0o644)
    env.get(tmp_path, "A_KEY")
    assert "chmod 600" in capsys.readouterr().err
    os.chmod(path, 0o600)
    env.get(tmp_path, "A_KEY")
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("setting", [{"exchange": {"name": "binance", "api_key": "abc"}}, {"exchange": {"secret": "x"}}, {"telegram": {"token": "t"}},
                                     {"exchange": {"ccxt_config": {"apiKey": "k"}}}, {"password": "p"}])
def test_secrets_are_refused_in_the_settings_file(tmp_path, setting):
    create(tmp_path)
    config = json.loads((tmp_path / "backproof.json").read_text())
    config.update(setting)
    (tmp_path / "backproof.json").write_text(json.dumps(config))
    with pytest.raises(UsageError, match=r"\.env"):
        Workspace(tmp_path)


@pytest.mark.parametrize("setting", [{"trading_mode": "futures"}, {"pairlists": []}, {"dry_run": False}, {"freqai": {}}, {"telegram": {}}])
def test_freqtrade_settings_that_do_nothing_yet_are_refused_by_name(tmp_path, setting):
    create(tmp_path)
    config = json.loads((tmp_path / "backproof.json").read_text())
    config.update(setting)
    (tmp_path / "backproof.json").write_text(json.dumps(config))
    with pytest.raises(UsageError, match=f"{next(iter(setting))}: not supported yet"):
        Workspace(tmp_path)


def test_exchange_settings_are_checked(tmp_path):
    create(tmp_path)
    for setting, word in (({"exchange": {"name": "Not Valid"}}, "exchange.name"), ({"exchange": {"pair_whitelist": "BTC/USDT"}}, "pair_whitelist"),
                          ({"timeframes": ["7h"]}, "timeframes"), ({"exchange": {"color": 1}}, "exchange.color")):
        config = json.loads((tmp_path / "backproof.json").read_text())
        config.update(setting)
        (tmp_path / "backproof.json").write_text(json.dumps(config))
        with pytest.raises(UsageError, match=word):
            Workspace(tmp_path)
        create(tmp_path)
        (tmp_path / "backproof.json").unlink()
        create(tmp_path)


def test_init_protects_the_keys(tmp_path):
    create(tmp_path)
    assert ".env" in (tmp_path / ".gitignore").read_text().split() and (tmp_path / ".env.example").is_file()
    assert "=" not in "".join(l.split("=", 1)[1] for l in (tmp_path / ".env.example").read_text().splitlines() if "=" in l and not l.startswith("#"))


def test_coingecko_converts_its_close_times_and_asks_for_a_key(tmp_path):
    create(tmp_path)
    seen = []

    def http(url, headers):
        seen.append((url, headers))
        t = int(pd.Timestamp("2024-01-03").value // 1_000_000)
        return [[t, 1, 3, 0.5, 2], [t + DAY, 2, 4, 1, 3]]  # CoinGecko stamps a candle with its close

    with pytest.raises(UsageError, match="COINGECKO_API_KEY"):
        CoinGecko(tmp_path, http).candles("bitcoin/usd", "1d", 0, 10**13)
    (tmp_path / ".env").write_text("COINGECKO_API_KEY=CG-test\n")
    rows = CoinGecko(tmp_path, http).candles("bitcoin/usd", "1d", int(pd.Timestamp("2024-01-01").value // 1_000_000), int(pd.Timestamp("2024-01-10").value // 1_000_000))
    assert rows[0] == [int(pd.Timestamp("2024-01-02").value // 1_000_000), 1, 3, 0.5, 2, 0.0]  # the open is a day before the stamp
    assert seen[0][1] == {"x-cg-pro-api-key": "CG-test"} and "ohlc/range" in seen[0][0] and "interval=daily" in seen[0][0]
    with pytest.raises(UsageError, match="no 4h"):
        CoinGecko(tmp_path, http).candles("bitcoin/usd", "4h", 0, 1)


def test_the_command_line_downloads_updates_and_names_what_it_did(tmp_path, monkeypatch, capsys):
    create(tmp_path)
    fake = Fake(days=range(1, 6))
    monkeypatch.setattr(providers, "get", lambda name, root=None, http=None: fake)
    monkeypatch.setattr(download, "now", lambda: pd.Timestamp("2024-01-06"))
    code = cli.main(["--dir", str(tmp_path), "download-data", "AAAUSDT", "--pairs", "BBB/USDT", "--timerange", "20240101-", "--json"])
    rows = json.loads(capsys.readouterr().out)
    assert code == 0 and [r["file"] for r in rows] == ["AAAUSDT", "BBBUSDT"] and (tmp_path / "data" / "BBBUSDT.csv").is_file()
    code = cli.main(["--dir", str(tmp_path), "download-data", "AAAUSDT", "--data-format", "feather"])
    assert code == 2 and "only csv" in capsys.readouterr().err
    code = cli.main(["--dir", str(tmp_path), "download-data"])
    assert code == 2 and "no pair" in capsys.readouterr().err
    cli.main(["--dir", str(tmp_path), "new-config", "--exchange", "binance", "--pairs", "AAA/USDT", "--timeframes", "1d"])
    capsys.readouterr()
    assert cli.main(["--dir", str(tmp_path), "download-data", "--days", "3", "--json"]) == 0  # pairs and bar lengths from the settings file
    assert json.loads(capsys.readouterr().out)[0]["pair"] == "AAA/USDT"
    before = (tmp_path / "backproof.json").read_text()
    assert cli.main(["--dir", str(tmp_path), "new-config", "--timeframes", "7h"]) == 2 and (tmp_path / "backproof.json").read_text() == before


def test_the_listing_commands_work_offline_for_the_built_in_sources(tmp_path, monkeypatch, capsys):
    create(tmp_path)
    monkeypatch.setattr(providers, "get", lambda name, root=None, http=None: Fake())
    assert cli.main(["--dir", str(tmp_path), "list-pairs", "--quote", "USDT", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == ["AAA/USDT", "BBB/USDT"]
    assert cli.main(["--dir", str(tmp_path), "list-markets", "--all", "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)) == 4
    assert cli.main(["--dir", str(tmp_path), "list-timeframes", "--json"]) == 0 and json.loads(capsys.readouterr().out) == ["1d", "1h"]
    assert cli.main(["list-exchanges", "--json"]) == 0 and "binance" in capsys.readouterr().out


CANARY = "CANARY-9f3b7c1e-do-not-print"


def test_a_key_never_appears_in_any_output(tmp_path):
    """Whatever the command, the key set for CoinGecko must not be printed, stored in a result or put in an error."""
    create(tmp_path)
    (tmp_path / ".env").write_text(f"COINGECKO_API_KEY={CANARY}\nBINANCE_API_SECRET={CANARY}\nTWELVEDATA_API_KEY={CANARY}\n")
    os.chmod(tmp_path / ".env", 0o600)
    commands = [["show-config"], ["list-data"], ["list-strategies"], ["backtest", "-s", "SmaCross"], ["list-timeframes", "--exchange", "coingecko"],
                ["list-timeframes", "--exchange", "twelvedata"], ["download-data", "AAPL/STOCK", "--exchange", "twelvedata", "--timeframes", "7h"],
                ["download-data", "bitcoin/usd", "--exchange", "coingecko", "--timeframes", "4h"], ["download-data", "BTC/USDT", "--exchange", "binance", "--timeframes", "7h"],
                ["new-config", "--exchange", "coingecko"], ["validate", "-s", "SmaCross"], ["skill"]]
    for command in commands:
        p = subprocess.run([sys.executable, "-m", "backproof", "--dir", str(tmp_path), *command], capture_output=True, text=True, timeout=600,
                           env={**os.environ, "COINGECKO_API_KEY": CANARY, "BINANCE_API_SECRET": CANARY, "TWELVEDATA_API_KEY": CANARY})
        assert CANARY not in p.stdout + p.stderr, command
    for path in tmp_path.rglob("*"):
        if path.is_file() and path.name != ".env":
            assert CANARY.encode() not in path.read_bytes(), path


class FakeExchange:
    """Stands for a ccxt exchange: pages of 3 candles, one candle still open."""
    has = {"fetchOHLCV": True}
    timeframes = {"1h": "1h", "1d": "1d"}
    markets = {"BTC/USD": {"symbol": "BTC/USD", "base": "BTC", "quote": "USD", "spot": True, "swap": False, "linear": None, "active": True},
               "ETH/USD:USD": {"symbol": "ETH/USD:USD", "base": "ETH", "quote": "USD", "spot": False, "swap": True, "linear": True, "active": True}}

    def __init__(self, config):
        self.config, self.calls = config, []

    def load_markets(self):
        return self.markets

    def parse_timeframe(self, frame):
        return {"1h": 3600, "1d": 86400}[frame]

    def fetch_ohlcv(self, pair, frame, since=None, limit=None):
        self.calls.append(since)
        hour = 3_600_000
        every = [[1_700_000_000_000 // hour * hour + k * hour, 1, 2, 0.5, 1.5, 10] for k in range(10)]
        return [r for r in every if r[0] >= since][:3]


def test_the_ccxt_source_pages_through_candles_and_uses_no_key(monkeypatch):
    import types
    module = types.SimpleNamespace(exchanges=["fakex"], fakex=FakeExchange)
    monkeypatch.setitem(sys.modules, "ccxt", module)
    from backproof.providers.exchanges import Ccxt
    source = Ccxt("fakex")
    assert source.api.config == {"enableRateLimit": True} and source.timeframes() == ["1h", "1d"]
    assert [m["pair"] for m in source.markets()] == ["BTC/USD"] and [m["pair"] for m in source.markets(futures=True)] == ["ETH/USD:USD"]
    start = 1_700_000_000_000 // 3_600_000 * 3_600_000
    rows = source.candles("BTC/USD", "1h", start, start + 8 * 3_600_000)
    assert len(rows) == 8 and [r[0] for r in rows] == sorted(r[0] for r in rows) and rows[-1][0] == start + 7 * 3_600_000  # the 9th is not over
    assert len(source.api.calls) >= 3
    with pytest.raises(UsageError, match="no 4h"):
        source.candles("BTC/USD", "4h", 0, 1)
    with pytest.raises(UsageError, match="has no market"):
        source.candles("XRP/USD", "1h", 0, 1)
    with pytest.raises(UsageError, match="unknown exchange"):
        Ccxt("nowhere")


def test_without_ccxt_the_message_says_how_to_get_it(monkeypatch):
    monkeypatch.setitem(sys.modules, "ccxt", None)
    with pytest.raises(UsageError, match=r"pip install 'backproof\[exchanges\]'"):
        providers.get("kraken")


def test_twelvedata_asks_with_the_key_in_a_header_walks_back_and_keeps_completed_bars(tmp_path):
    from backproof.providers.twelvedata import TwelveData
    create(tmp_path)
    seen = []
    day = DAY

    def http(url, headers):
        seen.append((url, headers))
        base = int(pd.Timestamp("2024-01-01").value // 1_000_000)
        if len(seen) == 1:  # newest first, 5000 of them, the last still open
            return {"status": "ok", "values": [{"datetime": pd.Timestamp(base + k * day, unit="ms").strftime("%Y-%m-%d"), "open": "1", "high": "2", "low": "0.5",
                                                "close": "1.5", "volume": "10"} for k in range(5000, 0, -1)]}
        return {"status": "ok", "values": []}

    with pytest.raises(UsageError, match="TWELVEDATA_API_KEY"):
        TwelveData(tmp_path, http, 0).candles("AAPL/STOCK", "1d", 0, 10**13)
    (tmp_path / ".env").write_text("TWELVEDATA_API_KEY=TD-test\n")
    start = int(pd.Timestamp("2024-01-01").value // 1_000_000)
    rows = TwelveData(tmp_path, http, 0).candles("AAPL/STOCK", "1d", start, start + 3 * day)
    assert [r[0] for r in rows] == [start + day, start + 2 * day] or len(rows) == 2  # bars that closed before the end of the period only
    assert seen[0][1] == {"Authorization": "apikey TD-test"} and "symbol=AAPL&" in seen[0][0] and "timezone=UTC" in seen[0][0] and "TD-test" not in seen[0][0]
    with pytest.raises(UsageError, match="no 7h"):
        TwelveData(tmp_path, http, 0).candles("AAPL/STOCK", "7h", 0, 1)

    def refuse(url, headers):
        return {"status": "error", "code": 429, "message": "You have run out of API credits for the current minute"}

    with pytest.raises(UsageError, match="run out of API credits") as caught:
        TwelveData(tmp_path, refuse, 0).candles("EUR/USD", "1h", start, start + day)
    assert "TD-test" not in str(caught.value)
    with pytest.raises(UsageError, match="name the symbols"):
        TwelveData(tmp_path, http, 0).markets()
