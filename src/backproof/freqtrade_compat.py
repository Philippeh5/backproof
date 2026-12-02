"""Strategies written the Freqtrade way run here: `class MyStrategy(IStrategy)` with `populate_indicators`, `populate_entry_trend` and
`populate_exit_trend` on a dataframe, the `enter_long` / `exit_long` columns, `minimal_roi`, `stoploss`, `trailing_*`, `timeframe`,
`startup_candle_count`, and the hyperopt parameters (`IntParameter`, `DecimalParameter`, `CategoricalParameter`, `BooleanParameter`, read with `.value`).

This is our own code written from Freqtrade's documentation. A strategy file that starts with `from freqtrade.strategy import IStrategy`
loads unchanged, because `freqtrade.strategy` is provided here when Freqtrade itself is not installed. What backproof does not run is refused by name, never ignored
(custom_stoploss, custom_exit, confirm_trade_entry, leverage, informative pairs...): see docs/freqtrade-strategies.md.
"""
import sys
import types

import numpy as np
import pandas as pd

from backproof.strategy import Strategy

REFUSED_METHODS = ("custom_stoploss", "custom_exit", "custom_stake_amount", "custom_entry_price", "custom_exit_price", "confirm_trade_entry",
                   "confirm_trade_exit", "adjust_trade_position", "leverage", "bot_loop_start", "informative_pairs", "order_filled")


class Parameter:
    """A hyperopt parameter: `.value` is the one in use (the default, or the one a search or `--param` chose)."""

    kind = float

    def __init__(self, default=None, space="buy", optimize=True, load=True, **_):
        self.default, self.space, self.optimize, self.value = default, space, optimize, default

    def candidates(self):
        raise NotImplementedError

    def copy(self, value):
        other = type(self).__new__(type(self))
        other.__dict__.update(self.__dict__)
        other.value = value
        return other


class IntParameter(Parameter):
    kind = int

    def __init__(self, low, high=None, *, default=None, **kw):
        if high is None:  # IntParameter([low, high], ...)
            low, high = low
        super().__init__(default if default is not None else low, **kw)
        self.low, self.high = int(low), int(high)

    def candidates(self):
        step = max((self.high - self.low) // 8, 1)
        return sorted({*range(self.low, self.high + 1, step), self.default})


class DecimalParameter(Parameter):
    def __init__(self, low, high=None, *, default=None, decimals=3, **kw):
        if high is None:
            low, high = low
        super().__init__(default if default is not None else low, **kw)
        self.low, self.high, self.decimals = float(low), float(high), decimals

    def candidates(self):
        return sorted({round(float(v), self.decimals) for v in np.linspace(self.low, self.high, 7)} | {self.default})


class CategoricalParameter(Parameter):
    kind = str

    def __init__(self, categories, *, default=None, **kw):
        super().__init__(default if default is not None else categories[0], **kw)
        self.categories = list(categories)

    def candidates(self):
        return list(self.categories)


class BooleanParameter(CategoricalParameter):
    kind = bool

    def __init__(self, *, default=None, **kw):
        super().__init__([True, False], default=default, **kw)


def _kind(value):
    return bool if isinstance(value, bool) else int if isinstance(value, int) else float if isinstance(value, float) else str


class IStrategy(Strategy):
    INTERFACE_VERSION = 3
    can_short = False
    startup_candle_count = 0
    process_only_new_candles = True
    use_exit_signal = True
    exit_profit_only = False
    ignore_roi_if_entry_signal = False
    use_custom_stoploss = False
    order_types = None
    order_time_in_force = None
    protections = None  # a property returning [{"method": "CooldownPeriod", "stop_duration_candles": 2}, ...] (docs/freqtrade-strategies.md)
    entry_event = True

    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        found = {n: v for n, v in vars(cls).items() if isinstance(v, Parameter)}
        if found:
            cls.params = {**cls.params, **{n: v.default for n, v in found.items()}}
            cls.grid = {**cls.grid, **{n: v.candidates() for n, v in found.items() if v.optimize and v.space in ("buy", "sell", "enter", "exit")}}

    def setup(self):
        for name in REFUSED_METHODS:
            if name in vars(type(self)) or any(name in vars(c) for c in type(self).__mro__ if c not in (IStrategy, Strategy, object) and c is not type(self)):
                raise ValueError(f"{name}: backproof does not run this Freqtrade callback; it is refused rather than ignored (docs/freqtrade-strategies.md)")
        for name, why in (("exit_profit_only", self.exit_profit_only), ("ignore_roi_if_entry_signal", self.ignore_roi_if_entry_signal), ("use_custom_stoploss", self.use_custom_stoploss)):
            if why:
                raise ValueError(f"{name} = True: backproof does not run this Freqtrade setting; it is refused rather than ignored")
        for name, declared in {n: v for c in reversed(type(self).__mro__) for n, v in vars(c).items() if isinstance(v, Parameter)}.items():
            value = self.p[name]
            setattr(self, name, declared.copy(declared.kind(value) if declared.kind is not str and not isinstance(value, declared.kind) else value))
        self.wanted, self.entry_signal, self.where = None, None, None

    def prepare(self, prices):
        frame = prices.copy()
        frame.index.name = "date"
        frame = frame.reset_index()
        meta = {"pair": "UNKNOWN"}
        frame = self.populate_indicators(frame, meta)
        frame = self.populate_entry_trend(frame, meta) if hasattr(self, "populate_entry_trend") else self.populate_buy_trend(frame, meta)
        frame = self.populate_exit_trend(frame, meta) if hasattr(self, "populate_exit_trend") else self.populate_sell_trend(frame, meta)
        col = lambda *names: next((frame[n].fillna(0).to_numpy() for n in names if n in frame.columns), np.zeros(len(frame)))
        enter, leave = col("enter_long", "buy") > 0, col("exit_long", "sell") > 0
        enter_s, leave_s = (col("enter_short") > 0, col("exit_short") > 0) if self.can_short else (np.zeros(len(frame), bool), np.zeros(len(frame), bool))
        state, wanted = 0, np.zeros(len(frame))
        for i in range(self.startup_candle_count, len(frame)):
            if state == 1 and self.use_exit_signal and leave[i]:
                state = 0
            elif state == -1 and self.use_exit_signal and leave_s[i]:
                state = 0
            elif state == 0:
                state = 1 if enter[i] and not leave[i] else -1 if enter_s[i] and not leave_s[i] else 0
            wanted[i] = state
        # Freqtrade opens a trade on the bar of an entry signal only: after a stop or the roi table closed one, the next entry signal opens the next
        signal = (enter & ~leave) | (enter_s & ~leave_s)
        signal[: self.startup_candle_count] = False
        self.wanted, self.entry_signal = wanted, signal
        self.where = {date: i for i, date in enumerate(prices.index)}

    def on_bar(self, bar):
        i = self.where[bar.date]
        self.entry_event = bool(self.entry_signal[i])
        return float(self.wanted[i])

    # Freqtrade's own method names, so that a strategy can call them
    def populate_indicators(self, dataframe, metadata):
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        return dataframe


def install_shim():
    """`from freqtrade.strategy import IStrategy` works when Freqtrade is not installed: the names come from here."""
    if "freqtrade" in sys.modules and not getattr(sys.modules["freqtrade"], "_backproof", False):
        return
    try:
        import importlib.util
        if importlib.util.find_spec("freqtrade") is not None and "freqtrade" not in sys.modules:
            return  # the real one is installed: strategies written for it import it (and cannot run here)
    except (ImportError, ValueError):
        pass
    top, strat = types.ModuleType("freqtrade"), types.ModuleType("freqtrade.strategy")
    top._backproof = True
    for name in ("IStrategy", "IntParameter", "DecimalParameter", "CategoricalParameter", "BooleanParameter", "Parameter"):
        setattr(strat, name, globals()[name])
    top.strategy = strat
    sys.modules["freqtrade"], sys.modules["freqtrade.strategy"] = top, strat
