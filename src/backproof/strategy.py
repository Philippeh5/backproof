"""Writing a strategy, and loading the ones in the user directory.

Loading a strategy file EXECUTES it. Only load files you wrote or have read.
"""
import importlib.util
import inspect
import math
import re
import sys

from backproof.workspace import UsageError


class Strategy:
    """Subclass this. `params` are the defaults, `grid` the values `optimize` may try."""

    params: dict = {}
    grid: dict = {}
    multi = False  # True for backproof.multi.MultiStrategy
    stop_loss = None  # e.g. 0.05: leave when the price moves 5% against the entry
    take_profit = None  # e.g. 0.02: leave when it moves 2% in favour

    def __init__(self, **overrides):
        unknown = set(overrides) - set(self.params)
        if unknown:
            raise UsageError(f"{type(self).__name__} has no parameter {', '.join(sorted(unknown))}; it has: {', '.join(self.params) or 'none'}")
        self.p = {**self.params, **overrides}
        self.setup()
        for name in ("stop_loss", "take_profit"):
            level = getattr(self, name)
            if level is not None and not (math.isfinite(level) and level >= 0):
                raise ValueError(f"{name} is a fraction of the entry price such as 0.05, or None; got {level}")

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
    return found, errors


def get(ws, name):
    twice = {}
    found, errors = load_all(ws, twice)
    if name in twice:
        raise UsageError(f"{name} is defined in {' and '.join(twice[name])}: rename one, so that it is clear which one runs")
    if name not in found:
        extra = "".join(f"\n  {file}: {why}" for file, why in errors.items())
        raise UsageError(f"unknown strategy {name!r}. Available: {', '.join(found) or 'none'}{extra}")
    return found[name]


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
