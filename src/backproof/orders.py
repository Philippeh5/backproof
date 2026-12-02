"""Order style of live trading, read from the strategy like Freqtrade: `order_types`, `unfilledtimeout`, `entry_pricing`, `exit_pricing`, `stoploss_on_exchange`.

Defaults when the strategy says nothing: market orders (Freqtrade asks you to choose; a market order always fills). With `"entry": "limit"` or `"exit": "limit"` the price comes from
the best bid or ask of the ticker (`price_side`: same, other, bid, ask; `price_last_balance` moves it towards the last price); the order is cancelled after `unfilledtimeout`
(minutes by default: entry 10, exit 30), what was filled is kept, and an unfilled entry is not chased. The depth of the order book is not used.
`stoploss_on_exchange`: after an entry is filled a stop-limit sell order is placed at the stoploss (limit 1% under, `stoploss_on_exchange_limit_ratio`); it is cancelled before any
other exit. It stays at the initial level (no trailing on the exchange). Tested against a simulated exchange only.
"""
from collections import namedtuple

from backproof import live
from backproof.errors import UsageError

Style = namedtuple("Style", "entry exit entry_side exit_side entry_balance exit_balance entry_wait exit_wait stop_on_exchange stop_ratio stoploss")
SIDES = ("same", "other", "bid", "ask")


def style_of(strategy):
    types = getattr(strategy, "order_types", None) or {}
    for key in ("entry", "exit"):
        if types.get(key, "market") not in ("market", "limit"):
            raise UsageError(f"order_types[{key!r}] is market or limit")
    timeout = getattr(strategy, "unfilledtimeout", None) or {}
    unit = timeout.get("unit", "minutes")
    if unit not in ("minutes", "seconds"):
        raise UsageError("unfilledtimeout unit is minutes or seconds")
    scale = 60.0 if unit == "minutes" else 1.0
    entry_p, exit_p = (getattr(strategy, "entry_pricing", None) or {}), (getattr(strategy, "exit_pricing", None) or {})
    for p in (entry_p, exit_p):
        if p.get("price_side", "same") not in SIDES:
            raise UsageError(f"price_side is one of {', '.join(SIDES)}")
        if not 0 <= float(p.get("price_last_balance", 0.0)) <= 1:
            raise UsageError("price_last_balance is from 0 to 1")
    ratio = float(types.get("stoploss_on_exchange_limit_ratio", 0.99))
    if not 0 < ratio < 1:
        raise UsageError("stoploss_on_exchange_limit_ratio is between 0 and 1")
    sox = bool(types.get("stoploss_on_exchange", False))
    if sox and getattr(strategy, "stoploss", None) is None:
        raise UsageError("stoploss_on_exchange needs a stoploss on the strategy")
    return Style(types.get("entry", "market"), types.get("exit", "market"), entry_p.get("price_side", "same"), exit_p.get("price_side", "same"),
                 float(entry_p.get("price_last_balance", 0.0)), float(exit_p.get("price_last_balance", 0.0)),
                 float(timeout.get("entry", 10)) * scale, float(timeout.get("exit", 30)) * scale, sox, ratio, getattr(strategy, "stoploss", None))


def limit_price(venue, pair, side, price_side, balance):
    q = venue.quote(pair)
    bid, ask, last = q["bid"] or q["last"], q["ask"] or q["last"], q["last"]
    if price_side == "bid":
        edge = bid
    elif price_side == "ask":
        edge = ask
    else:
        same = side == "buy"  # the same side of the book: the bid to buy, the ask to sell
        edge = bid if (same and price_side == "same") or (not same and price_side == "other") else ask
    return float(venue.round_price(pair, edge + balance * (last - edge)))


def styled(order, venue, style):
    """The order with the style of the strategy: a market order, or a limit one with its price and how long to wait."""
    entering = order.side == "buy"
    kind = style.entry if entering else style.exit
    if kind != "limit":
        return order
    price = limit_price(venue, order.pair, order.side, style.entry_side if entering else style.exit_side, style.entry_balance if entering else style.exit_balance)
    return order._replace(kind="limit", price=price, wait=style.entry_wait if entering else style.exit_wait)


def active_stops(journal):
    """{client_id: row} of the stop orders placed and not yet closed."""
    live_ = {}
    for r in journal.rows():
        if r.get("outcome") == "stop_placed":
            live_[r["client_id"]] = r
        elif r.get("outcome") == "stop_closed":
            live_.pop(r["client_id"], None)
    return live_


def sync_stops(venue, journal):
    """Ask about every stop order: a filled one is a sale made by the exchange (written down as a fill), a cancelled one is closed. Returns the pairs whose stop was filled."""
    hit = []
    for cid, r in active_stops(journal).items():
        try:
            found = venue.find(r["pair"], cid)
        except (live.Timeout, live.Rejected):
            continue
        if found is None:
            continue
        if found.get("status") in ("closed", "filled", "canceled", "cancelled", "expired", "rejected"):  # a partly filled one that is still open is looked at again next time
            sold = live._record_fill(live.Order(cid, r["pair"], "sell", float(r["units"]), True, float(r["stop"])), found, journal)
            journal.add(client_id=cid, pair=r["pair"], outcome="stop_closed", why="filled by the exchange" if sold else f"ended: {found.get('status')}")
            if sold:
                hit.append(r["pair"])
    return hit


def release_stop(venue, journal, pair):
    """Before leaving a position another way: cancel its stop order, and write down what it had filled in the meantime. True if the stop sold (all or part)."""
    sold = False
    for cid, r in active_stops(journal).items():
        if r["pair"] != pair:
            continue
        try:
            venue.cancel(pair, cid)
        except live.Rejected:
            pass  # already closed on the exchange: the question below says how it ended
        found = venue.find(pair, cid)
        if found is not None and float(found.get("filled") or 0) > 0:
            sold = live._record_fill(live.Order(cid, pair, "sell", float(r["units"]), True, float(r["stop"])), found, journal) or sold
        journal.add(client_id=cid, pair=pair, outcome="stop_closed", why="cancelled before another exit" if not sold else "filled while being cancelled")
    return sold


def place_stop(venue, journal, style, pair, units, entry_price, bar):
    """The stop-limit sell of a position just filled. A refusal is written down and reported, never raised: the bot's own candle-close stop remains."""
    stop = float(venue.round_price(pair, entry_price * (1 + style.stoploss)))
    cid = live.client_id("stop", pair, bar, "stop")
    if cid in journal.seen():
        return cid
    order = live.Order(cid, pair, "sell", live.round_down(venue, pair, units), True, stop, "stop", stop, 0.0, float(venue.round_price(pair, stop * style.stop_ratio)))
    journal.add(client_id=cid, pair=pair, side="sell", units=order.units, expected=stop, outcome="about_to_send", kind="stop")
    try:
        venue.place(order)
    except (live.Timeout, live.Rejected) as e:
        journal.add(client_id=cid, pair=pair, outcome="stop_failed", why=str(e)[:200])
        return None
    journal.add(client_id=cid, pair=pair, outcome="stop_placed", units=order.units, stop=stop)
    return cid
