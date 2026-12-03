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
`custom_exit_price` (an exit at a chosen price),
`leverage`, `bot_loop_start`, `order_filled`; the settings `exit_profit_only`, `ignore_roi_if_entry_signal`.
Other TA-Lib functions, `pandas_ta` and `technical` are not provided: install them yourself, or compute the indicator with pandas.

Numbers will not match Freqtrade to the cent: fills inside a bar differ in places (docs/freqtrade-parity.md). The look-ahead check still applies: a
`shift(-1)` in `populate_indicators` is caught by `validate`.

## Callbacks that run
- `custom_stoploss(pair, trade, current_time, current_rate, current_profit, after_fill)` with `use_custom_stoploss = True`: called at the **open** of each bar of an open trade
  (`current_rate` is that open); the value is the distance from `current_rate` (-0.05: a stop 5% below, above for a short). The stop applies inside that bar and **only tightens**;
  the `stoploss` of the strategy and the trailing settings still apply, the nearest wins. `after_fill` is always False here.
- `custom_exit(pair, trade, current_time, current_rate, current_profit)`: called at the **close** of each bar; a text (or True) leaves at the next open, with that text as the reason.
- `trade` has `pair, is_short, open_rate, open_date, open_date_utc, stake_amount, amount, enter_tag, max_rate, min_rate, stop_loss, trade_duration (minutes), calc_profit_ratio(rate), calc_profit(rate)`.
  `current_profit` is before fees. These timings are ours, written from the documentation: figures will differ a little from Freqtrade's.
- `enter_tag` / `exit_tag` columns end up on each trade, in the export and in a table of the report; `metadata["pair"]` is the pair.

## Confirming and sizing trades
- `confirm_trade_entry(pair, order_type, amount, rate, time_in_force, current_time, entry_tag, side)`: False cancels that entry (counted as "refused"); called when the entry would open.
- `confirm_trade_exit(pair, trade, order_type, amount, rate, time_in_force, exit_reason, current_time)`: False keeps the trade open, and the exit is asked again at the next bar.
  **Not called for stop-loss exits** (`stop_loss`, `trailing_stop_loss`): a stop cannot be refused.
- `custom_stake_amount(pair, current_time, current_rate, proposed_stake, min_stake, max_stake, leverage, entry_tag, side)`: the stake of the entry; 0 is no trade, None keeps the proposal, it never exceeds the cash.
Orders in the backtest are market orders at the open, so `order_type` is `"market"` and `time_in_force` `"GTC"`.

## Limit entries
`custom_entry_price(pair, trade, current_time, proposed_rate, entry_tag, side)` makes the entry a limit order: the price is looked at when the entry would open (`trade` is None; `proposed_rate` is the open of the bar).
It fills at the open if the price is at or above it (for a buy), at the price if the bar's low reaches it, and not at all otherwise (counted as "limit entries the price never reached"; an entry signal is a single event, so it is gone). A limit fill has no slippage.
**Not run by `trade` yet**: the live price comes from `entry_pricing` ([live-trading.md](live-trading.md)); the live bot refuses a strategy that defines it.

## Adding to and cutting a position
`position_adjustment_enable = True` and `adjust_trade_position(trade, current_time, current_rate, current_profit, min_stake, max_stake, current_entry_rate, current_exit_rate, current_entry_profit, current_exit_profit)`:
looked at the **close** of each bar; a positive number is a stake to add at the next open (limited by the cash; `max_entry_position_adjustment` caps how many), a negative one is a stake worth of the position to sell
(a cut leaves a closed trade of its own, reason `partial_exit`, and the rest goes on; a cut of everything is an exit). The entry price of `trade` becomes the average. Returning `(stake, "tag")` sets the tag.
**Not run by `trade` yet**: the live bot refuses a strategy that adjusts positions. Backtest, validate, hyperopt and paper run it. `current_profit` is before fees.

## Other pairs and bar lengths
`@informative("1d")` on a `populate_indicators_1d` method, `informative_pairs()`, `self.dp.get_pair_dataframe(pair, timeframe)` and `merge_informative_pair(...)` work as in Freqtrade:
the extra columns arrive as `rsi_1d`, or `btc_usdt_rsi_1d` for another asset (`asset="BTC/{stake}"`, `fmt=` to change the names). The tables are read from your stored data
(`download-data` the extra pairs and bar lengths first; in `trade` they are refreshed with the pair). **No look-ahead:** an informative candle is visible to main candles that open at
or after its close, one candle more cautious than Freqtrade for some combinations. Reading `self.dp` data directly is your responsibility: `validate` cuts only the main table.

## Pairlists
`pairlists` in `backproof.json`, as in Freqtrade: one list maker, then filters.
```json
"pairlists": [{"method": "VolumePairList", "number_assets": 10, "lookback_days": 7, "refresh_period": 86400},
              {"method": "AgeFilter", "min_days_listed": 30}, {"method": "PriceFilter", "min_price": 0.01}]
```
List makers: `StaticPairList`, `VolumePairList` (volume x close over the lookback; `min_value`, `number_assets`), `PercentChangePairList` (`min_value`, `max_value`, `sort_direction`).
Filters: `AgeFilter`, `PriceFilter` (`min_price`, `max_price`), `RangeStabilityFilter`, `VolatilityFilter`, `OffsetFilter`, `ShuffleFilter`. The candidates are the pairs you give with
`--pairs` (or the whitelist): the list picks among them at each date from the candles closed before it, so a backtest does not know the future. `backtest`, `validate` and `hyperopt` apply it
with `--enable-dynamic-pairlist`; `paper` and `trade` always. Only new entries are limited: an open trade goes on when its pair leaves the list. Plugins that need the live exchange
(`SpreadFilter`, `PrecisionFilter`, `DelistFilter`, `FullTradesFilter`, `MarketCapPairList`, `PerformanceFilter`, `RemotePairList`, `ProducerPairList`, `CrossMarketPairList`) are refused by name.
The order of the list does not rank entries: slots go in the order of your `--pairs`.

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
