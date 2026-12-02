"""The order logic against a fake exchange that fails on purpose: no signal may ever produce two orders, and the bot sells only what it bought."""
import math
import os

import pytest

from backproof import live
from backproof.live import Book, Limits, Rejected, Timeout
from backproof.workspace import UsageError

LIMITS = Limits(stake=100.0, max_open=2, daily_loss=50.0)
PRICE = {"A/B": 10.0, "C/D": 20.0, "E/F": 5.0}


class FakeVenue(live.Venue):
    """A spot exchange: market orders fill at `fill_price`; a fee in the coin bought (like Binance without BNB); the wallet holds coins the bot never bought."""

    name = "fake"
    spot = True

    def __init__(self, fail=(), fill_price=None, fee=0.001, minimum=(0.01, 5.0)):
        self.orders, self.fail, self.calls, self.fee = {}, list(fail), 0, fee
        self.fill_price, self.minimum = dict(fill_price or PRICE), minimum
        self.wallet = {"A/B": 7.0}  # bought by its owner long before: not the bot's

    def find(self, pair, client_id):
        return self.orders.get((pair, client_id))

    def open_orders(self):
        return []

    def price(self, pair):
        return PRICE[pair]

    def rules(self, pair):
        return {"step": 0.001, "min_units": self.minimum[0], "min_cost": self.minimum[1]}

    def free_quote(self, pair):
        return 1000.0

    def round_units(self, pair, units):
        return math.floor(units * 1000 + 1e-9) / 1000

    def place(self, order):
        self.calls += 1
        step = self.fail.pop(0) if self.fail else None
        if step == "reject":
            raise Rejected("insufficient balance")
        if step == "lost":
            raise Timeout()
        if (order.pair, order.client_id) in self.orders:
            raise Rejected("duplicate client order id")
        price = self.fill_price[order.pair]
        filled = order.units / 2 if step == "partial" else order.units
        fee_base = filled * self.fee if order.side == "buy" else 0.0
        self.orders[(order.pair, order.client_id)] = {"status": "filled", "filled": filled, "average": price, "fee_base": fee_base,
                                                      "fee_quote": filled * price * self.fee if order.side == "sell" else 0.0}
        if step == "slow":
            raise Timeout()


def journal(tmp_path):
    return live.Journal(tmp_path / "live" / "journal.jsonl")


def make_plan(wanted, held=None, limits=LIMITS, lost=0.0, venue=None, bar="b"):
    return live.plan("S", bar, wanted, held or {}, PRICE, limits, lost, venue or FakeVenue())


def test_the_same_decision_always_has_the_same_id():
    a = live.client_id("S", "A/B", "2024-01-01 10:00", "enter")
    assert a == live.client_id("S", "A/B", "2024-01-01 10:00", "enter") and a != live.client_id("S", "A/B", "2024-01-01 11:00", "enter")
    assert a != live.client_id("S", "A/B", "2024-01-01 10:00", "exit") and a.startswith("bp") and len(a) <= 36


@pytest.mark.parametrize("limits", [None, Limits(None, 2, 50), Limits(0, 2, 50), Limits(100, 0, 50), Limits(100, 2, 0), Limits(-1, 2, 50)])
def test_nothing_is_planned_without_a_stake_and_slots_or_with_nonsense_numbers(limits):
    with pytest.raises(UsageError):
        make_plan({"A/B": 1}, limits=limits)


def test_the_loss_of_the_day_cannot_be_left_out():
    with pytest.raises(TypeError):
        live.plan("S", "b", {"A/B": 1}, {}, PRICE, LIMITS, venue=FakeVenue())  # no default: leaving it out would switch the limit off silently
    with pytest.raises(UsageError):
        make_plan({"A/B": 1}, lost=None)


def test_entries_respect_the_slots_and_the_daily_loss_and_exits_never_wait():
    planned = make_plan({"A/B": 1, "C/D": 1, "E/F": 1})
    assert [o.pair for o in planned.orders] == ["A/B", "C/D"] and planned.skipped == [("E/F", "no free slot")]
    assert planned.orders[0].units == pytest.approx(10.0) and not any(o.reduce_only for o in planned.orders)
    assert make_plan({"A/B": 1}, lost=50.0).skipped == [("A/B", "daily loss limit reached")]
    leave = make_plan({"A/B": 0, "C/D": 1}, held={"A/B": 9.5}, lost=99.0)
    assert [(o.pair, o.side, o.reduce_only, o.units) for o in leave.orders] == [("A/B", "sell", True, 9.5)]
    assert make_plan({"A/B": 1}, held={"A/B": 10.0}).orders == []  # already holding what is wanted


def test_a_spot_venue_never_shorts_and_never_sells_more_than_the_bot_holds():
    with pytest.raises(UsageError, match="cannot short"):
        make_plan({"A/B": -1})
    sell = make_plan({"A/B": 0}, held={"A/B": 3.0}).orders[0]  # the wallet has 7, the bot bought 3
    assert sell.units == 3.0
    assert make_plan({"A/B": 0}, held={}).orders == []  # nothing bought by the bot: nothing to sell, whatever the wallet holds


def test_sizes_are_rounded_down_never_past_the_stake_and_tiny_ones_are_skipped():
    planned = live.plan("S", "b", {"A/B": 1}, {}, {"A/B": 3.0}, LIMITS, 0.0, FakeVenue())
    assert planned.orders[0].units == 33.333 and planned.orders[0].units * 3.0 <= 100.0
    small = live.plan("S", "b", {"A/B": 1}, {}, PRICE, LIMITS, 0.0, FakeVenue(minimum=(50.0, 5.0)))
    assert small.orders == [] and "below the exchange's minimum" in small.skipped[0][1]
    cost = live.plan("S", "b", {"A/B": 1}, {}, PRICE, LIMITS, 0.0, FakeVenue(minimum=(0.01, 500.0)))
    assert cost.orders == []


def test_an_order_whose_answer_is_lost_is_not_sent_a_second_time_and_is_recorded_as_filled(tmp_path):
    venue, book = FakeVenue(fail=["slow"]), journal(tmp_path)
    orders = make_plan({"A/B": 1}).orders
    assert live.execute(venue, orders, book) == {orders[0].client_id: "filled"}  # the exchange had it; the answer was lost
    assert live.execute(venue, orders, book) == {orders[0].client_id: "already_there"} and venue.calls == 1
    assert Book(book).positions() == {"A/B": pytest.approx(10.0 * (1 - 0.001))}  # a fee paid in the coin bought is not held


def test_an_order_that_never_arrived_stays_unknown_and_is_asked_about_before_anything_else(tmp_path):
    venue, book = FakeVenue(fail=["lost"]), journal(tmp_path)
    orders = make_plan({"A/B": 1}).orders
    assert live.execute(venue, orders, book)[orders[0].client_id] == "unknown" and venue.calls == 1 and not Book(book).positions()
    assert live.execute(venue, orders, book)[orders[0].client_id] == "unknown" and venue.calls == 1  # asked first, still not resent blindly


def test_a_rejection_is_reported_and_one_bad_order_does_not_block_the_others(tmp_path):
    venue, book = FakeVenue(fail=["reject"]), journal(tmp_path)
    done = live.execute(venue, make_plan({"A/B": 1, "C/D": 1}).orders, book)
    assert list(done.values()) == ["rejected", "filled"] and set(Book(book).positions()) == {"C/D"}


def test_a_partial_fill_is_what_the_bot_holds_and_what_it_later_sells(tmp_path):
    venue, book = FakeVenue(fail=["partial"]), journal(tmp_path)
    buy = make_plan({"A/B": 1}, bar="1").orders
    live.execute(venue, buy, book)
    held = Book(book).positions()
    assert held["A/B"] == pytest.approx(5.0 * (1 - 0.001))
    sell = make_plan({"A/B": 0}, held=held, bar="2").orders
    assert sell[0].units == pytest.approx(round(held["A/B"], 3), abs=0.001) and sell[0].units <= held["A/B"]


def test_after_a_crash_the_exchange_and_the_journal_stop_a_double_order(tmp_path):
    venue, book = FakeVenue(), journal(tmp_path)
    orders = make_plan({"A/B": 1}).orders
    venue.place(orders[0])  # sent, then the program died before writing anything down
    assert live.execute(venue, orders, book) == {orders[0].client_id: "already_there"} and venue.calls == 1
    assert Book(book).positions()  # and its fill was recorded now


def test_the_kill_switch_stops_every_order_before_it_is_sent(tmp_path):
    venue, book, stop = FakeVenue(), journal(tmp_path), tmp_path / "STOP"
    orders = make_plan({"A/B": 1, "C/D": 1}).orders
    stop.write_text("")
    assert set(live.execute(venue, orders, book, stop).values()) == {"halted"} and venue.calls == 0
    os.unlink(stop)
    assert set(live.execute(venue, orders, book, stop).values()) == {"filled"}


def test_a_fill_far_from_the_expected_price_stops_the_rest_of_the_cycle(tmp_path):
    venue, book = FakeVenue(fill_price={**PRICE, "A/B": 12.0}), journal(tmp_path)  # 20% away
    done = live.execute(venue, make_plan({"A/B": 1, "C/D": 1}).orders, book, max_slippage=0.01)
    assert list(done.values()) == ["filled", "halted"] and any(r.get("outcome") == "slippage_alert" for r in book.rows())


def test_a_losing_trade_blocks_the_next_entry_through_the_journal(tmp_path):
    venue, book = FakeVenue(), journal(tmp_path)
    live.execute(venue, make_plan({"A/B": 1}, bar="1").orders, book)
    held = Book(book).positions()
    venue.fill_price["A/B"] = 4.0  # sold at 4 after buying at 10: a loss near 60
    live.execute(venue, make_plan({"A/B": 0}, held=held, bar="2").orders, book)
    lost = Book(book).lost_today()
    assert lost > 50
    assert make_plan({"A/B": 1}, held=Book(book).positions(), lost=lost, bar="3").skipped == [("A/B", "daily loss limit reached")]
    assert Book(book).positions() == {}


def test_differences_between_the_plan_and_the_bot_s_book_are_shown_not_corrected():
    assert live.reconcile({"A/B": 1}, {"A/B": 5.0}) == {}
    assert live.reconcile({"A/B": 1}, {}) == {"A/B": {"intended": 1, "held": 0.0}}
    assert live.reconcile({}, {"X/Y": 3.0}) == {"X/Y": {"intended": 0, "held": 3.0}}
