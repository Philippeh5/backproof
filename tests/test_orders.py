"""Limit orders with a timeout, partial fills, and stop orders on the exchange: against a simulated exchange that can leave orders open."""
import pandas as pd
import pytest

from backproof import live, orders
from backproof.live import Order
from backproof.workspace import Workspace, create

from test_live import FakeVenue
from test_trade import LIMITS, Desk, Switch


class LimitVenue(FakeVenue):
    """Limit orders stay open unless `mode` says fill; a stop order stays open until `trigger`."""

    def __init__(self, mode="never"):
        super().__init__()
        self.mode, self.cancelled, self.book = mode, [], {}
        self.rules = lambda pair: {"step": 0.001, "min_units": 0.001, "min_cost": 1.0}
        self.price = lambda pair: 50.0
        self.fill_price = {"BTC/USDT": 50.0}
        self.wallet = {}

    def quote(self, pair):
        return {"bid": 49.9, "ask": 50.1, "last": 50.0}

    def round_price(self, pair, price):
        return round(price, 2)

    def place(self, order):
        if order.kind == "market":
            return super().place(order)
        self.calls += 1
        if (order.pair, order.client_id) in self.book:
            raise live.Rejected("duplicate")
        row = {"status": "open", "filled": 0.0, "average": order.price, "fee_base": 0.0, "fee_quote": 0.0, "kind": order.kind, "units": order.units, "side": order.side,
               "price": order.price, "limit": order.limit}
        if order.kind == "limit" and self.mode in ("fill", "partial"):
            got = order.units if self.mode == "fill" else order.units / 2
            row.update(status="closed" if self.mode == "fill" else "open", filled=got, fee_base=got * 0.001 if order.side == "buy" else 0.0)
        self.book[(order.pair, order.client_id)] = row

    def find(self, pair, client_id):
        return self.book.get((pair, client_id)) or self.orders.get((pair, client_id))

    def cancel(self, pair, client_id):
        self.cancelled.append(client_id)
        row = self.book.get((pair, client_id))
        if row and row["status"] == "open":
            row["status"] = "canceled"

    def trigger(self, client_id):
        for (pair, cid), row in self.book.items():
            if cid == client_id and row["status"] == "open":
                row.update(status="closed", filled=row["units"], average=row["price"], fee_quote=row["units"] * row["price"] * 0.001)


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def limit(side="buy", units=2.0, wait=60.0, cid="bp1", price=49.9):
    return Order(cid, "BTC/USDT", side, units, side == "sell", 50.0, "limit", price, wait)


def test_a_limit_order_that_fills_is_recorded_once(tmp_path):
    venue, journal, clock = LimitVenue("fill"), live.Journal(tmp_path / "j.jsonl"), Clock()
    out = live.execute(venue, [limit()], journal, sleep=clock.sleep, clock=clock)
    assert out == {"bp1": "filled"} and live.Book(journal).positions() == {"BTC/USDT": pytest.approx(2.0 - 0.002)} and venue.cancelled == []


def test_an_unfilled_limit_order_is_cancelled_after_the_timeout_and_leaves_nothing(tmp_path):
    venue, journal, clock = LimitVenue("never"), live.Journal(tmp_path / "j.jsonl"), Clock()
    out = live.execute(venue, [limit(wait=30)], journal, sleep=clock.sleep, clock=clock, poll=10)
    assert out == {"bp1": "unfilled"} and venue.cancelled == ["bp1"] and live.Book(journal).positions() == {} and clock.now >= 30
    again = live.execute(venue, [limit(wait=30)], journal, sleep=clock.sleep, clock=clock)  # the same decision is not sent twice
    assert again == {"bp1": "already_there"} or venue.calls == 1


def test_a_partly_filled_limit_order_keeps_what_was_filled(tmp_path):
    venue, journal, clock = LimitVenue("partial"), live.Journal(tmp_path / "j.jsonl"), Clock()
    out = live.execute(venue, [limit(units=4.0, wait=20)], journal, sleep=clock.sleep, clock=clock, poll=10)
    assert out == {"bp1": "partial"} and venue.cancelled == ["bp1"]
    assert live.Book(journal).positions() == {"BTC/USDT": pytest.approx(2.0 - 0.002)}


def test_a_stop_file_cancels_the_wait(tmp_path):
    venue, journal, clock = LimitVenue("never"), live.Journal(tmp_path / "j.jsonl"), Clock()
    stop = tmp_path / "STOP"
    stop.write_text("")
    out = live.execute(venue, [limit(wait=600)], journal, None, sleep=clock.sleep, clock=clock)  # no stop file given to execute: waits the 600 s
    assert out == {"bp1": "unfilled"} and clock.now >= 600
    venue2, clock2 = LimitVenue("never"), Clock()
    # with a STOP file present before the order, the order is not sent at all
    assert live.execute(venue2, [limit(cid="bp2", wait=600)], live.Journal(tmp_path / "k.jsonl"), stop, sleep=clock2.sleep, clock=clock2) == {"bp2": "halted"} and venue2.calls == 0


def test_pricing_follows_price_side_and_last_balance():
    v = LimitVenue()
    assert orders.limit_price(v, "BTC/USDT", "buy", "same", 0.0) == 49.9 and orders.limit_price(v, "BTC/USDT", "buy", "other", 0.0) == 50.1
    assert orders.limit_price(v, "BTC/USDT", "sell", "same", 0.0) == 50.1 and orders.limit_price(v, "BTC/USDT", "sell", "other", 0.0) == 49.9
    assert orders.limit_price(v, "BTC/USDT", "buy", "bid", 0.5) == 49.95


def test_the_style_is_read_from_the_strategy_and_wrong_values_are_refused():
    class S:
        order_types = {"entry": "limit", "exit": "market", "stoploss_on_exchange": True}
        unfilledtimeout = {"entry": 5, "exit": 7, "unit": "seconds"}
        entry_pricing = {"price_side": "other", "price_last_balance": 0.25}
        stoploss = -0.1
    s = orders.style_of(S())
    assert (s.entry, s.exit, s.entry_wait, s.exit_wait, s.entry_side, s.entry_balance, s.stop_on_exchange) == ("limit", "market", 5.0, 7.0, "other", 0.25, True)
    assert orders.style_of(object()).entry == "market"
    for bad in ({"order_types": {"entry": "iceberg"}}, {"entry_pricing": {"price_side": "middle"}}, {"order_types": {"stoploss_on_exchange": True}, "stoploss": None},
                {"unfilledtimeout": {"unit": "days"}}):
        with pytest.raises(Exception):
            orders.style_of(type("X", (), bad)())


# ---- stop orders on the exchange ----
def test_a_stop_order_fills_on_the_exchange_and_the_bot_learns_it_at_the_next_cycle(tmp_path):
    venue, journal = LimitVenue("fill"), live.Journal(tmp_path / "j.jsonl")
    style = orders.style_of(type("S", (), {"order_types": {"stoploss_on_exchange": True}, "stoploss": -0.1})())
    journal.add(client_id="b", pair="BTC/USDT", outcome="fill", side="buy", units=2.0, price=50.0, fee_quote=0.0)
    cid = orders.place_stop(venue, journal, style, "BTC/USDT", 2.0, 50.0, "bar1")
    row = venue.book[("BTC/USDT", cid)]
    assert row["price"] == 45.0 and row["limit"] == pytest.approx(44.55) and row["kind"] == "stop"
    assert orders.sync_stops(venue, journal) == [] and live.Book(journal).positions() == {"BTC/USDT": 2.0}  # still open: nothing changes
    venue.trigger(cid)
    assert orders.sync_stops(venue, journal) == ["BTC/USDT"] and live.Book(journal).positions() == {}  # sold by the exchange
    assert orders.sync_stops(venue, journal) == [] and not orders.active_stops(journal)  # and written down once


def test_leaving_another_way_cancels_the_stop_first_and_catches_a_race(tmp_path):
    venue, journal = LimitVenue("fill"), live.Journal(tmp_path / "j.jsonl")
    style = orders.style_of(type("S", (), {"order_types": {"stoploss_on_exchange": True}, "stoploss": -0.1})())
    journal.add(client_id="b", pair="BTC/USDT", outcome="fill", side="buy", units=2.0, price=50.0, fee_quote=0.0)
    cid = orders.place_stop(venue, journal, style, "BTC/USDT", 2.0, 50.0, "bar1")
    assert orders.release_stop(venue, journal, "BTC/USDT") is False and venue.cancelled == [cid] and live.Book(journal).positions() == {"BTC/USDT": 2.0}
    cid2 = orders.place_stop(venue, journal, style, "BTC/USDT", 2.0, 50.0, "bar2")
    real_cancel = venue.cancel
    venue.cancel = lambda pair, c: (venue.trigger(c), real_cancel(pair, c))  # the stop fires just as we cancel it
    assert orders.release_stop(venue, journal, "BTC/USDT") is True and live.Book(journal).positions() == {}


def test_a_refused_stop_is_written_down_not_raised(tmp_path):
    venue, journal = LimitVenue("fill"), live.Journal(tmp_path / "j.jsonl")
    style = orders.style_of(type("S", (), {"order_types": {"stoploss_on_exchange": True}, "stoploss": -0.1})())
    venue.place = lambda order: (_ for _ in ()).throw(live.Rejected("the price is too close to the market"))
    assert orders.place_stop(venue, journal, style, "BTC/USDT", 2.0, 50.0, "bar1") is None
    assert any(r.get("outcome") == "stop_failed" for r in journal.rows())


# ---- in the whole cycle ----
class SwitchSox(Switch):
    stoploss = -0.1
    order_types = {"entry": "limit", "exit": "limit", "stoploss_on_exchange": True}
    unfilledtimeout = {"entry": 1, "exit": 1, "unit": "seconds"}


@pytest.fixture()
def box(tmp_path):
    create(tmp_path)
    frame = pd.read_csv(tmp_path / "data" / "DEMO_A.csv", index_col="date", parse_dates=True)
    frame.iloc[:300].to_csv(tmp_path / "data" / "BTCUSDT.csv")
    Switch.on = True
    return Desk(Workspace(tmp_path), tmp_path, frame, LimitVenue("fill"))


def test_a_cycle_enters_with_a_limit_order_places_the_stop_and_leaves_by_cancelling_it(box):
    done = box.cycle(cls=SwitchSox)
    assert done["orders"][0]["kind"] == "limit" and done["orders"][0]["price"] == 49.9 and list(done["outcomes"].values()) == ["filled"]
    stops = orders.active_stops(box.journal)
    assert len(stops) == 1 and list(stops.values())[0]["stop"] == pytest.approx(44.91)  # 10% under what it cost (49.9 plus the fee)
    Switch.on = False
    box.grow(302)
    box.last = 302
    out = box.cycle(cls=SwitchSox)
    assert out["orders"][0]["side"] == "sell" and out["orders"][0]["price"] == 50.1 and not orders.active_stops(box.journal)
    assert len(box.venue.cancelled) == 1 and live.Book(box.journal).positions() == {}


def test_a_stop_that_fired_during_the_bar_is_found_before_anything_is_sold(box):
    box.cycle(cls=SwitchSox)
    cid = next(iter(orders.active_stops(box.journal)))
    box.venue.trigger(cid)
    box.grow(301)
    box.last = 301
    calls = box.venue.calls
    out = box.cycle(cls=SwitchSox)
    assert live.Book(box.journal).positions() == {} and out["orders"] == [] and box.venue.calls == calls  # nothing sold twice
