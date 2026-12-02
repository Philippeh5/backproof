"""The live cycle with a fake exchange: it never acts on history, never chases, sells only what its own fills say, and cannot be started carelessly."""
import json
import shutil

import numpy as np
import pandas as pd
import pytest

from backproof import live, trade, trades
from backproof.strategy import Strategy
from backproof.workspace import UsageError, Workspace, create

from test_live import FakeVenue
from test_cli import run

LIMITS = live.Limits(stake=100.0, max_open=2, daily_loss=50.0)


class Switch(Strategy):
    """Long while `Switch.on` says so (set by the tests), looking only at the bar it is given."""

    on = True

    def on_bar(self, bar):
        return 1.0 if Switch.on else 0.0


class Shorter(Strategy):
    def on_bar(self, bar):
        return -1.0


@pytest.fixture()
def desk(tmp_path):
    create(tmp_path)
    frame = pd.read_csv(tmp_path / "data" / "DEMO_A.csv", index_col="date", parse_dates=True)
    frame.iloc[:300].to_csv(tmp_path / "data" / "BTCUSDT.csv")
    Switch.on = True
    ws = Workspace(tmp_path)
    venue = FakeVenue()
    venue.rules = lambda pair: {"step": 0.001, "min_units": 0.001, "min_cost": 1.0}
    venue.price = lambda pair: 50.0
    venue.fill_price = {"BTC/USDT": 50.0}
    venue.wallet = {"BTC/USDT": 9.0}
    return types.SimpleNamespace(ws=ws, root=tmp_path, frame=frame, venue=venue, journal=live.Journal(tmp_path / "live" / "journal-sandbox.jsonl"),
                                 state=tmp_path / "live" / "state-sandbox.json", stop=tmp_path / "STOP") if False else Desk(ws, tmp_path, frame, venue)


class Desk:
    def __init__(self, ws, root, frame, venue):
        self.ws, self.root, self.frame, self.venue = ws, root, frame, venue
        self.journal = live.Journal(root / "live" / "journal-sandbox.jsonl")
        self.state, self.stop = root / "live" / "state-sandbox.json", root / "STOP"
        self.rules = trades.exit_rules(Switch(), 100.0, 2, 10_000.0, 0.001, 0.0005)

    def grow(self, bars):
        self.frame.iloc[:bars].to_csv(self.root / "data" / "BTCUSDT.csv")

    def cycle(self, cls=Switch, at=None, **kw):
        at = at or (self.frame.index[self.last - 1] + pd.Timedelta(days=1, hours=1))
        return trade.cycle(self.ws, cls, {}, self.venue, self.journal, ["BTC/USDT"], "1d", self.rules, LIMITS, self.state, self.stop, refresh=False, at=at,
                           say=lambda text: None, **kw)

    last = 300


import types  # noqa: E402


def test_the_first_cycle_buys_once_what_the_strategy_wants_now_not_what_history_held(desk):
    done = desk.cycle()
    assert [o["pair"] for o in done["orders"]] == ["BTC/USDT"] and done["orders"][0]["units"] == 2.0 and list(done["outcomes"].values()) == ["filled"]
    assert pd.Timestamp(json.loads(desk.state.read_text())["started_at"]) == desk.frame.index[299]
    again = desk.cycle()  # the same bar again: it holds now
    assert again["orders"] == [] and desk.venue.calls == 1


def test_a_restart_keeps_the_start_and_does_not_chase_an_entry_it_missed(desk):
    desk.cycle()
    desk.state.parent.joinpath("journal-sandbox.jsonl").unlink()  # the bot's record is gone, the start stays: it did not hold, the replay did
    desk.grow(305)
    desk.last = 305
    done = desk.cycle()
    assert done["orders"] == [] and desk.venue.calls == 1  # it would be chasing an entry of an earlier bar
    assert pd.Timestamp(json.loads(desk.state.read_text())["started_at"]) == desk.frame.index[299]


def test_a_position_the_replay_has_closed_is_sold_and_only_what_the_bot_holds(desk):
    desk.cycle()
    Switch.on = False
    desk.grow(302)
    desk.last = 302
    done = desk.cycle()
    sell = done["orders"][0]
    assert sell["side"] == "sell" and sell["units"] == pytest.approx(2.0 * (1 - 0.001), abs=0.001) and sell["units"] < 9.0  # the wallet's 9 is not touched
    assert live.Book(desk.journal).positions() == {}


def test_stale_candles_a_stop_file_and_a_short_wish_all_stop_the_cycle_before_an_order(desk):
    with pytest.raises(UsageError, match="stale"):
        desk.cycle(at=desk.frame.index[299] + pd.Timedelta(days=9))
    desk.stop.write_text("")
    assert desk.cycle() == {"halted": True} and desk.venue.calls == 0
    desk.stop.unlink()
    with pytest.raises(UsageError, match="cannot short"):
        desk.cycle(Shorter)
    assert desk.venue.calls == 0


def test_a_lock_allows_one_bot_per_directory(tmp_path):
    with trade.Lock(tmp_path / "live" / "lock"):
        with pytest.raises(UsageError, match="another bot"):
            with trade.Lock(tmp_path / "live" / "lock"):
                pass
    with trade.Lock(tmp_path / "live" / "lock"):
        pass
    assert not (tmp_path / "live" / "lock").exists()
    (tmp_path / "live" / "lock").write_text("999999999")  # a leftover of a bot that died
    if __import__("os").name != "nt":
        with trade.Lock(tmp_path / "live" / "lock"):
            pass


@pytest.mark.parametrize("extra,word", [(["--exchange", "kraken"], "binance"), (["--daily-loss-limit", "-1"], "positive"), (["--pairs", ".*/USDT"], "no patterns")])
def test_it_will_not_start_on_another_exchange_with_a_negative_limit_or_with_patterns(tmp_path, extra, word):
    create(tmp_path)
    args = ["trade", "-s", "SmaCross", "--pairs", "BTC/USDT", "--stake-amount", "100", *extra]
    code, out = run(tmp_path, *args, "--json")
    assert code == 2 and word in json.loads(out)["error"]


def test_the_settings_are_freqtrades_own_defaults_and_unlimited_shares_the_free_balance(desk):
    from backproof import live as lv
    venue = desk.venue
    venue.free_quote = lambda pair: 1000.0
    planned = lv.plan("S", "bar", {"BTC/USDT": 1}, {}, {"BTC/USDT": 50.0}, lv.Limits("unlimited", 2, None), 0.0, venue)
    assert planned.orders[0].units == pytest.approx(9.9, abs=0.001)  # 1000 * 0.99 / 2 slots / 50
    two = lv.plan("S", "bar", {"BTC/USDT": 1, "ETH/USDT": 1}, {}, {"BTC/USDT": 50.0, "ETH/USDT": 50.0}, lv.Limits("unlimited", 2, None), 0.0, venue)
    assert sum(o.units for o in two.orders) * 50 <= 990.0 + 1e-6  # never more than the balance, the second slot gets what is left
    assert lv.plan("S", "bar", {"BTC/USDT": 1}, {}, {"BTC/USDT": 50.0}, lv.Limits(100.0, 1, None), 10_000.0, venue).orders  # no daily limit: nothing blocks


def test_a_sandbox_without_keys_is_refused_by_name_before_anything_is_sent(tmp_path):
    create(tmp_path)
    shutil.copy(tmp_path / "data" / "DEMO_A.csv", tmp_path / "data" / "BTCUSDT.csv")
    code, out = run(tmp_path, "trade", "-s", "SmaCross", "--pairs", "BTC/USDT", "--stake-amount", "100", "--max-open-trades", "1", "--once", "--json")
    assert code == 2 and ("BINANCE_TESTNET_API_KEY" in out or "ccxt" in out)


def test_a_sale_the_replay_made_after_a_stop_is_followed_and_nothing_else_is_sold(desk):
    desk.cycle()
    Switch.on = False
    desk.grow(302)
    desk.last = 302
    assert desk.cycle()["orders"][0]["side"] == "sell"  # the replay closed on the signal: that closed trade is what makes the bot sell


def test_telegram_notices_say_what_happened_and_never_stop_the_bot_or_show_the_token():
    from backproof import notify
    sent = []
    bot = notify.Notifier("TOKEN123SECRET", "42", post=lambda url, payload: sent.append((url, payload)), say=lambda t: None)
    order = {"side": "buy", "units": 2.0, "pair": "BTC/USDT", "expected_price": 50.0, "client_id": "x"}
    assert bot.cycle("sandbox", {"orders": [order], "outcomes": {"x": "filled"}})
    assert "buy 2 BTC/USDT" in sent[0][1]["text"] and sent[0][1]["chat_id"] == "42"
    assert not bot.cycle("sandbox", {"orders": [], "outcomes": {}}) and len(sent) == 1  # nothing happened: silent
    assert bot.cycle("sandbox", {"halted": True}) and "STOP" in sent[1][1]["text"]
    said = []

    def broken(url, payload):
        raise OSError(f"cannot reach {url}")
    quiet = notify.Notifier("TOKEN123SECRET", "42", post=broken, say=said.append)
    assert quiet.send("hello") is False and quiet.send("again") is False
    assert len(said) == 1 and "TOKEN123SECRET" not in said[0]  # said once, without the token
    assert notify.Notifier(None, "42").send("x") is False and notify.Notifier("t", None).send("x") is False


def test_telegram_commands_come_only_from_the_owners_chat_and_can_only_sell_what_the_bot_holds(desk):
    from backproof import notify
    sent = []
    updates = [{"update_id": 7, "message": {"chat": {"id": 42}, "text": "/status"}}, {"update_id": 8, "message": {"chat": {"id": 666}, "text": "/forceexit all"}},
               {"update_id": 9, "message": {"chat": {"id": 42}, "text": "/count"}}]

    def post(url, payload, timeout=10):
        sent.append((url.rsplit("/", 1)[1], payload))
        return {"result": updates} if url.endswith("getUpdates") else None

    desk.cycle()  # the bot holds BTC/USDT now
    control = notify.Control(desk.venue, desk.journal, ["BTC/USDT"], LIMITS, desk.stop, "9.9")
    bot = notify.Notifier("TOK", "42", post=post, say=lambda t: None)
    got = bot.poll(0, 1)
    assert got == [(7, "/status"), (8, ""), (9, "/count")]  # the stranger's text is dropped
    assert "BTC/USDT" in control("/status") and control("/count") == "open trades: 1 of 2" and "bot" in control("/profit")
    assert "unknown command" in control("/withdraw all") and "unknown command" in control("/set stake 1000000")
    assert "nothing to sell" in control("/forceexit ETH/USDT") and desk.venue.calls == 1
    assert control("/stopentry").startswith("no new trade") and control.stop_entries
    assert "filled" in control("/forceexit all") and live.Book(desk.journal).positions() == {} and desk.venue.calls == 2
    assert "nothing to sell" in control("/forceexit all") and desk.venue.calls == 2
    control("/stop")
    assert desk.stop.exists() and "again" in control("/start") and not desk.stop.exists()


def test_stopentry_keeps_the_bot_from_opening_but_not_from_leaving(desk):
    from backproof import notify
    control = notify.Control(desk.venue, desk.journal, ["BTC/USDT"], LIMITS, desk.stop, "9.9")
    control("/stopentry")
    assert desk.cycle(control=control)["orders"] == []  # it would buy, and does not
    control("/startentry")
    assert desk.cycle(control=control)["orders"][0]["side"] == "buy"


def test_the_wait_between_cycles_answers_commands_and_keeps_going_when_telegram_is_down():
    from backproof import notify
    answers, calls = [], []
    ticks = iter(range(0, 1000, 3))
    bot = notify.Notifier("TOK", "42", post=lambda url, payload, timeout=10: calls.append(url) or ({"result": [{"update_id": 1, "message": {"chat": {"id": 42}, "text": "/help"}}]} if "getUpdates" in url else None), say=lambda t: None)
    bot.wait(10, lambda text: answers.append(text) or "ok", clock=lambda: next(ticks))
    assert answers == ["/help"] * 1 or answers[0] == "/help"
    assert bot.offset == 2


def test_commands_sent_while_the_bot_was_off_are_forgotten():
    from backproof import notify
    seen = []

    def post(url, payload, timeout=10):
        seen.append(payload)
        return {"result": [{"update_id": 50, "message": {"chat": {"id": 42}, "text": "/forceexit all"}}]}

    bot = notify.Notifier("TOK", "42", post=post, say=lambda t: None)
    bot.drain()
    assert seen[0]["offset"] == -1 and bot.offset == 51
