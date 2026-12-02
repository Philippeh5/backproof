"""Freqtrade's protections, written from its documentation: StoplossGuard, MaxDrawdown, CooldownPeriod, LowProfitPairs.

A strategy lists them in a `protections` property (a list of dicts with a `"method"` key), as in Freqtrade. In backtests and hyperopt they apply only with
`--enable-protections`; in `paper` and `trade` they always apply. Durations are `stop_duration` / `lookback_period` in minutes, or the `_candles` form; they must
be given (the defaults of Freqtrade are not assumed). A lock ends at the next candle after its end. `only_per_side` is refused: it concerns shorts, which a spot account
cannot open. A trade counts when it closed inside the lookback window.
"""
import math

import pandas as pd

from backproof.errors import UsageError

METHODS = {
    "StoplossGuard": {"stop_duration", "stop_duration_candles", "lookback_period", "lookback_period_candles", "trade_limit", "required_profit", "only_per_pair", "unlock_at"},
    "MaxDrawdown": {"stop_duration", "stop_duration_candles", "lookback_period", "lookback_period_candles", "trade_limit", "max_allowed_drawdown", "calculation_mode", "unlock_at"},
    "CooldownPeriod": {"stop_duration", "stop_duration_candles"},
    "LowProfitPairs": {"stop_duration", "stop_duration_candles", "lookback_period", "lookback_period_candles", "trade_limit", "required_profit", "unlock_at"},
}
STOP_REASONS = ("stop_loss", "trailing_stop_loss")


def _duration(spec, name, step, needed=True):
    minutes, candles = spec.get(name), spec.get(name + "_candles")
    if minutes is not None and candles is not None:
        raise UsageError(f"{spec['method']}: give {name} or {name}_candles, not both")
    if minutes is None and candles is None:
        if needed:
            raise UsageError(f"{spec['method']}: give {name} (minutes) or {name}_candles")
        return None
    value = pd.Timedelta(minutes=float(minutes)) if minutes is not None else step * int(candles)
    if not value > pd.Timedelta(0):
        raise UsageError(f"{spec['method']}: {name} must be positive")
    return value


def parse(raw, step):
    """Checked protections with their durations as timedeltas. `step`: the length of a candle."""
    if not raw:
        return []
    if not isinstance(raw, (list, tuple)) or any(not isinstance(p, dict) or p.get("method") not in METHODS for p in raw):
        raise UsageError(f"protections is a list of dicts with a method among {', '.join(METHODS)}")
    out = []
    for p in raw:
        method = p["method"]
        if "only_per_side" in p:
            raise UsageError(f"{method}: only_per_side is not run (it is about shorts; the spot account has none)")
        if "unlock_at" in p:
            raise UsageError(f"{method}: unlock_at is not run yet; use stop_duration")
        unknown = set(p) - METHODS[method] - {"method"}
        if unknown:
            raise UsageError(f"{method}: unknown setting {', '.join(sorted(unknown))}")
        spec = {"method": method, "stop": _duration(p, "stop_duration", step)}
        if method != "CooldownPeriod":
            spec["lookback"] = _duration(p, "lookback_period", step)
            spec["limit"] = int(p.get("trade_limit", 1))
            if spec["limit"] < 1:
                raise UsageError(f"{method}: trade_limit is 1 or more")
        if method in ("StoplossGuard", "LowProfitPairs"):
            spec["required"] = float(p.get("required_profit", 0.0))
        if method == "StoplossGuard":
            spec["per_pair"] = bool(p.get("only_per_pair", False))
        if method == "MaxDrawdown":
            if "max_allowed_drawdown" not in p or not 0 < float(p["max_allowed_drawdown"]) < 1:
                raise UsageError("MaxDrawdown: give max_allowed_drawdown, a fraction between 0 and 1")
            spec["max"] = float(p["max_allowed_drawdown"])
            if p.get("calculation_mode", "ratios") not in ("ratios", "equity"):
                raise UsageError("MaxDrawdown: calculation_mode is ratios or equity")
            spec["mode"] = p.get("calculation_mode", "ratios")
        out.append(spec)
    return out


def ceil_to(date, step, origin):
    n = math.ceil((date - origin) / step)
    return origin + step * n


def locks(specs, closed, last, step, origin):
    """New locks after the trade `last` closed: [(pair or None for all pairs, until)]. `closed`: every trade closed so far (with `last`)."""
    found = []
    now = last.left
    for s in specs:
        window = [t for t in closed if "lookback" not in s or t.left >= now - s["lookback"]]
        until = ceil_to(now + s["stop"], step, origin)
        if s["method"] == "CooldownPeriod":
            found.append((last.pair, until))
        elif s["method"] == "StoplossGuard":
            hits = [t for t in window if t.reason in STOP_REASONS and t.ratio < s["required"] and (not s["per_pair"] or t.pair == last.pair)]
            if len(hits) >= s["limit"]:
                found.append((last.pair if s["per_pair"] else None, until))
        elif s["method"] == "LowProfitPairs":
            mine = [t for t in window if t.pair == last.pair]
            if len(mine) >= s["limit"] and sum(t.ratio for t in mine) < s["required"]:
                found.append((last.pair, until))
        elif s["method"] == "MaxDrawdown":
            if len(window) >= s["limit"]:
                curve, peak, worst = 1.0, 1.0, 0.0
                for t in sorted(window, key=lambda t: t.left):
                    curve = curve * (1 + t.ratio) if s["mode"] == "equity" else curve + t.ratio
                    peak = max(peak, curve)
                    worst = max(worst, (peak - curve) / peak)
                if worst > s["max"]:
                    found.append((None, until))
    return found
