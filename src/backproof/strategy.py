"""Writing a strategy, and loading the ones in the user directory.

Loading a strategy file EXECUTES it. Only load files you wrote or have read.
"""
import difflib
import importlib.util
import inspect
import json
import math
import re
import sys

from backproof import ids
from backproof.workspace import UsageError


class Strategy:
    """Subclass this. `params` are the defaults, `grid` the values `optimize` may try."""

    params: dict = {}
    grid: dict = {}
    multi = False  # True for backproof.multi.MultiStrategy
    stop_loss = None  # e.g. 0.05: leave when the price moves 5% against the entry
    take_profit = None  # e.g. 0.02: leave when it moves 2% in favour
    # Applied only by the multi-pair backtest (`backtest --pairs`): the other commands refuse a strategy that sets them.
    timeframe = None  # bar length of the strategy, for example "1h"
    stoploss = None  # negative: -0.10 leaves when the price moves 10% against the entry
    minimal_roi = None  # {"0": 0.10, "60": 0.05}: after that many minutes, leave when the profit reaches the value
    trailing_stop = False
    trailing_stop_positive = None
    trailing_stop_positive_offset = 0.0
    trailing_only_offset_is_reached = False

    def __init__(self, **overrides):
        unknown = set(overrides) - set(self.params)
        if unknown:
            raise UsageError(f"{type(self).__name__} has no parameter {', '.join(sorted(unknown))}; it has: {', '.join(self.params) or 'none'}")
        self.p = {**self.params, **overrides}
        self.setup()
        self.check_exit_attributes()
        for name in ("stop_loss", "take_profit"):
            level = getattr(self, name)
            if level is not None and not (math.isfinite(level) and level >= 0):
                raise ValueError(f"{name} is a fraction of the entry price such as 0.05, or None; got {level}")

    def stop_level(self):
        """The stop of the one-market engines, a positive fraction of the entry price: `stop_loss`, or the plain `stoploss` of a Freqtrade-style or
        rules strategy (-0.08 is 8%). Trailing stops and ROI tables are applied by the multi-pair backtest only."""
        if self.stop_loss:
            return self.stop_loss
        return -self.stoploss if self.stoploss else None

    def check_exit_attributes(self):
        sl = self.stoploss
        if sl is not None and not (isinstance(sl, (int, float)) and math.isfinite(sl) and -1 < sl < 0):
            raise ValueError(f"stoploss is negative, between -1 and 0 (-0.10 is ten percent); got {sl!r}")
        if sl is not None and self.stop_loss:
            raise ValueError("set stoploss (negative) or stop_loss (positive), not both")
        roi = self.minimal_roi
        if roi is not None:
            if not isinstance(roi, dict) or not roi or any(not str(k).isdigit() or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0
                                                           for k, v in roi.items()):
                raise ValueError('minimal_roi is {"minutes": profit}, for example {"0": 0.10, "60": 0.05}, with profits of 0 or more')
            if self.take_profit:
                raise ValueError("set minimal_roi or take_profit, not both")
            ordered = [v for _, v in sorted((int(k), v) for k, v in roi.items())]
            if any(b > a + 1e-12 for a, b in zip(ordered, ordered[1:])):
                raise ValueError("minimal_roi asks for less profit as time passes: the values may not rise with the minutes")
        if not isinstance(self.trailing_stop, bool) or not isinstance(self.trailing_only_offset_is_reached, bool):
            raise ValueError("trailing_stop and trailing_only_offset_is_reached are true or false")
        if self.trailing_stop and sl is None:
            raise ValueError("trailing_stop needs a stoploss: it is the distance the stop trails at")
        for name in ("trailing_stop_positive", "trailing_stop_positive_offset"):
            value = getattr(self, name)
            if value is not None and not (isinstance(value, (int, float)) and math.isfinite(value) and value >= 0):
                raise ValueError(f"{name} is 0 or more")
        if (self.trailing_stop_positive is not None or self.trailing_only_offset_is_reached) and not self.trailing_stop:
            raise ValueError("trailing_stop_positive and trailing_only_offset_is_reached need trailing_stop = True")
        if self.timeframe is not None and self.timeframe not in ids.SECONDS:
            raise ValueError(f"timeframe is one of {', '.join(ids.SECONDS)}")

    def setup(self):
        """Create the state of a fresh run (windows, counters)."""

    def prepare(self, prices):
        """Optional: receives the whole price table, to compute indicators in advance. This is where look-ahead bias
        usually creeps in; `validate` detects it."""

    def on_bar(self, bar):
        """Return the exposure wanted after this finished bar: -1 to 1."""
        raise UsageError(f"{type(self).__name__} has no on_bar method")


def load_all(ws, twice=None):
    """{name: class} from every .py file in the strategies folder, plus the files that failed to load.

    `twice`, if given, receives {name: [files]} for the names defined more than once."""
    found, errors, where = {}, {}, {}
    from backproof import freqtrade_compat
    freqtrade_compat.install_shim()
    from backproof import indicators
    indicators.install_shim()
    for path in sorted(ws.strategies.glob("*.py")):
        module_name = f"backproof_user_{path.stem}"
        try:
            spec = importlib.util.spec_from_file_location(module_name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
        except Exception as e:  # a broken user file must not hide the others
            errors[path.name] = f"{type(e).__name__}: {e}"
            continue
        for name, obj in inspect.getmembers(module, inspect.isclass):
            if issubclass(obj, Strategy) and obj.__module__ == module_name:
                if name in found:
                    errors[path.name] = f"strategy name {name} is already used in {where[name]}: rename one of them"
                    if twice is not None:
                        twice.setdefault(name, [where[name]]).append(path.name)
                else:
                    found[name], where[name] = obj, path.name
    for path in sorted(ws.strategies.glob("*.rules.json")):  # strategies without code
        try:
            from backproof import rules
            obj = rules.load_file(path)
        except Exception as e:  # a broken file must never hide the others
            errors[path.name] = str(e) if isinstance(e, UsageError) else f"{type(e).__name__}: {e}"
            continue
        if obj.__name__ in found:
            errors[path.name] = f"strategy name {obj.__name__} is already used in {where[obj.__name__]}: rename one of them"
        else:
            found[obj.__name__], where[obj.__name__] = obj, path.name
    return found, errors


def load_classes(ws, base):
    """The classes defined in the strategies folder that derive from `base` (for example a hyperopt loss of your own)."""
    found = {}
    for path in sorted(ws.strategies.glob("*.py")):
        module_name = f"backproof_user_{path.stem}"
        try:
            spec = importlib.util.spec_from_file_location(module_name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
        except Exception:
            continue  # `list-strategies` says which file does not load
        for name, obj in inspect.getmembers(module, inspect.isclass):
            if issubclass(obj, base) and obj is not base and obj.__module__ == module_name:
                found[name] = obj
    return found


STORED = "written_by"


def stored_file(ws, name):
    return ws.strategies / f"{name}.json"


def _stored(ws, name):
    path = stored_file(ws, name)
    if not path.is_file():
        return None, {}, {}
    try:
        saved = json.loads(path.read_text("utf-8"))
        return path, dict(saved.get("params") or {}), dict(saved.get("exits") or {})
    except (ValueError, AttributeError, TypeError):
        raise UsageError(f"{path.name} is not a file written by `hyperopt`: delete it or fix it") from None


def with_stored_parameters(ws, cls):
    """`strategies/<Name>.json`, written by `hyperopt` (Freqtrade does the same): its parameters become the defaults of the strategy. What you type still wins.
    Its exits apply in the multi-pair modes only (`stored_exits`)."""
    path, params, _ = _stored(ws, cls.__name__)
    if path is None or not params:
        return cls
    unknown = [k for k in params if k not in cls.params]
    if unknown:
        raise UsageError(f"{path.name} sets {', '.join(unknown)}, which {cls.__name__} no longer has: delete the file or run `hyperopt` again")
    print(f"note: using the settings saved in {path.name} (its parameters here; its exits and open-trades limit in the multi-pair modes). Delete the file to go back to the strategy's own.", file=sys.stderr)
    patched = type(cls.__name__, (cls,), {"params": {**cls.params, **params}})
    patched.__module__ = cls.__module__
    return patched


def stored_exits(ws, cls):
    path, _, exits = _stored(ws, cls.__name__)
    return exits


def get(ws, name):
    twice = {}
    found, errors = load_all(ws, twice)
    if name is None:
        raise UsageError(f"which strategy? add -s NAME. Available: {', '.join(found) or 'none'} (`backproof list-strategies` describes them; "
                         "`backproof build-strategy` makes one)")
    if name in twice:
        raise UsageError(f"{name} is defined in {' and '.join(twice[name])}: rename one, so that it is clear which one runs")
    if name not in found:
        extra = "".join(f"\n  {file}: {why}" for file, why in errors.items())
        close = difflib.get_close_matches(name, list(found), n=1, cutoff=0.6) or [n for n in found if n.lower() == name.lower()]
        guess = f" Did you mean {close[0]}?" if close else ""
        raise UsageError(f"unknown strategy {name!r}.{guess} Available: {', '.join(found) or 'none'}{extra}")
    return with_stored_parameters(ws, found[name])


TEMPLATE = '''"""{name}: describe the idea in one sentence."""
from collections import deque

from backproof.strategy import Strategy


class {name}(Strategy):
    params = {{"lookback": 20}}
    grid = {{"lookback": [10, 20, 40, 60]}}

    def setup(self):
        self.closes = deque(maxlen=self.p["lookback"] + 1)

    def on_bar(self, bar):
        self.closes.append(bar.close)
        if len(self.closes) < self.closes.maxlen:
            return 0.0
        return 1.0 if self.closes[-1] > self.closes[0] else 0.0
'''


def new(ws, name):
    if not re.fullmatch(r"[A-Z][A-Za-z0-9]{1,60}", name):
        raise UsageError("a strategy name is written like MyStrategy (letters and digits, capital first)")
    if name in load_all(ws)[0]:
        raise UsageError(f"{name} already exists")
    ws.strategies.mkdir(exist_ok=True)
    path = ws.strategies / f"{name.lower()}.py"
    if path.exists():
        raise UsageError(f"{path} already exists")
    path.write_text(TEMPLATE.format(name=name), "utf-8")
    return path
