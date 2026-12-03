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

REFUSED_METHODS = ("custom_entry_price", "custom_exit_price", "leverage", "bot_loop_start", "bot_start", "order_filled", "custom_roi",
                   "check_entry_timeout", "check_exit_timeout", "adjust_order_price", "adjust_entry_price", "adjust_exit_price", "plot_annotations")


CONTEXT = {"load": None, "timeframe": None, "pairs": ()}


def set_context(load, timeframe, pairs=()):
    """`load(pair, timeframe)` gives a stored price table; the run's bar length and pairs, for `self.dp` and the informative decorator."""
    CONTEXT.update(load=load, timeframe=timeframe, pairs=tuple(pairs))


class DataProvider:
    """`self.dp` of a strategy: the stored candles of other pairs and bar lengths (read only)."""
    runmode = "backtest"

    def get_pair_dataframe(self, pair, timeframe=None, candle_type=""):
        if CONTEXT["load"] is None:
            raise ValueError("self.dp has no data source in this command")
        frame = CONTEXT["load"](pair, timeframe or CONTEXT["timeframe"])
        frame = frame.copy()
        frame.index.name = "date"
        return frame.reset_index()

    ohlcv = get_pair_dataframe

    def current_whitelist(self):
        return list(CONTEXT["pairs"])


def merge_informative_pair(dataframe, informative, timeframe, timeframe_inf, ffill=True, append_timeframe=True, date_column="date", suffix=None):
    """Merge a slower or faster table into the main one without looking ahead: an informative candle is visible to the main candles that open at or after its close
    (its open plus its length), so the value seen is always of a finished candle. This is a little more cautious than Freqtrade for some bar lengths."""
    from backproof import ids
    inf = informative.copy()
    inf["date_merge"] = inf[date_column] + ids.step(timeframe_inf)
    tag = f"_{suffix}" if suffix else f"_{timeframe_inf}" if append_timeframe else ""
    inf.columns = [c if c == "date_merge" else f"{c}{tag}" for c in inf.columns]
    if ffill:
        out = pd.merge_asof(dataframe.sort_values(date_column), inf.sort_values("date_merge"), left_on=date_column, right_on="date_merge", direction="backward")
    else:
        out = dataframe.merge(inf, how="left", left_on=date_column, right_on="date_merge")
    return out.drop(columns="date_merge")


def informative(timeframe, asset="", fmt=None, ffill=True):
    """`@informative("1h")` on a `populate_indicators_*` method: it receives the table of that bar length (of `asset`, default the pair itself) and its columns are merged
    into the main table as `{column}_{timeframe}` (`{base}_{quote}_{column}_{timeframe}` for another asset)."""
    def mark(function):
        function._informative = (timeframe, asset, fmt, ffill)
        return function
    return mark


class Parameter:
    """A hyperopt parameter: `.value` is the one in use (the default, or the one a search or `--param` chose)."""

    kind = float

    def __init__(self, default=None, space="buy", optimize=True, load=True, **_):
        self.default, self.space, self.optimize, self.value = default, space, optimize, default

    def candidates(self):
        raise NotImplementedError

    @property
    def range(self):
        """The values a search may try (Freqtrade's `.range`, for strategies written to compute their indicators for every value)."""
        return self.candidates() if self.optimize else [self.value]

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


class RealParameter(DecimalParameter):
    """A decimal range without a fixed number of decimals."""

    def __init__(self, low, high=None, *, default=None, **kw):
        super().__init__(low, high, default=default, decimals=8, **kw)

    def candidates(self):
        return sorted({round(float(v), 6) for v in np.linspace(self.low, self.high, 9)} | {self.default})


class BooleanParameter(CategoricalParameter):
    kind = bool

    def __init__(self, *, default=None, **kw):
        super().__init__([True, False], default=default, **kw)


def _kind(value):
    return bool if isinstance(value, bool) else int if isinstance(value, int) else float if isinstance(value, float) else str


class TradeView:
    """What a callback sees of an open trade: the usual fields of Freqtrade's Trade object (read only)."""

    def __init__(self, pair, t, now):
        self.pair, self.is_short, self.open_rate = pair, t["side"] < 0, t["entry"]
        self.open_date = self.open_date_utc = t["date"]
        self.stake_amount, self.amount, self.enter_tag = t["stake"], t["units"], t.get("tag")
        self.max_rate, self.min_rate = t.get("hi", t["entry"]), t.get("lo", t["entry"])
        self.stop_loss = t.get("cstop")
        self.nr_of_successful_entries, self.nr_of_successful_exits, self.is_open = 1 + t.get("adds", 0), t.get("cuts", 0), True
        self.trade_duration = int((now - t["date"]) / pd.Timedelta(minutes=1))
        self._side = t["side"]

    def calc_profit_ratio(self, rate):
        return self._side * (rate / self.open_rate - 1)

    def calc_profit(self, rate):
        return self._side * self.amount * (rate - self.open_rate)


class IStrategy(Strategy):
    INTERFACE_VERSION = 3
    can_short = False
    startup_candle_count = 0
    process_only_new_candles = True
    use_exit_signal = True
    position_adjustment_enable = False  # adjust_trade_position(...) then adds to (positive stake) or cuts (negative stake) an open trade
    max_entry_position_adjustment = -1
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
            cls.grid = {**cls.grid, **{n: v.candidates() for n, v in found.items() if v.optimize and v.space in ("buy", "sell", "enter", "exit", "protection")}}
            cls.param_spaces = {**getattr(cls, "param_spaces", {}), **{n: v.space for n, v in found.items()}}

    @property
    def dp(self):
        return DataProvider()

    def setup(self):
        for name in REFUSED_METHODS:
            if name in vars(type(self)) or any(name in vars(c) for c in type(self).__mro__ if c not in (IStrategy, Strategy, object) and c is not type(self)):
                raise ValueError(f"{name}: backproof does not run this Freqtrade callback; it is refused rather than ignored (docs/freqtrade-strategies.md)")
        if self.use_custom_stoploss and not hasattr(self, "custom_stoploss"):
            raise ValueError("use_custom_stoploss = True needs a custom_stoploss method")
        for name, why in (("exit_profit_only", self.exit_profit_only), ("ignore_roi_if_entry_signal", self.ignore_roi_if_entry_signal)):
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
        meta = {"pair": getattr(self, "pair", "UNKNOWN")}
        frame = self._merge_informatives(frame, meta["pair"])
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
        self.enter_tags = frame["enter_tag"].to_numpy() if "enter_tag" in frame.columns else None
        self.exit_tags = frame["exit_tag"].to_numpy() if "exit_tag" in frame.columns else None
        self.where = {date: i for i, date in enumerate(prices.index)}

    def on_bar(self, bar):
        i = self.where[bar.date]
        self.entry_event = bool(self.entry_signal[i])
        pick = lambda tags: None if tags is None or not isinstance(tags[i], str) else tags[i]
        self.enter_tag_now, self.exit_tag_now = pick(self.enter_tags), pick(self.exit_tags)
        return float(self.wanted[i])

    def needed_data(self, pairs):
        """{(pair, bar length)} of the other tables this strategy reads (informative pairs and `@informative` methods), for the live loop to keep them fresh."""
        found = set()
        if hasattr(self, "informative_pairs"):
            found |= {(item[0], item[1]) for item in self.informative_pairs() or []}
        for pair in pairs:
            quote = pair.split("/")[-1].split(":")[0]
            for name in dir(type(self)):
                spec = getattr(getattr(type(self), name, None), "_informative", None)
                if spec:
                    found.add(((spec[1].format(stake=quote) if spec[1] else pair), spec[0]))
        return found

    def _merge_informatives(self, frame, pair):
        """`informative_pairs()` (checked) and every `@informative` method, merged before `populate_indicators`."""
        from backproof import ids
        main = self.timeframe or CONTEXT["timeframe"]
        if hasattr(self, "informative_pairs"):
            for item in self.informative_pairs() or []:
                self.dp.get_pair_dataframe(item[0], item[1])  # fails early, with the name of what is missing
        quote = pair.split("/")[-1].split(":")[0]
        for name in sorted(dir(type(self))):
            function = getattr(type(self), name, None)
            spec = getattr(function, "_informative", None)
            if spec is None:
                continue
            tf, asset, fmt, ffill = spec
            other = asset.format(stake=quote) if asset else pair
            inf = getattr(self, name)(self.dp.get_pair_dataframe(other, tf), {"pair": other})
            base_, _, q_ = other.partition("/")
            template = fmt or ("{column}_{timeframe}" if other == pair else "{base}_{quote}_{column}_{timeframe}")
            inf = inf.rename(columns={c: template.format(column=c, timeframe=tf, base=base_.lower(), quote=q_.split(":")[0].lower(), asset=other, stake=quote)
                                      for c in inf.columns if c != "date"})
            frame = merge_informative_pair(frame, inf, main, tf, ffill=ffill, append_timeframe=False)
        return frame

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
    for name in ("IStrategy", "IntParameter", "DecimalParameter", "CategoricalParameter", "BooleanParameter", "RealParameter", "Parameter", "informative", "merge_informative_pair"):
        setattr(strat, name, globals()[name])
    top.strategy = strat
    sys.modules["freqtrade"], sys.modules["freqtrade.strategy"] = top, strat
