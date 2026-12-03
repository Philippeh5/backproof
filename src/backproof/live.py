"""The order logic of live trading, against any exchange that offers the `Venue` interface.

Rules it enforces (docs/live-trading.md): every limit is required, an order is never sent twice, what the bot holds is what *its own fills*
say (never the wallet: a balance that was there before is not the bot's), a short is refused on a venue that cannot short, sizes are
rounded down to what the exchange accepts, a fill far from the expected price stops the cycle, and a kill-switch file stops everything.
"""
import hashlib
import json
import os
from collections import namedtuple
from datetime import datetime, timezone
from pathlib import Path

from backproof.errors import UsageError

Order = namedtuple("Order", "client_id pair side units reduce_only expected_price kind price wait limit", defaults=("market", None, 0.0, None))
Limits = namedtuple("Limits", "stake max_open daily_loss")
Plan = namedtuple("Plan", "orders skipped")


class Timeout(Exception):
    """The request may or may not have reached the exchange."""


class Rejected(Exception):
    """The exchange refused the order."""


class Venue:
    """What the order logic needs from an exchange. `spot` venues cannot sell what they do not hold."""

    name = ""
    spot = True

    def find(self, pair, client_id):
        """The order known by this id on this pair: {'status', 'filled', 'average', 'fee_base', 'fee_quote'}; None if the exchange never saw it."""
        raise NotImplementedError

    def place(self, order):
        """Send the order: market, limit (`order.price`) or stop (`order.kind == "stop"`: `order.price` is the trigger, `order.limit` the limit price). Raises Timeout (outcome unknown) or Rejected."""
        raise NotImplementedError

    def cancel(self, pair, client_id):
        """Cancel an open order. Not an error if it is already closed."""
        raise NotImplementedError

    def quote(self, pair):
        """{'bid', 'ask', 'last'}."""
        raise NotImplementedError

    def round_price(self, pair, price):
        raise NotImplementedError

    def open_orders(self):
        raise NotImplementedError

    def price(self, pair):
        raise NotImplementedError

    def rules(self, pair):
        """{'step': smallest size step or None, 'min_units': , 'min_cost': } of a pair."""
        raise NotImplementedError

    def free_quote(self, pair):
        """The free balance of the quote currency of `pair` (needed only for a stake of "unlimited")."""
        raise NotImplementedError

    def round_units(self, pair, units):
        """Down to what the exchange accepts, never up."""
        raise NotImplementedError


def client_id(strategy, pair, bar, action):
    """Always the same id for the same decision: strategy, pair, the bar it was decided on, and the action."""
    digest = hashlib.sha256(f"{strategy}|{pair}|{bar}|{action}".encode()).hexdigest()[:20]
    return f"bp{digest}"


def check_limits(limits):
    """The stake is an amount or "unlimited" (the free balance shared between the free slots, as in Freqtrade); the daily loss limit is optional."""
    if limits is None or limits.stake is None or limits.max_open is None:
        raise UsageError("a stake amount and a maximum number of open trades are needed")
    if not ((limits.stake == "unlimited" or limits.stake > 0) and limits.max_open >= 1 and (limits.daily_loss is None or limits.daily_loss > 0)):
        raise UsageError("the stake, the number of open trades and the daily loss limit (if any) must be positive")


def _when(text):
    """A journal time as an aware UTC datetime (a time written without a zone is UTC)."""
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def now_utc():
    return datetime.now(timezone.utc)


class Journal:
    """Every order and its outcome, appended before the next step."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(exist_ok=True, parents=True)

    def add(self, **entry):
        entry.setdefault("at", now_utc().isoformat(timespec="seconds"))
        torn = self.path.is_file() and self.path.stat().st_size > 0 and not self.path.read_bytes().endswith(b"\n")  # a crash in the middle of a line
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(("\n" if torn else "") + json.dumps(entry, default=str) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def rows(self):
        if not self.path.is_file():
            return []
        out = []
        for line in self.path.read_text("utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out

    def seen(self):
        return {r["client_id"]: r for r in self.rows() if "client_id" in r and r.get("outcome") != "fill"}


class Book:
    """What the bot holds and has lost, from its own fills in the journal. The wallet is never read: a coin that was there before the bot
    started is not the bot's to sell."""

    def __init__(self, journal):
        self.journal = journal

    def _walk(self):
        units, cost, realised = {}, {}, []
        for r in self.journal.rows():
            if r.get("outcome") != "fill":
                continue
            pair, size, price, fee = r["pair"], float(r["units"]), float(r["price"]), float(r.get("fee_quote", 0.0))
            if r["side"] == "buy":
                units[pair] = units.get(pair, 0.0) + size
                cost[pair] = cost.get(pair, 0.0) + size * price + fee
            else:
                have = units.get(pair, 0.0)
                sold = min(size, have)
                average = cost.get(pair, 0.0) / have if have > 0 else price
                realised.append((r["at"], sold * price - fee - sold * average))
                units[pair] = have - sold
                cost[pair] = cost.get(pair, 0.0) - sold * average
        return units, realised, cost

    def trades(self, is_dust=None):
        """(closed, open): the bot's trades from its own fills. A trade opens with a buy and closes when what it bought is sold (`is_dust(pair, units)`: what is left is too small to sell).
        Closed: dicts with pair, opened, closed, units, cost, proceeds, profit, ratio, minutes. Open: pair, opened, units, cost."""
        closed, open_ = [], {}
        for r in self.journal.rows():
            if r.get("outcome") != "fill":
                continue
            pair, size, price, fee = r["pair"], float(r["units"]), float(r["price"]), float(r.get("fee_quote", 0.0))
            if r["side"] == "buy":
                t = open_.setdefault(pair, {"pair": pair, "opened": r["at"], "bought": 0.0, "units": 0.0, "cost": 0.0, "proceeds": 0.0})
                t["bought"] += size
                t["units"] += size
                t["cost"] += size * price + fee
            elif pair in open_:
                t = open_[pair]
                sold = min(size, t["units"])
                t["units"] -= sold
                t["proceeds"] += sold * price - fee
                if t["units"] <= 1e-9 * t["bought"] or (is_dust is not None and is_dust(pair, t["units"])):
                    profit = t["proceeds"] - t["cost"]
                    minutes = int((_when(r["at"]) - _when(t["opened"])).total_seconds() // 60)
                    closed.append({"pair": pair, "opened": t["opened"], "closed": r["at"], "units": t["bought"], "cost": t["cost"], "proceeds": t["proceeds"],
                                   "profit": profit, "ratio": profit / t["cost"] if t["cost"] else 0.0, "minutes": minutes})
                    del open_[pair]
        return closed, [{"pair": p, "opened": t["opened"], "units": t["units"], "cost": t["cost"] * (t["units"] / t["bought"] if t["bought"] else 1.0)} for p, t in open_.items()]

    def average_cost(self, pair):
        """What the units held cost on average, fees included (the price paid per unit)."""
        units, _, cost = self._walk()
        return cost.get(pair, 0.0) / units[pair] if units.get(pair, 0.0) > 1e-12 else None

    def positions(self):
        return {p: u for p, u in self._walk()[0].items() if u > 1e-12}

    def lost_today(self, day=None):
        """Money lost today (a positive number) by the trades the bot closed, after gains."""
        day = day or now_utc().date().isoformat()
        total = sum(p for at, p in self._walk()[1] if at[:10] == day)
        return max(-total, 0.0)


def round_down(venue, pair, units):
    return float(venue.round_units(pair, units))


def venue_quote(pair):
    return pair.split("/")[-1].split(":")[0]


def plan(strategy, bar, wanted, held, price, limits, lost_today, venue, blocked=()):
    """Orders to send now, and what was left out and why. `wanted`: {pair: -1, 0 or 1} decided at the last close; `held`: {pair: units the
    bot holds}; `price`: {pair: last price}. `lost_today` is required: without it the daily loss limit would be silently off.
    Entries stop when the limits say so; exits do not depend on them."""
    check_limits(limits)
    if lost_today is None:
        raise UsageError("the loss of the day must be given")
    spent = {}
    orders, skipped, open_count = [], [], sum(1 for u in held.values() if u > 1e-12)
    if venue.spot and any(side < 0 for side in wanted.values()):
        raise UsageError("the strategy wants a short on " + ", ".join(p for p, s in wanted.items() if s < 0)
                         + ": a spot market cannot short, and the bot never sells what it did not buy")
    for pair, side in wanted.items():
        units = held.get(pair, 0.0)
        if pair in blocked:
            skipped.append((pair, "an earlier order on this pair has an unknown outcome"))
            continue
        if units > 1e-12 and side <= 0:  # leaving is always allowed, and only what the bot bought is sold
            orders.append(Order(client_id(strategy, pair, bar, "exit"), pair, "sell", round_down(venue, pair, units), True, price[pair]))
            open_count -= 1
    for pair, side in wanted.items():
        if side <= 0 or held.get(pair, 0.0) > 1e-12 or pair in blocked:
            continue
        if open_count >= limits.max_open:
            skipped.append((pair, "no free slot"))
            continue
        if limits.daily_loss is not None and lost_today >= limits.daily_loss:
            skipped.append((pair, "daily loss limit reached"))
            continue
        if limits.stake == "unlimited":  # the free balance (99%) shared by the slots still free, the spending of this cycle already taken off
            stake = (venue.free_quote(pair) * 0.99 - spent.get(venue_quote(pair), 0.0)) / max(limits.max_open - open_count, 1)
        else:
            stake = limits.stake
        units = round_down(venue, pair, stake / price[pair])
        rules = venue.rules(pair)
        if units <= 0 or units < (rules.get("min_units") or 0) or units * price[pair] < (rules.get("min_cost") or 0):
            skipped.append((pair, f"the stake buys {units} units, below the exchange's minimum"))
            continue
        if units * price[pair] > stake * (1 + 1e-9):
            skipped.append((pair, "rounding would exceed the stake"))
            continue
        orders.append(Order(client_id(strategy, pair, bar, "enter"), pair, "buy", units, False, price[pair]))
        spent[venue_quote(pair)] = spent.get(venue_quote(pair), 0.0) + units * price[pair]
        open_count += 1
    return Plan(orders, skipped)


def execute(venue, orders, journal, stop_file=None, max_slippage=None, sleep=None, clock=None, poll=5.0):
    """Send each order once. Returns {client_id: outcome}: filled, sent, already_there, rejected, unknown (to be checked later), halted.
    A fill more than `max_slippage` (a fraction) away from the expected price halts the rest of the cycle."""
    out, known, halted = {}, journal.seen(), False  # (a slippage above the limit stops the rest of the cycle, exits included)
    for order in orders:
        if halted or (stop_file is not None and Path(stop_file).exists()):
            out[order.client_id] = "halted"
            journal.add(client_id=order.client_id, pair=order.pair, outcome="halted", why="kill switch or a fill far from the expected price")
            continue
        previous = known.get(order.client_id)
        if previous and previous.get("outcome") in ("sent", "filled", "already_there"):
            out[order.client_id] = "already_there"
            continue
        if previous and previous.get("outcome") == "unknown":
            out[order.client_id] = _settle(venue, order, journal, "checked again")
            continue
        try:
            found = venue.find(order.pair, order.client_id)  # maybe a previous run sent it and died before writing the answer down
        except (Timeout, Rejected):
            out[order.client_id] = "unknown"
            journal.add(client_id=order.client_id, pair=order.pair, side=order.side, units=order.units, expected=order.expected_price, outcome="unknown", why="the exchange could not be asked: nothing was sent")
            continue
        if found is not None:
            out[order.client_id] = "already_there"
            journal.add(client_id=order.client_id, pair=order.pair, outcome="already_there", status=found.get("status"))
            _record_fill(order, found, journal)
            continue
        journal.add(client_id=order.client_id, pair=order.pair, side=order.side, units=order.units, expected=order.expected_price, outcome="about_to_send")
        try:
            venue.place(order)
        except Rejected as e:
            out[order.client_id] = "rejected"
            journal.add(client_id=order.client_id, pair=order.pair, outcome="rejected", why=str(e)[:200])
            continue
        except Timeout:
            out[order.client_id] = _settle(venue, order, journal, "checked after a timeout")
            continue
        out[order.client_id] = _await(venue, order, journal, stop_file, sleep, clock, poll) if order.kind == "limit" and order.wait > 0 else _settle(venue, order, journal, "sent")
        fill = [r for r in journal.rows() if r.get("client_id") == order.client_id and r.get("outcome") == "fill"]
        if fill and max_slippage is not None and abs(float(fill[-1]["price"]) / order.expected_price - 1) > max_slippage:
            halted = True
            journal.add(client_id=order.client_id, pair=order.pair, outcome="slippage_alert", expected=order.expected_price, price=fill[-1]["price"])
    return out


def _await(venue, order, journal, stop_file, sleep, clock, poll):
    """A limit order: ask until it is filled, or until `order.wait` seconds (or a STOP file); then cancel what is left and keep what was filled."""
    import time
    sleep, clock = sleep or time.sleep, clock or time.monotonic
    end = clock() + order.wait
    found = None
    while True:
        try:
            found = venue.find(order.pair, order.client_id)
        except (Timeout, Rejected):
            found = None
        if found is not None and found.get("status") in ("closed", "filled", "canceled", "cancelled", "expired", "rejected"):
            break
        if clock() >= end or (stop_file is not None and Path(stop_file).exists()):
            try:
                venue.cancel(order.pair, order.client_id)
            except (Timeout, Rejected):
                pass
            try:
                found = venue.find(order.pair, order.client_id) or found
            except (Timeout, Rejected):
                pass
            break
        sleep(min(poll, max(end - clock(), 0.0)))
    if found is None:
        journal.add(client_id=order.client_id, pair=order.pair, side=order.side, units=order.units, expected=order.expected_price, outcome="unknown", why="a limit order that could not be asked about")
        return "unknown"
    filled = _record_fill(order, found, journal)
    got = float(found.get("filled") or 0.0)
    result = "unfilled" if not filled else ("filled" if got >= order.units * (1 - 1e-9) else "partial")
    journal.add(client_id=order.client_id, pair=order.pair, outcome=result, status=found.get("status"), why=f"limit order, waited up to {order.wait:g}s")
    return result


def _record_fill(order, found, journal):
    filled = float(found.get("filled") or 0.0)
    if filled <= 0:
        return False
    fee_base = float(found.get("fee_base") or 0.0)
    units = filled - fee_base if order.side == "buy" else filled  # a fee paid in the coin bought is not held
    journal.add(client_id=order.client_id, pair=order.pair, outcome="fill", side=order.side, units=units, price=float(found["average"]),
                fee_quote=float(found.get("fee_quote") or 0.0))
    return True


def _settle(venue, order, journal, why):
    """Ask the exchange about an order, write what it says, and never send it again blindly."""
    try:
        found = venue.find(order.pair, order.client_id)
    except (Timeout, Rejected):
        found = None
    if found is None:
        journal.add(client_id=order.client_id, pair=order.pair, side=order.side, units=order.units, expected=order.expected_price, outcome="unknown", why=why)
        return "unknown"
    filled = _record_fill(order, found, journal)
    journal.add(client_id=order.client_id, pair=order.pair, outcome="filled" if filled else "sent", status=found.get("status"), why=why)
    return "filled" if filled else "sent"


def settle_pending(venue, journal, patience=3):
    """Before anything new: ask the exchange about every order whose outcome is not known (a timeout, a crash between writing and sending).
    Returns the pairs that still have one: nothing is sent on them. After `patience` answers of "never heard of it", the order is written off as not sent."""
    last, asks = {}, {}
    for r in journal.rows():
        cid = r.get("client_id")
        if cid is None or r.get("outcome") == "fill":
            continue
        last[cid] = r
        if r.get("outcome") == "unknown":
            asks[cid] = asks.get(cid, 0) + 1
    blocked = set()
    for cid, r in last.items():
        if r.get("outcome") not in ("unknown", "about_to_send") or "side" not in r:
            continue
        order = Order(cid, r["pair"], r["side"], float(r["units"]), r["side"] == "sell", float(r.get("expected") or 0.0))
        if _settle(venue, order, journal, "asked again before the next cycle") != "unknown":
            continue
        if asks.get(cid, 0) + 1 >= patience:
            journal.add(client_id=cid, pair=order.pair, outcome="lost", why=f"the exchange did not know this id after {patience} questions: taken as not sent")
        else:
            blocked.add(order.pair)
    return blocked


def dust(venue, pair, units, price):
    """Too little to sell: below one step, the minimum size or the minimum cost. It does not count as a trade (a coin left by rounding and fees)."""
    rules = venue.rules(pair)
    rounded = round_down(venue, pair, units)
    return rounded <= 0 or rounded < (rules.get("min_units") or 0) or rounded * price < (rules.get("min_cost") or 0)


def reconcile(intended, held):
    """Differences between what the strategy intends to hold and what the bot's own fills say it holds. Nothing is corrected automatically:
    they are returned to be shown to the owner."""
    odd = {}
    for pair in set(intended) | set(held):
        want, have = intended.get(pair, 0), held.get(pair, 0.0)
        if (want == 0) != (abs(have) < 1e-12):
            odd[pair] = {"intended": want, "held": have}
    return odd
