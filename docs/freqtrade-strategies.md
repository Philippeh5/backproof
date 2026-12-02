# Strategies written the Freqtrade way

A strategy file written for Freqtrade runs here in the multi-pair modes (`backtest --pairs`, `validate --pairs`, `hyperopt`, `paper`, `trade`).
The code is our own, written from Freqtrade's documentation; Freqtrade is not needed and, if installed, is not used.

```python
from pandas import DataFrame
from freqtrade.strategy import IStrategy, IntParameter     # provided by backproof when Freqtrade is not installed
import talib.abstract as ta                                  # provided too (SMA, EMA, RSI, ATR, MACD, BBANDS) when TA-Lib is not installed

class MyStrategy(IStrategy):
    timeframe = "1h"
    minimal_roi = {"0": 0.10, "120": 0.04}
    stoploss = -0.10
    startup_candle_count = 30
    buy_rsi = IntParameter(10, 40, default=30, space="buy")

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        return dataframe

    def populate_entry_trend(self, dataframe, metadata):
        dataframe.loc[dataframe["rsi"] < self.buy_rsi.value, "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe, metadata):
        dataframe.loc[dataframe["rsi"] > 70, "exit_long"] = 1
        return dataframe
```

Put the file in `strategies/`. The parameters become `--param buy_rsi=25` and the search space of `hyperopt` (`--spaces buy`).

## What is the same
Signals on the closed candle, trade opened at the next open; `enter_long` / `exit_long` (and `enter_short` / `exit_short` with `can_short = True`, on futures);
an entry on the bar of the entry signal only (after a stop or the ROI table, the next entry signal opens the next trade); an exit signal and an entry signal on the same
bar open nothing; `startup_candle_count`; `timeframe`; `minimal_roi`, `stoploss`, `trailing_stop*` (docs/backtesting.md); `use_exit_signal`; the version-2 names
`populate_buy_trend` / `populate_sell_trend` and the `buy` / `sell` columns.

## What is not run (refused by name, never ignored)
`custom_stoploss`, `custom_exit`, `custom_stake_amount`, `custom_entry_price`, `custom_exit_price`, `confirm_trade_entry`, `confirm_trade_exit`, `adjust_trade_position`,
`leverage`, `bot_loop_start`, `informative_pairs`, `order_filled`; the settings `exit_profit_only`, `ignore_roi_if_entry_signal`, `use_custom_stoploss`.
The `metadata["pair"]` is not filled yet. Other TA-Lib functions, `pandas_ta` and `technical` are not provided: install them yourself, or compute the indicator with pandas.

Numbers will not match Freqtrade to the cent: fills inside a bar differ in places (docs/freqtrade-parity.md). The look-ahead check still applies: a
`shift(-1)` in `populate_indicators` is caught by `validate`.

## Protections
A strategy lists them as Freqtrade does:
```python
@property
def protections(self):
    return [{"method": "CooldownPeriod", "stop_duration_candles": 2},
            {"method": "StoplossGuard", "lookback_period_candles": 24, "trade_limit": 2, "stop_duration_candles": 12, "only_per_pair": False},
            {"method": "MaxDrawdown", "lookback_period_candles": 48, "trade_limit": 4, "stop_duration_candles": 24, "max_allowed_drawdown": 0.2},
            {"method": "LowProfitPairs", "lookback_period_candles": 72, "trade_limit": 2, "stop_duration_candles": 12, "required_profit": 0.0}]
```
`backtest`, `validate` and `hyperopt` apply them only with `--enable-protections` (as in Freqtrade); `paper` and `trade` always. A lock ends at the next candle after
its end. Give the durations and `trade_limit` yourself: the defaults of Freqtrade are not assumed. Not run, and refused: `only_per_side`, `unlock_at`. `MaxDrawdown`'s
`ratios` mode is our reading of the documentation (sum of the profit ratios), `equity` compounds them; neither is checked against Freqtrade's figures.
