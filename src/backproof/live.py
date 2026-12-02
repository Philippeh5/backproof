"""The order logic of live trading, against any exchange that offers the `Venue` interface. No real exchange is reachable from here:
the adapter for one is a later, separately reviewed step (docs/live-trading.md)."""
import hashlib
import json
import os
from collections import namedtuple
from pathlib import Path

from backproof.errors import UsageError

Order = namedtuple("Order", "client_id pair side units reduce_only")
Limits = namedtuple("Limits", "stake max_open daily_loss")


class Timeout(Exception):
    """The request may or may not have reached the exchange."""


class Rejected(Exception):
    """The exchange refused the order."""


class Venue:
    """What the order logic needs from an exchange."""

    def positions(self):
        """{pair: signed units held}"""
        raise NotImplementedError

    def open_orders(self):
        """[client ids of orders still working]"""
        raise NotImplementedError

    def find(self, client_id):
        """The state of an order known by its id (a dict with 'status' and 'units'), or None if the exchange never saw it."""
        raise NotImplementedError

    def place(self, order):
        """Send an order. Raises Timeout or Rejected."""
        raise NotImplementedError


def client_id(strategy, pair, bar, action):
    """Always the same id for the same decision: strategy, pair, the bar it was decided on, and the action."""
    digest = hashlib.sha256(f"{strategy}|{pair}|{bar}|{action}".encode()).hexdigest()[:20]
    return f"bp{digest}"


def check_limits(limits):
    if limits is None or limits.stake is None or limits.stake in ("unlimited", 0) or limits.max_open is None or limits.daily_loss is None:
        raise UsageError("a stake amount, a maximum number of open trades and a daily loss limit are all required")
    if not (limits.stake > 0 and limits.max_open >= 1 and limits.daily_loss > 0):
        raise UsageError("the stake, the number of open trades and the daily loss limit must be positive")


class Journal:
    """Every order and its outcome, appended before the next step."""

    def __init__(self, path):
        self.path = Path(path)

    def add(self, **entry):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, default=str) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def seen(self):
        if not self.path.is_file():
            return {}
        out = {}
        for line in self.path.read_text("utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            out[row["client_id"]] = row
        return out


def plan(strategy, bar, wanted, held, price, limits, lost_today=0.0):
    """Orders to send now. `wanted`: {pair: -1, 0 or 1} decided at the last close; `held`: {pair: signed units on the exchange};
    `price`: {pair: last price}. Entries stop when the limits say so; exits never do."""
    check_limits(limits)
    orders, open_count = [], sum(1 for u in held.values() if abs(u) > 0)
    for pair, side in wanted.items():
        units = held.get(pair, 0.0)
        if abs(units) > 0 and (side == 0 or (side > 0) != (units > 0)):
            orders.append(Order(client_id(strategy, pair, bar, "exit"), pair, "sell" if units > 0 else "buy", abs(units), True))
            open_count -= 1
    for pair, side in wanted.items():
        if side == 0 or abs(held.get(pair, 0.0)) > 0 and (side > 0) == (held[pair] > 0):
            continue
        if open_count >= limits.max_open or lost_today >= limits.daily_loss:
            continue
        orders.append(Order(client_id(strategy, pair, bar, "enter"), pair, "buy" if side > 0 else "sell", limits.stake / price[pair], False))
        open_count += 1
    return orders


def execute(venue, orders, journal, stop_file=None):
    """Send each order once. Returns {client_id: outcome}. Outcomes: sent, already_there, rejected, unknown (to be checked later), halted."""
    out, known = {}, journal.seen()
    for order in orders:
        if stop_file is not None and Path(stop_file).exists():
            out[order.client_id] = "halted"
            journal.add(client_id=order.client_id, pair=order.pair, outcome="halted", why="kill switch")
            continue
        if order.client_id in known and known[order.client_id].get("outcome") in ("sent", "already_there", "unknown"):
            out[order.client_id] = "already_there" if known[order.client_id]["outcome"] != "unknown" else _recheck(venue, order, journal)
            continue
        found = venue.find(order.client_id)  # maybe a previous run sent it and died before writing the answer down
        if found is not None:
            out[order.client_id] = "already_there"
            journal.add(client_id=order.client_id, pair=order.pair, outcome="already_there", status=found.get("status"))
            continue
        journal.add(client_id=order.client_id, pair=order.pair, side=order.side, units=order.units, outcome="about_to_send")
        try:
            venue.place(order)
            out[order.client_id] = "sent"
        except Rejected as e:
            out[order.client_id] = "rejected"
            journal.add(client_id=order.client_id, pair=order.pair, outcome="rejected", why=str(e)[:200])
            continue
        except Timeout:
            out[order.client_id] = _recheck(venue, order, journal)
            continue
        journal.add(client_id=order.client_id, pair=order.pair, outcome="sent")
    return out


def _recheck(venue, order, journal):
    """After a timeout: ask the exchange, and never send again blindly."""
    found = venue.find(order.client_id)
    outcome = "sent" if found is not None else "unknown"
    journal.add(client_id=order.client_id, pair=order.pair, outcome=outcome, why="checked after a timeout")
    return outcome


def reconcile(intended, held):
    """Differences between what the strategy intends to hold (signed units, or just the side) and what the exchange holds.
    Nothing here is corrected automatically: they are returned to be shown to the owner."""
    odd = {}
    for pair in set(intended) | set(held):
        want, have = intended.get(pair, 0), held.get(pair, 0.0)
        if (want == 0) != (abs(have) < 1e-12) or (want != 0 and abs(have) >= 1e-12 and (want > 0) != (have > 0)):
            odd[pair] = {"intended": want, "held": have}
    return odd
