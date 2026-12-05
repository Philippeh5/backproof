"""A count of how many parameter combinations were tried for a strategy, kept in `results/trials.json`.

`optimize` and `hyperopt` write to it, `validate` reads it: the deflated Sharpe ratio must be told how many variants the result
was picked from, and a search the user ran earlier is part of that number. Each combination counts once per market (the same one
tried again on the same market, by a second run or a seed, is not a new trial), per strategy name; the same settings on another
market are another trial, because choosing among markets is also a way of searching: this is the cautious count. To start the
count again, delete the strategy's entry (or the whole file).

Only the user's own process writes it (hyperopt's forked workers do not), and the file is replaced in one step.
"""
import hashlib
import json
import os

from backproof.workspace import UsageError

FILE = "trials.json"
KEEP = 20_000  # combinations remembered per strategy


def key_of(params, exits=None, where=""):
    """One combination on one market (`where`): the same settings tried on another market are another trial."""
    text = repr((sorted((params or {}).items()), sorted((exits or {}).items()), where))
    return hashlib.sha1(text.encode()).hexdigest()[:16]


def _path(ws):
    return ws.results / FILE


def _read(ws):
    path = _path(ws)
    if not path.is_file():
        return {}
    try:
        found = json.loads(path.read_text("utf-8"))
        if not isinstance(found, dict):
            raise ValueError
        return found
    except ValueError:
        raise UsageError(f"{path} is not valid: delete it to start counting trials again") from None


def record(ws, name, found, source):
    """`found`: {combination key: annualised Sharpe ratio, or None when it could not be measured}."""
    if not found:
        return
    ws.results.mkdir(exist_ok=True)
    data = _read(ws)
    entry = data.setdefault(name, {"trials": {}, "sources": {}})
    entry["trials"].update(found)
    if len(entry["trials"]) > KEEP:  # keep the most recent; an enormous search is far past any threshold anyway
        entry["trials"] = dict(list(entry["trials"].items())[-KEEP:])
    entry["sources"][source] = entry["sources"].get(source, 0) + 1
    temporary = _path(ws).with_name(FILE + ".part")
    temporary.write_text(json.dumps(data), "utf-8")
    os.replace(temporary, _path(ws))


def recorded(ws, name):
    """{"count": number of different combinations, "sharpes": their known annualised Sharpe ratios, "sources": how many runs of each command}, or None."""
    entry = _read(ws).get(name)
    if not entry or not entry.get("trials"):
        return None
    return {"count": len(entry["trials"]), "sharpes": [v for v in entry["trials"].values() if v is not None], "sources": entry.get("sources", {})}


def describe(found):
    return ", ".join(f"{n} run{'s' if n > 1 else ''} of {name}" for name, n in sorted(found["sources"].items()))


def fingerprint(prices):
    """A short identity of the data a strategy is validated on: one table or {name: table}. Another file, period or candle gives another one."""
    tables = prices if isinstance(prices, dict) else {"": prices}
    digest = hashlib.sha1()
    for name in sorted(tables):
        frame = tables[name]
        digest.update(f"{name}|{len(frame)}|{frame.index[0]}|{frame.index[-1]}|".encode())
        digest.update(frame.close.round(8).to_numpy().tobytes())
    return digest.hexdigest()[:16]


def look(ws, name, data_id, settings):
    """Writes down that `validate` looked at the part of the data after the split for this strategy, and says how many times it has.

    The same command run again with the same settings is not a new look (`distinct` counts different settings); `runs` counts every run."""
    import datetime
    ws.results.mkdir(exist_ok=True)
    data = _read(ws)
    entry = data.setdefault(name, {"trials": {}, "sources": {}})
    seen = entry.setdefault("looks", {}).setdefault(data_id, {"runs": {}, "first": None, "last": None})
    key = hashlib.sha1(json.dumps(settings, sort_keys=True, default=str).encode()).hexdigest()[:12]
    now = datetime.date.today().isoformat()
    seen["runs"][key] = seen["runs"].get(key, 0) + 1
    seen["first"], seen["last"] = seen["first"] or now, now
    temporary = _path(ws).with_name(FILE + ".part")
    temporary.write_text(json.dumps(data), "utf-8")
    os.replace(temporary, _path(ws))
    return {"distinct": len(seen["runs"]), "runs": sum(seen["runs"].values()), "first": seen["first"], "last": seen["last"]}


def journal(ws, name):
    """Everything written down for a strategy: the combinations tried and the looks, by data."""
    entry = _read(ws).get(name) or {}
    looks = {k: {"distinct": len(v["runs"]), "runs": sum(v["runs"].values()), "first": v.get("first"), "last": v.get("last")} for k, v in (entry.get("looks") or {}).items()}
    return {"trials": len(entry.get("trials") or {}), "sources": entry.get("sources", {}), "looks": looks}
