"""`backproof trade`: a strategy run live on Binance spot, in the sandbox unless real money is asked for explicitly (docs/live-trading.md).

Each cycle replays the strategy over the stored candles exactly as `paper` does, from the bar on which the bot first started: it never acts on
history, and a restart keeps the same start. What the bot holds is what its own fills in `live/journal-*.jsonl` say. A position the replay has
closed (a stop, a target, a signal) is sold at the market; an entry wanted at the last close is bought at the market, with the limits of
`live.plan`. A stop that is reached inside a bar is only seen at the next close: use the exchange's own stop orders for protection.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from backproof import data, download, ids, live, orders, trades
from backproof.errors import UsageError

class Lock:
    """One bot per directory."""

    def __init__(self, path):
        self.path = Path(path)

    def __enter__(self):
        self.path.parent.mkdir(exist_ok=True, parents=True)
        if self.path.exists():
            try:
                pid = int(self.path.read_text().strip())
            except ValueError:
                pid = 0
            alive = True  # where it cannot be told (Windows), a lock file counts as a bot that runs
            if os.name != "nt" and pid:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    alive = False
                except PermissionError:
                    pass
            if alive:
                raise UsageError(f"another bot seems to be running in this directory (process {pid or '?'}); stop it, or delete {self.path} if none is")
            self.path.unlink(missing_ok=True)  # a leftover of a bot that died
        try:
            handle = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:  # another starter was faster
            raise UsageError("another bot seems to be starting in this directory") from None
        os.write(handle, str(os.getpid()).encode())
        os.close(handle)
        return self

    def __exit__(self, *exc):
        try:
            if self.path.read_text().strip() == str(os.getpid()):  # never remove the lock of another bot
                self.path.unlink()
        except OSError:
            pass


def started(path, last_bar):
    """When the bot first started, kept across restarts: the open of the last completed bar at that moment."""
    state = Path(path)
    if state.is_file():
        try:
            return pd.Timestamp(json.loads(state.read_text())["started_at"])
        except (ValueError, KeyError):
            raise UsageError(f"{state.name} cannot be read: remove it to start again from now") from None
    state.parent.mkdir(exist_ok=True, parents=True)
    state.write_text(json.dumps({"started_at": str(last_bar)}) + "\n")
    return last_bar


def now():
    return pd.Timestamp(datetime.now(timezone.utc)).tz_localize(None)


def check_fresh(frames, timeframe, max_age, at):
    """Trading on candles that stopped arriving would act on the past."""
    width = ids.step(timeframe)
    for pair, frame in frames.items():
        late = at - (frame.index[-1] + width)
        if late > width * max_age:
            raise UsageError(f"{pair}: the last candle opened at {frame.index[-1]} and closed {late} ago: the data is stale, nothing is sent")


def cycle(ws, cls, params, venue, journal, pairs, timeframe, rules, limits, state, stop, max_slippage=None, max_age=2, refresh=True, at=None, say=print, control=None, equity_stop=None):
    """One pass. Returns what happened. `rules`: trade settings for the replay (the stake and the slots are the same as the limits)."""
    from backproof.commands import instance
    at = at if at is not None else now()
    if Path(stop).exists():
        say("STOP file present: nothing is sent")
        return {"halted": True}
    exchange = "binance"
    from backproof import freqtrade_compat
    freqtrade_compat.set_context(lambda p, tf: data.load(ws, ids.stem(exchange, p, tf)), timeframe, pairs)
    if refresh:
        first = (at - pd.Timedelta(days=30)).floor("D")
        download.run(ws, exchange, pairs, [timeframe], first=first, last=None, say=lambda text: None)
        probe = instance(cls, params)
        for other, tf in sorted(getattr(probe, "needed_data", lambda ps: ())(pairs)):  # tables read through self.dp or @informative
            if (other, tf) != (other, timeframe) or other not in pairs:
                download.run(ws, exchange, [other], [tf], first=first, last=None, say=lambda text: None)
    frames = {p: data.load(ws, ids.stem(exchange, p, timeframe)) for p in pairs}
    check_fresh(frames, timeframe, max_age, at)
    if ws.config.get("pairlists"):
        from backproof import pairlists
        rules = rules._replace(pairlist=pairlists.Dynamic(ws.config["pairlists"], frames, ids.step(timeframe), ws.config["seed"]))
    begin = started(state, max(f.index[-1] for f in frames.values()))
    result = trades.run(frames, lambda p: instance(cls, params), rules, begin)
    book = live.Book(journal)
    probe = instance(cls, params)
    style = orders.style_of(probe)
    if style.stop_on_exchange:
        for hit in orders.sync_stops(venue, journal):
            say(f"  {hit}: the stop order on the exchange was filled")
    blocked = live.settle_pending(venue, journal)
    prices = {p: venue.price(p) for p in pairs}
    held = {p: u for p, u in book.positions().items() if p not in prices or not live.dust(venue, p, u, prices[p])}  # a few grains left by rounding are not a trade
    in_replay = {o["pair"] for o in result.open}
    wanted = {p: (result.wanted or {}).get(p, 0) for p in pairs}
    chased = [p for p in pairs if wanted[p] > 0 and p in in_replay and p not in held]  # the replay entered at an earlier bar: not chased now
    for p in chased:
        wanted[p] = 0
    done = {t.pair for t in result.trades}
    for p in held:  # a trade the replay has closed (stop, target, signal) is left; one it has not entered yet (next open) is kept
        if p not in in_replay and p in wanted and (p in done or not wanted[p]):
            wanted[p] = 0
    if control is not None and control.stop_entries:  # /stopentry from Telegram: what is held follows the strategy, nothing new opens
        for p in pairs:
            if p not in held:
                wanted[p] = 0
    bar = str(max(f.index[-1] for f in frames.values()))
    if style.stop_on_exchange:  # leaving by another way than the stop: cancel the stop first (it may have been filled meanwhile)
        for p in [q for q in held if wanted.get(q, 0) <= 0]:
            if orders.release_stop(venue, journal, p):
                say(f"  {p}: its stop order was filled while it was being cancelled")
        held = {p: u for p, u in live.Book(journal).positions().items() if p not in prices or not live.dust(venue, p, u, prices[p])}
    planned = live.plan(cls.__name__, bar, wanted, held, prices, limits, live.Book(journal).lost_today(), venue, blocked)
    for pair, why in planned.skipped:
        say(f"  not entering {pair}: {why}")
    for p in chased:
        say(f"  {p}: the strategy has been long since an earlier bar and the bot was not: not entering now")
    sent = [orders.styled(o, venue, style) for o in planned.orders]
    outcomes = live.execute(venue, sent, journal, stop, max_slippage)
    for o in sent:
        say(f"  {o.side} {o.units:g} {o.pair} {'at ' + format(o.price, 'g') if o.kind == 'limit' else 'at about ' + format(o.expected_price, 'g')}: {outcomes[o.client_id]}")
    if style.stop_on_exchange:  # every position held gets its stop order (a refused one is written down and tried again next cycle)
        active = {r["pair"] for r in orders.active_stops(journal).values()}
        for p, units in live.Book(journal).positions().items():
            if p in pairs and p not in active and not live.dust(venue, p, units, prices[p]):
                cost = live.Book(journal).average_cost(p)
                if cost and orders.place_stop(venue, journal, style, p, units, cost, bar) is None:
                    say(f"  {p}: the stop order was not placed (see the journal)")
    held_after = {p: u for p, u in live.Book(journal).positions().items() if p not in prices or not live.dust(venue, p, u, prices[p])}
    odd = live.reconcile({p: 1 for p in in_replay}, held_after)
    stopped = None
    if equity_stop:  # the profit of the bot (closed and open trades) fell this far from its best: no more orders until the owner looks and removes the STOP file
        closed, open_ = live.Book(journal).trades(lambda p, u: p in prices and live.dust(venue, p, u, prices[p]))
        curve = np.cumsum([t["profit"] for t in closed]) if closed else np.array([0.0])
        unrealised = sum(t["units"] * prices[t["pair"]] - t["cost"] for t in open_ if t["pair"] in prices)
        now_pnl, peak = float(curve[-1] + unrealised), max(0.0, float(curve.max()))
        if peak - now_pnl >= equity_stop:
            stopped = {"peak": peak, "now": now_pnl, "limit": equity_stop}
            Path(stop).write_text("equity stop: the profit fell too far from its best\n")
            say(f"  EQUITY STOP: the profit fell from {peak:+,.2f} to {now_pnl:+,.2f} (limit {equity_stop:g}); a STOP file was written: nothing more is sent until you delete it")
    journal.add(client_id=f"cycle-{bar}", outcome="cycle", bar=bar, wanted=wanted, orders=len(planned.orders), skipped=[list(s) for s in planned.skipped])
    return {"bar": bar, "orders": [o._asdict() for o in sent], "outcomes": outcomes, "skipped": planned.skipped, "held": held_after, "differences": odd,
            "lost_today": live.Book(journal).lost_today(), "equity_stop": stopped}
