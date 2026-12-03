"""Strategies without code: a rules file `strategies/<Name>.rules.json` says which indicators to compute, when to buy and when to leave.

The file is data, never code: it is checked here and read by a fixed engine, so it can be created from the web page or the terminal without risk. A rules strategy is a
Freqtrade-style strategy (`IStrategy`), so it runs in every mode: backtest, validate, hyperopt, paper and trade. Periods and numbers of the conditions are its parameters
(`--param ema_fast_period=12`), and hyperopt searches around them.

```json
{"name": "RsiDip", "timeframe": "1h", "stoploss": -0.08, "minimal_roi": {"0": 0.06},
 "indicators": [{"id": "rsi", "type": "rsi", "period": 14}, {"id": "trend", "type": "ema", "period": 200}],
 "entry": {"match": "all", "conditions": [{"left": "rsi", "op": "<", "right": 30}, {"left": "close", "op": ">", "right": "trend"}]},
 "exit": {"match": "any", "conditions": [{"left": "rsi", "op": ">", "right": 60}]}}
```
"""
import json
import re

import numpy as np
import pandas as pd

from backproof import indicators as ta
from backproof.errors import UsageError
from backproof.freqtrade_compat import IStrategy

PRICES = ("open", "high", "low", "close", "volume")
TIMES = ("hour", "weekday", "day", "month")  # of the bar, in UTC: hour 0-23, weekday 0 (Monday) to 6, day of the month 1-31, month 1-12
OPS = {">": "is above", "<": "is below", ">=": "is at least", "<=": "is at most", "crosses_above": "crosses above", "crosses_below": "crosses below"}
# type: (parameters with defaults, outputs, description)
TYPES = {
    "sma": ({"period": 20}, (), "simple moving average"),
    "ema": ({"period": 20}, (), "exponential moving average"),
    "rsi": ({"period": 14}, (), "relative strength index (0 to 100)"),
    "atr": ({"period": 14}, (), "average true range (size of a typical move)"),
    "highest": ({"period": 20}, (), "highest value of the bars before this one (default: highs): a close above it is a breakout"),
    "lowest": ({"period": 20}, (), "lowest value of the bars before this one (default: lows)"),
    "roc": ({"period": 10}, (), "rate of change over the period, in percent"),
    "stddev": ({"period": 20}, (), "standard deviation over the period"),
    "volume_sma": ({"period": 20}, (), "average volume"),
    "macd": ({"fast": 12, "slow": 26, "signal": 9}, ("line", "signal", "hist"), "MACD: line, signal and histogram"),
    "bbands": ({"period": 20, "deviations": 2.0}, ("upper", "middle", "lower"), "Bollinger bands"),
}
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{1,40}")
ID = re.compile(r"[a-z][a-z0-9_]{0,24}")
EXIT_KEYS = ("stoploss", "minimal_roi", "trailing_stop", "trailing_stop_positive", "trailing_stop_positive_offset", "trailing_only_offset_is_reached")
MAX_INDICATORS, MAX_CONDITIONS, MAX_PERIOD = 20, 12, 1000

PRESETS = {
    "sma_cross": {"description": "Buy when the fast average crosses above the slow one, leave when it crosses back.",
                  "indicators": [{"id": "fast", "type": "sma", "period": 20}, {"id": "slow", "type": "sma", "period": 100}],
                  "entry": {"match": "all", "conditions": [{"left": "fast", "op": "crosses_above", "right": "slow"}]},
                  "exit": {"match": "all", "conditions": [{"left": "fast", "op": "crosses_below", "right": "slow"}]}},
    "rsi_dip": {"description": "Buy a dip (RSI low) inside an uptrend (above the 200 average), leave when RSI is high.", "stoploss": -0.08,
                "indicators": [{"id": "rsi", "type": "rsi", "period": 14}, {"id": "trend", "type": "ema", "period": 200}],
                "entry": {"match": "all", "conditions": [{"left": "rsi", "op": "<", "right": 30}, {"left": "close", "op": ">", "right": "trend"}]},
                "exit": {"match": "any", "conditions": [{"left": "rsi", "op": ">", "right": 60}]}},
    "breakout": {"description": "Buy a new 20-bar high, leave under the 10-bar low.",
                 "indicators": [{"id": "top", "type": "highest", "period": 20, "source": "high"}, {"id": "floor", "type": "lowest", "period": 10, "source": "low"}],
                 "entry": {"match": "all", "conditions": [{"left": "close", "op": "crosses_above", "right": "top"}]},
                 "exit": {"match": "all", "conditions": [{"left": "close", "op": "<", "right": "floor"}]}},
    "bollinger_reversion": {"description": "Buy a close under the lower Bollinger band, leave at the middle band.", "stoploss": -0.1,
                            "indicators": [{"id": "bands", "type": "bbands", "period": 20, "deviations": 2.0}],
                            "entry": {"match": "all", "conditions": [{"left": "close", "op": "<", "right": "bands.lower"}]},
                            "exit": {"match": "all", "conditions": [{"left": "close", "op": ">", "right": "bands.middle"}]}},
    "macd_trend": {"description": "Buy when the MACD line crosses above its signal, leave when it crosses back.",
                   "indicators": [{"id": "m", "type": "macd", "fast": 12, "slow": 26, "signal": 9}],
                   "entry": {"match": "all", "conditions": [{"left": "m.line", "op": "crosses_above", "right": "m.signal"}]},
                   "exit": {"match": "all", "conditions": [{"left": "m.line", "op": "crosses_below", "right": "m.signal"}]}},
}


def _fail(text):
    raise UsageError(text)


def _number(value, what, low=None, high=None, whole=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail(f"{what}: a number is expected")
    try:
        finite = bool(np.isfinite(float(value))) and abs(value) < 1e15
    except OverflowError:
        finite = False
    if not finite:
        _fail(f"{what}: a number is expected")
    if whole and int(value) != value:
        _fail(f"{what}: a whole number is expected")
    if (low is not None and value < low) or (high is not None and value > high):
        _fail(f"{what}: between {low} and {high} is expected")
    return int(value) if whole else float(value)


def operand_names(spec):
    """What a condition may name: prices, indicator ids and `id.output` of the multi-output ones."""
    names = list(PRICES) + list(TIMES)
    for ind in spec.get("indicators", []):
        outputs = TYPES[ind["type"]][1]
        names += [f"{ind['id']}.{o}" for o in outputs] if outputs else [ind["id"]]
    return names


def validate(raw):
    """The checked spec (a new dict) or a UsageError saying what is wrong, in words for a person."""
    if not isinstance(raw, dict):
        _fail("the rules are a JSON object")
    if len(json.dumps(raw)) > 20_000:
        _fail("the rules are too long")
    name = raw.get("name")
    if not isinstance(name, str) or not NAME.fullmatch(name):
        _fail("name: letters, digits and _, starting with a letter (2 to 41 characters)")
    unknown = set(raw) - {"name", "description", "timeframe", "indicators", "entry", "exit", *EXIT_KEYS, "can_short"}
    if unknown:
        _fail(f"unknown setting {', '.join(sorted(unknown))}")
    spec = {"name": name, "description": str(raw.get("description", ""))[:300]}
    if raw.get("timeframe") is not None:
        from backproof import ids
        if not isinstance(raw["timeframe"], str) or raw["timeframe"] not in ids.SECONDS:
            _fail(f"timeframe: one of {', '.join(ids.SECONDS)}")
        spec["timeframe"] = raw["timeframe"]
    inds, seen = [], set(PRICES) | set(TIMES)
    if not isinstance(raw.get("indicators", []), list) or len(raw.get("indicators", [])) > MAX_INDICATORS:
        _fail(f"indicators: a list of at most {MAX_INDICATORS}")
    for i, ind in enumerate(raw.get("indicators", []), 1):
        if not isinstance(ind, dict) or not isinstance(ind.get("type"), str) or ind.get("type") not in TYPES:
            _fail(f"indicator {i}: type is one of {', '.join(TYPES)}")
        stray = set(ind) - {"id", "type", "source", *TYPES[ind["type"]][0]}
        if stray:
            _fail(f"indicator {i}: unknown setting {', '.join(sorted(map(str, stray)))} (a {ind['type']} has {', '.join(TYPES[ind['type']][0])})")
        iid = ind.get("id")
        if not isinstance(iid, str) or not ID.fullmatch(iid) or iid in seen:
            _fail(f"indicator {i}: id is a short lowercase name not used before (letters, digits, _)")
        seen.add(iid)
        defaults = TYPES[ind["type"]][0]
        clean = {"id": iid, "type": ind["type"]}
        for key, default in defaults.items():
            value = ind.get(key, default)
            clean[key] = _number(value, f"indicator {iid}: {key}", 1 if key != "deviations" else 0.1, MAX_PERIOD if key != "deviations" else 10, whole=key != "deviations")
        if ind["type"] == "macd" and clean["fast"] >= clean["slow"]:
            _fail(f"indicator {iid}: fast must be below slow")
        if "source" in ind:
            src = ind["source"]
            if not isinstance(src, str):
                _fail(f"indicator {iid}: source is a price or an indicator defined before it")
            if ind["type"] in ("atr", "volume_sma", "macd") and src != ("volume" if ind["type"] == "volume_sma" else "close"):
                _fail(f"indicator {iid}: a {ind['type']} has no source setting")
            if src not in PRICES and src not in [x["id"] for x in inds if not TYPES[x["type"]][1]]:
                _fail(f"indicator {iid}: source is a price ({', '.join(PRICES)}) or an indicator defined before it")
            clean["source"] = src
        inds.append(clean)
    spec["indicators"] = inds
    names = operand_names(spec)
    for side in ("entry", "exit"):
        block = raw.get(side)
        if block is None:
            if side == "entry":
                _fail("entry: say when to buy (at least one condition)")
            continue
        if not isinstance(block, dict) or not isinstance(block.get("match", "all"), str) or block.get("match", "all") not in ("all", "any") or set(block) - {"match", "conditions"}:
            _fail(f"{side}: match is all or any, and conditions are listed under conditions")
        conditions = block.get("conditions")
        if not isinstance(conditions, list) or not 1 <= len(conditions) <= MAX_CONDITIONS:
            _fail(f"{side}: 1 to {MAX_CONDITIONS} conditions")
        clean_c = []
        for j, c in enumerate(conditions, 1):
            if not isinstance(c, dict) or not isinstance(c.get("op"), str) or c.get("op") not in OPS or set(c) - {"left", "op", "right"}:
                _fail(f"{side} condition {j}: left, op and right, with op one of {', '.join(OPS)}")
            sides = {}
            for key in ("left", "right"):
                v = c.get(key)
                if isinstance(v, str):
                    if v not in names:
                        _fail(f"{side} condition {j}: {v!r} is not a price or an indicator (known: {', '.join(names)})")
                    sides[key] = v
                else:
                    sides[key] = _number(v, f"{side} condition {j}: {key}", -1e12, 1e12)
            if not isinstance(sides["left"], str) and not isinstance(sides["right"], str):
                _fail(f"{side} condition {j}: compare at least one indicator or price")
            clean_c.append({"left": sides["left"], "op": c["op"], "right": sides["right"]})
        spec[side] = {"match": block.get("match", "all"), "conditions": clean_c}
    if raw.get("can_short"):
        _fail("can_short: shorts are not available in rules strategies yet")
    for key in EXIT_KEYS:
        if key in raw:
            spec[key] = raw[key]
    return spec


def check_runnable(spec):
    """Build the class and make one instance, so that a bad stoploss, roi table or trailing setting is refused now, in words, and not when the file is loaded."""
    try:
        build(spec)()
    except (ValueError, TypeError, AssertionError, OverflowError) as e:
        raise UsageError(f"the strategy would not run: {e}") from None


def parameters(spec):
    """{parameter name: default}: every period and every number of a condition."""
    out = {}
    for ind in spec["indicators"]:
        for key in TYPES[ind["type"]][0]:
            out[f"{ind['id']}_{key}"] = ind[key]
    for side in ("entry", "exit"):
        for j, c in enumerate(spec.get(side, {}).get("conditions", []), 1):
            for key in ("left", "right"):
                if not isinstance(c[key], str):
                    out[f"{side}{j}_{key}"] = c[key]
    return out


def candidates(name, value, k=5):
    """What a search may try around a default: `k` values (5, 3 or 2)."""
    if isinstance(value, int):
        factors = {5: (0.5, 0.75, 1.0, 1.5, 2.0), 3: (0.7, 1.0, 1.4), 2: (1.0, 1.5)}[k]
        return sorted({max(1, int(round(value * f))) for f in factors} | {value})
    step = abs(value) * 0.25 or 0.5
    steps = {5: (-2, -1, 0, 1, 2), 3: (-1, 0, 1), 2: (0, 1)}[k]
    return sorted({round(value + n * step, 6) for n in steps})


def make_grid(params, limit=100):
    """The grid of a rules strategy: as many values per parameter as keep the number of combinations under `limit` (`validate` refuses more than 100)."""
    names = list(params)
    for k in (5, 3, 2):
        if k ** len(names) <= limit:
            return {n: candidates(n, params[n], k) for n in names}
    return {n: candidates(n, params[n], 2) for n in names[:6]}  # many parameters: only the first six are searched

def _series(frame, p, ind):
    kind, iid = ind["type"], ind["id"]
    src = ind.get("source")
    get = lambda key: p[f"{iid}_{key}"]
    column = lambda default: frame[src or default]
    if kind == "sma":
        return {None: ta.SMA(column("close"), get("period"))}
    if kind == "ema":
        return {None: ta.EMA(column("close"), get("period"))}
    if kind == "rsi":
        return {None: ta.RSI(column("close"), get("period"))}
    if kind == "atr":
        return {None: ta.ATR(frame, get("period"))}
    if kind == "highest":  # of the bars before this one, so that "close above the 20-bar high" can happen
        return {None: ta.HIGHEST(column("high"), get("period")).shift(1)}
    if kind == "lowest":
        return {None: ta.LOWEST(column("low"), get("period")).shift(1)}
    if kind == "roc":
        return {None: ta.ROC(column("close"), get("period"))}
    if kind == "stddev":
        return {None: ta.STDDEV(column("close"), get("period"))}
    if kind == "volume_sma":
        return {None: ta.SMA(frame["volume"], get("period"))}
    if kind == "macd":
        m = ta.MACD(frame["close"], get("fast"), get("slow"), get("signal"))
        return {"line": m["macd"], "signal": m["macdsignal"], "hist": m["macdhist"]}
    if kind == "bbands":
        b = ta.BBANDS(frame["close"], get("period"), get("deviations"), get("deviations"))
        return {"upper": b["upperband"], "middle": b["middleband"], "lower": b["lowerband"]}
    raise UsageError(f"unknown indicator type {kind}")


def compute(spec, p, frame):
    """The columns of every indicator, by operand name."""
    cols = {c: frame[c].astype(float) for c in PRICES}
    when = frame.index if isinstance(frame.index, pd.DatetimeIndex) else pd.DatetimeIndex(frame["date"])
    cols.update({"hour": pd.Series(when.hour.to_numpy(float), index=frame.index), "weekday": pd.Series(when.day_of_week.to_numpy(float), index=frame.index),
                 "day": pd.Series(when.day.to_numpy(float), index=frame.index), "month": pd.Series(when.month.to_numpy(float), index=frame.index)})
    work = pd.DataFrame({c: cols[c].to_numpy() for c in PRICES})
    for ind in spec["indicators"]:
        view = work.copy()
        src = ind.get("source")
        if src is not None and src not in view.columns:  # an indicator as the source of another
            view[src] = cols[src].to_numpy()
        out = _series(view, p, ind)
        for key, s in out.items():
            name = ind["id"] if key is None else f"{ind['id']}.{key}"
            cols[name] = pd.Series(np.asarray(s, float), index=frame.index)
    return cols


def evaluate(spec, side, p, cols, length):
    block = spec.get(side)
    if not block:
        return np.zeros(length, bool)
    results = []
    for j, c in enumerate(block["conditions"], 1):
        def value(key):
            v = c[key]
            if isinstance(v, str):
                return cols[v].to_numpy()
            return np.full(length, float(p.get(f"{side}{j}_{key}", v)))
        a, b = value("left"), value("right")
        with np.errstate(invalid="ignore"):
            op = c["op"]
            if op == ">":
                r = a > b
            elif op == "<":
                r = a < b
            elif op == ">=":
                r = a >= b
            elif op == "<=":
                r = a <= b
            else:
                pa, pb = np.r_[np.nan, a[:-1]], np.r_[np.nan, b[:-1]]
                r = (a > b) & (pa <= pb) if op == "crosses_above" else (a < b) & (pa >= pb)
        results.append(np.asarray(r, bool) & ~np.isnan(a) & ~np.isnan(b))
    return np.logical_and.reduce(results) if block["match"] == "all" else np.logical_or.reduce(results)


def describe(spec):
    """The rules in a few plain sentences."""
    def one(c):
        def word(v):
            return str(v).replace(".", " ").replace("_", " ") if isinstance(v, str) else f"{v:g}"
        return f"{word(c['left'])} {OPS[c['op']]} {word(c['right'])}"
    out = []
    for side, verb in (("entry", "Buy"), ("exit", "Leave")):
        block = spec.get(side)
        if block:
            glue = " and " if block["match"] == "all" else " or "
            out.append(f"{verb} when " + glue.join(one(c) for c in block["conditions"]) + ".")
    if "stoploss" in spec:
        out.append(f"Stop at {spec['stoploss']:.0%}.")
    return " ".join(out)


def build(spec):
    """The strategy class of a rules spec (a Freqtrade-style strategy: it runs in every mode)."""
    spec = validate(spec)
    params = parameters(spec)
    namespace = {"params": dict(params), "grid": make_grid(params), "rules": spec, "__doc__": describe(spec) or spec["description"],
                 "__module__": "backproof.rules", "INTERFACE_VERSION": 3}
    if "timeframe" in spec:
        namespace["timeframe"] = spec["timeframe"]
    for key in EXIT_KEYS:
        if key in spec:
            namespace[key] = spec[key]

    def populate_indicators(self, dataframe, metadata):
        self._cols = compute(self.rules, self.p, dataframe)
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe["enter_long"] = evaluate(self.rules, "entry", self.p, self._cols, len(dataframe)).astype(int)
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe["exit_long"] = evaluate(self.rules, "exit", self.p, self._cols, len(dataframe)).astype(int)
        return dataframe

    def setup(self):
        IStrategy.setup(self)
        for ind in self.rules["indicators"]:
            values = {k: self.p[f"{ind['id']}_{k}"] for k in TYPES[ind["type"]][0]}
            if any(v <= 0 for v in values.values()) or (ind["type"] == "macd" and values["fast"] >= values["slow"]):
                raise ValueError(f"{ind['id']}: periods are above 0" + (", fast below slow" if ind["type"] == "macd" else ""))

    namespace.update(setup=setup, populate_indicators=populate_indicators, populate_entry_trend=populate_entry_trend, populate_exit_trend=populate_exit_trend)
    return type(spec["name"], (IStrategy,), namespace)


def load_file(path):
    try:
        raw = json.loads(path.read_text("utf-8"), parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"{c} is not a number")))
    except (OSError, ValueError) as e:
        raise UsageError(f"{path.name}: not valid JSON ({e})") from None
    spec = validate(raw)
    check_runnable(spec)
    expected = path.name[: -len(".rules.json")]
    if spec["name"] != expected:
        raise UsageError(f"{path.name}: the name inside ({spec['name']}) must be the name of the file ({expected})")
    return build(spec)


def save(ws, raw, overwrite=True):  # noqa: C901
    """Write `strategies/<Name>.rules.json` (after checking it). It refuses a name already used by a Python strategy."""
    spec = validate(raw)
    check_runnable(spec)
    target = ws.strategies / f"{spec['name']}.rules.json"
    if any(f"class {spec['name']}(" in path.read_text("utf-8", errors="ignore") for path in ws.strategies.glob("*.py")):
        raise UsageError(f"{spec['name']} is already the name of a Python strategy: choose another name")
    if target.exists() and not overwrite:
        raise UsageError(f"{target.name} already exists")
    ws.strategies.mkdir(exist_ok=True)
    target.write_text(json.dumps(spec, indent=2) + "\n", "utf-8")
    return target
