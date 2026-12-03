"""The history of the live bot, from its journal: closed and open trades, and the reports of Freqtrade's Telegram commands."""
import json

import pytest

from backproof import live, notify, tradelog
from backproof.workspace import create

from test_live import FakeVenue
from test_trade import LIMITS
from test_cli import run


def fill(journal, at, pair, side, units, price, fee=0.0):
    journal.rows  # noqa: B018 (the journal is a file: rows are appended in order)
    journal.add(client_id=f"{pair}{at}{side}", pair=pair, outcome="fill", side=side, units=units, price=price, fee_quote=fee, at=at)


@pytest.fixture()
def book(tmp_path):
    j = live.Journal(tmp_path / "live" / "journal-sandbox.jsonl")
    fill(j, "2026-12-01T10:00:00", "BTC/USDT", "buy", 2.0, 100.0)
    fill(j, "2026-12-01T22:30:00", "BTC/USDT", "sell", 2.0, 110.0, fee=0.5)   # +20 -0.5
    fill(j, "2026-12-02T08:00:00", "ETH/USDT", "buy", 10.0, 10.0, fee=0.1)
    fill(j, "2026-12-02T09:00:00", "ETH/USDT", "sell", 4.0, 9.0)                # a part
    fill(j, "2026-12-03T09:00:00", "ETH/USDT", "sell", 6.0, 9.5)                # the rest: loss
    fill(j, "2026-12-03T10:00:00", "SOL/USDT", "buy", 1.0, 50.0)                # still open
    return j


def test_trades_are_rebuilt_from_the_fills_with_partial_sales_and_fees(book):
    closed, open_ = live.Book(book).trades()
    assert [t["pair"] for t in closed] == ["BTC/USDT", "ETH/USDT"]
    btc, eth = closed
    assert btc["profit"] == pytest.approx(19.5) and btc["ratio"] == pytest.approx(19.5 / 200) and btc["minutes"] == 750
    assert eth["cost"] == pytest.approx(100.1) and eth["proceeds"] == pytest.approx(4 * 9 + 6 * 9.5) and eth["profit"] == pytest.approx(93 - 100.1)
    assert [(t["pair"], t["units"], t["cost"]) for t in open_] == [("SOL/USDT", 1.0, 50.0)]


def test_the_reports(book):
    closed, open_ = live.Book(book).trades()
    assert tradelog.last_trades(closed, 1).startswith("ETH/USDT: -7.09% (-7.10)")
    assert tradelog.by_period(closed, "day").splitlines() == ["2026-12-03: -7.10 (1 trade)", "2026-12-01: +19.50 (1 trade)"]
    assert tradelog.by_period(closed, "week").splitlines() == ["2026-11-30: +12.40 (2 trades)"]  # the week of Monday 30 November
    assert tradelog.by_period(closed, "month") == "2026-12: +12.40 (2 trades)"
    assert tradelog.performance(closed).splitlines()[0].startswith("BTC/USDT: +19.50 (1 trades")
    assert "closed profit +12.40 in 2 trades, 50% won" in tradelog.profit(closed, 0.0)
    assert "SOL/USDT: 1 units since 2026-12-03T10:00, +10.00% (+5.00)" in tradelog.status(open_, {"SOL/USDT": 55.0})
    assert tradelog.last_trades([], 3) == "no closed trade yet" and tradelog.status([], {}) == "no open trade"


def test_the_telegram_commands_report_from_the_journal(book, tmp_path):
    venue = FakeVenue()
    venue.price = lambda pair: 55.0
    venue.rules = lambda pair: {"step": 0.001, "min_units": 0.001, "min_cost": 1.0}
    control = notify.Control(venue, book, ["BTC/USDT"], LIMITS, tmp_path / "STOP", "9.9")
    assert "BTC/USDT: +19.50" in control("/performance") and "2026-12-01" in control("/daily 5") and "2026-12" in control("/monthly")
    assert control("/trades 1").count("\n") == 0 and control("/trades").count("\n") == 1
    assert "SOL/USDT" in control("/status") and "closed profit +12.40" in control("/profit")


def test_show_trades_prints_the_journal(book, tmp_path):
    create(tmp_path)
    code, out = run(tmp_path, "show-trades", "--json")
    found = json.loads(out)
    assert code == 0 and len(found["closed"]) == 2 and found["open"][0]["pair"] == "SOL/USDT"
    assert run(tmp_path, "show-trades", "--live", "--json")[0] == 2  # no real-money journal here
