"""Changing backproof.json and .env from the onboarding (terminal or web): checked, one setting at a time, the file left as it was if anything is refused."""
import json
import os
import re
import threading

from backproof import ids
from backproof.workspace import CONFIG, UsageError, Workspace

LOCK = threading.RLock()
EDITABLE = ("exchange.name", "exchange.pair_whitelist", "exchange.pair_blacklist", "timeframe", "stake_amount", "max_open_trades", "fee", "slippage", "cash", "seed")


def current(ws):
    """The settings the onboarding shows."""
    out = {}
    for key in EDITABLE:
        group, _, name = key.rpartition(".")
        out[key] = (ws.config[group] if group else ws.config)[name]
    return out


def _pair_or_pattern(p):
    if not isinstance(p, str) or len(p) > 80:
        raise UsageError("pairs are words such as BTC/USDT")
    if any(c in p for c in ".*[]()+?|\\"):  # a pattern such as .*/USDT
        if re.search(r"\([^)]*[+*][^)]*\)[+*{]", p):  # a group repeated inside a repeat can take forever to match
            raise UsageError(f"{p!r}: a repeated group inside a repeat is not allowed in a pair pattern")
        try:
            re.compile(p)
        except re.error as e:
            raise UsageError(f"{p!r} is not a valid pattern ({e})") from None
        return p
    return ids.check_pair(p)


def apply(root, changes):
    """Write the changes (a dict of EDITABLE names) into backproof.json after checking each one; returns the new settings. One change at a time (a lock), the file replaced
    in one step, and left as it was if the result is refused."""
    unknown = [k for k in changes if k not in EDITABLE]
    if unknown:
        raise UsageError(f"{', '.join(unknown)} cannot be changed here")
    with LOCK:
        path = root / CONFIG
        before = path.read_text("utf-8")
        config = json.loads(before)
        for key, value in changes.items():
            group, _, name = key.rpartition(".")
            if key in ("exchange.pair_whitelist", "exchange.pair_blacklist"):
                if not isinstance(value, list) or len(value) > 200:
                    raise UsageError(f"{key}: a list of at most 200 pairs")
                value = list(dict.fromkeys(_pair_or_pattern(p) for p in value))
            if isinstance(value, float):
                value = round(value, 10)
            if group:
                config[group] = {**config.get(group, {}), name: value}
            else:
                config[name] = value
        _replace(path, json.dumps(config, indent=2) + "\n")
        try:
            return current(Workspace(root))
        except UsageError:
            _replace(path, before)
            raise


def _replace(path, text):
    temporary = path.with_name(path.name + ".part")
    temporary.write_text(text, "utf-8")
    os.replace(temporary, path)
