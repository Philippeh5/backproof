"""Paper trading: a strategy run forward on the candles that arrive, with no order sent anywhere.

It keeps no hidden state. Every cycle it replays the strategy over all the stored candles since the start date, exactly as the
multi-pair backtest does, and reads off what happened: the closed trades, the open positions, and the entries and exits the strategy
wants at the next bar's open. A restart, a repeated download or a missed cycle therefore cannot change the story: trades already
closed never change (a test checks it), and the trades are the ones `backtest --pairs` gives for the same period.
"""
import json

import pandas as pd

from backproof import trades
from backproof.workspace import UsageError


def key(t):
    """What identifies a trade across cycles."""
    return [t["pair"], t["side"], str(t["entered"])]


def cycle(frames, make, rules, since, known=(), before=()):
    """Replay up to the last candle of `frames`. `known`: the keys of trades already reported. Returns a dict about the situation now."""
    if rules.stake == "unlimited":
        raise UsageError("paper trading needs a stake amount: --stake-amount 100 (an unlimited stake would depend on the balance at every entry)")
    result = trades.run(frames, make, rules, since)
    shown = [{**t._asdict(), "entered": str(t.entered), "left": str(t.left)} for t in result.trades]
    fresh = [t for t in shown if key(t) not in [list(k) for k in known]]
    last = max(f.index[-1] for f in frames.values())
    kept = {json.dumps([key(t), round(t["profit"], 9), t["left"]]) for t in shown}
    revised = [t for t in before if json.dumps([key(t), round(t["profit"], 9), t["left"]]) not in kept]  # told before, different (or gone) now
    before = {p: int((f.index < since).sum()) if since is not None else len(f) for p, f in frames.items()}
    return {"as_of": str(last), "closed": shown, "new_closed": fresh, "open": [{**o, "entered": str(o["entered"])} for o in result.open],
            "wanted_at_next_open": result.wanted or {}, "bars_before_since": before,
            "equity": float(result.equity.iloc[-1]), "starting_cash": float(rules.cash), "revised": revised, "skipped": result.skipped, "result": result}


def save(path, state):
    """Write the story so far, whole or not at all."""
    import os
    import tempfile
    body = {k: v for k, v in state.items() if k != "result"}
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".part-", suffix=".json")
    try:
        with os.fdopen(handle, "w") as f:
            json.dump(body, f, indent=2, default=str)
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise


def read(path):
    try:
        return json.loads(path.read_text("utf-8")) if path.is_file() else None
    except ValueError:
        return None
