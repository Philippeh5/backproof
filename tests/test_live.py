"""The order logic against a fake exchange that fails on purpose: no signal may ever produce two orders."""
import os

import pytest

from backproof import live
from backproof.live import Limits, Order, Rejected, Timeout
from backproof.workspace import UsageError

LIMITS = Limits(stake=100.0, max_open=2, daily_loss=50.0)
PRICE = {"A/B": 10.0, "C/D": 20.0, "E/F": 5.0}


class FakeVenue(live.Venue):
    def __init__(self, fail=()):
        self.orders, self.held, self.fail, self.calls = {}, {}, list(fail), 0

    def positions(self):
        return dict(self.held)

    def open_orders(self):
        return []

    def find(self, client_id):
        return self.orders.get(client_id)

    def place(self, order):
        self.calls += 1
        step = self.fail.pop(0) if self.fail else None
        if step == "reject":
            raise Rejected("insufficient balance")
        if step == "lost":  # never arrived: the timeout was real
            raise Timeout()
        if order.client_id in self.orders:
            raise Rejected("duplicate client order id")
        self.orders[order.client_id] = {"status": "filled", "units": order.units}
        self.held[order.pair] = self.held.get(order.pair, 0) + (order.units if order.side == "buy" else -order.units)
        if abs(self.held[order.pair]) < 1e-12:
            del self.held[order.pair]
        if step == "slow":  # it arrived, but the answer did not
            raise Timeout()


def journal(tmp_path):
    return live.Journal(tmp_path / "journal.jsonl")


def test_the_same_decision_always_has_the_same_id():
    a = live.client_id("S", "A/B", "2024-01-01 10:00", "enter")
    assert a == live.client_id("S", "A/B", "2024-01-01 10:00", "enter") and a != live.client_id("S", "A/B", "2024-01-01 11:00", "enter")
    assert a != live.client_id("S", "A/B", "2024-01-01 10:00", "exit") and a.startswith("bp") and len(a) < 30


@pytest.mark.parametrize("limits", [None, Limits(None, 2, 50), Limits("unlimited", 2, 50), Limits(0, 2, 50), Limits(100, 0, 50), Limits(100, 2, None), Limits(-1, 2, 50)])
def test_nothing_is_planned_without_every_limit(limits):
    with pytest.raises(UsageError):
        live.plan("S", "b", {"A/B": 1}, {}, PRICE, limits)


def test_entries_respect_the_number_of_open_trades_and_the_daily_loss_and_exits_never_wait():
    orders = live.plan("S", "b", {"A/B": 1, "C/D": 1, "E/F": 1}, {}, PRICE, LIMITS)
    assert [o.pair for o in orders] == ["A/B", "C/D"] and orders[0].units == pytest.approx(10.0) and all(not o.reduce_only for o in orders)
    assert live.plan("S", "b", {"A/B": 1}, {}, PRICE, LIMITS, lost_today=50.0) == []  # the daily loss limit is reached
    stop = live.plan("S", "b", {"A/B": 0, "C/D": 1}, {"A/B": 10.0}, PRICE, LIMITS, lost_today=99.0)
    assert [(o.pair, o.side, o.reduce_only) for o in stop] == [("A/B", "sell", True)]  # leaving is always allowed
    assert live.plan("S", "b", {"A/B": 1}, {"A/B": 10.0}, PRICE, LIMITS) == []  # already holding what is wanted
    flip = live.plan("S", "b", {"A/B": -1}, {"A/B": 10.0}, PRICE, LIMITS)
    assert [(o.side, o.reduce_only) for o in flip] == [("sell", True), ("sell", False)]


def test_an_order_whose_answer_is_lost_is_not_sent_a_second_time(tmp_path):
    venue, book = FakeVenue(fail=["slow"]), journal(tmp_path)
    orders = live.plan("S", "b", {"A/B": 1}, {}, PRICE, LIMITS)
    assert live.execute(venue, orders, book) == {orders[0].client_id: "sent"}  # the exchange had it; the answer was lost
    assert live.execute(venue, orders, book) == {orders[0].client_id: "already_there"} and venue.calls == 1  # again, e.g. after a restart


def test_an_order_that_never_arrived_stays_unknown_and_is_asked_about_before_anything_else(tmp_path):
    venue, book = FakeVenue(fail=["lost"]), journal(tmp_path)
    orders = live.plan("S", "b", {"A/B": 1}, {}, PRICE, LIMITS)
    assert live.execute(venue, orders, book)[orders[0].client_id] == "unknown" and venue.calls == 1 and not venue.held
    again = live.execute(venue, orders, book)  # asked first, found nothing, and still not resent blindly
    assert again[orders[0].client_id] == "unknown" and venue.calls == 1


def test_a_rejection_is_reported_and_one_bad_order_does_not_block_the_others(tmp_path):
    venue, book = FakeVenue(fail=["reject"]), journal(tmp_path)
    orders = live.plan("S", "b", {"A/B": 1, "C/D": 1}, {}, PRICE, LIMITS)
    done = live.execute(venue, orders, book)
    assert list(done.values()) == ["rejected", "sent"] and set(venue.held) == {"C/D"}


def test_after_a_crash_the_journal_and_the_exchange_stop_a_double_order(tmp_path):
    venue, book = FakeVenue(), journal(tmp_path)
    orders = live.plan("S", "b", {"A/B": 1}, {}, PRICE, LIMITS)
    venue.place(orders[0])  # sent, then the program died before writing anything down
    assert live.execute(venue, orders, book) == {orders[0].client_id: "already_there"} and venue.calls == 1
    rows = [r for r in book.seen().values()]
    assert rows[0]["outcome"] == "already_there"


def test_the_kill_switch_stops_every_order_before_it_is_sent(tmp_path):
    venue, book, stop = FakeVenue(), journal(tmp_path), tmp_path / "STOP"
    orders = live.plan("S", "b", {"A/B": 1, "C/D": 1}, {}, PRICE, LIMITS)
    stop.write_text("")
    assert set(live.execute(venue, orders, book, stop).values()) == {"halted"} and venue.calls == 0 and not venue.held
    os.unlink(stop)
    assert set(live.execute(venue, orders, book, stop).values()) == {"sent"}


def test_a_signal_decided_on_another_bar_is_a_new_order_but_the_same_bar_is_not(tmp_path):
    venue, book = FakeVenue(), journal(tmp_path)
    one = live.plan("S", "bar1", {"A/B": 1}, {}, PRICE, LIMITS)
    live.execute(venue, one, book)
    held = venue.positions()
    assert live.plan("S", "bar2", {"A/B": 1}, held, PRICE, LIMITS) == []  # holding already: nothing to do on the next bar
    exit_order = live.plan("S", "bar3", {"A/B": 0}, held, PRICE, LIMITS)
    live.execute(venue, exit_order, book)
    assert not venue.positions() and venue.calls == 2


def test_differences_between_the_plan_and_the_exchange_are_shown_not_corrected():
    assert live.reconcile({"A/B": 1}, {"A/B": 5.0}) == {}
    assert live.reconcile({"A/B": 1}, {}) == {"A/B": {"intended": 1, "held": 0.0}}
    assert live.reconcile({}, {"X/Y": 3.0}) == {"X/Y": {"intended": 0, "held": 3.0}}  # a position nobody asked for
    assert live.reconcile({"A/B": 1}, {"A/B": -5.0}) != {}
