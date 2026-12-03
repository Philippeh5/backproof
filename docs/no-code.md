# Strategies without code

You can make a strategy from indicators and conditions, in the web page (*Build a strategy*), in a terminal (`backproof build-strategy`), or by writing a small JSON file. The result is
`strategies/<Name>.rules.json`: **data, never code**. It is checked when it is saved and read by a fixed engine, so nothing you type can run on your machine. A strategy made this way works
in every mode (backtest, validate, hyperopt, paper, trade) like one written in Python.

## The file

```json
{
  "name": "RsiDip",
  "description": "Buy a dip inside an uptrend",
  "timeframe": "1h",
  "stoploss": -0.08,
  "minimal_roi": {"0": 0.06},
  "indicators": [
    {"id": "rsi",   "type": "rsi", "period": 14},
    {"id": "trend", "type": "ema", "period": 200}
  ],
  "entry": {"match": "all", "conditions": [
    {"left": "rsi",   "op": "<", "right": 30},
    {"left": "close", "op": ">", "right": "trend"}
  ]},
  "exit": {"match": "any", "conditions": [
    {"left": "rsi", "op": ">", "right": 60}
  ]}
}
```

- `name`: letters, digits and `_`; the file is `<name>.rules.json`.
- `indicators`: up to 20. `id` is a short lowercase name; `type` is one of the list below; each type has its numbers (`period`...). `source` (optional) is a price or an earlier indicator.
- `entry` (required) and `exit` (optional): `match` is `all` or `any`; up to 12 conditions of `left op right`. A side is a price (`open high low close volume`), an indicator `id` (`id.output` for MACD and Bollinger), or a number.
- A side can also be the time of the bar, in UTC: `hour` (0 to 23), `weekday` (0 is Monday, 6 Sunday), `day` (of the month) or `month`. `{"left": "hour", "op": ">=", "right": 8}` and `{"left": "weekday", "op": "<", "right": 5}` limit when the strategy enters.
- `op`: `>`, `<`, `>=`, `<=`, `crosses_above`, `crosses_below`. A cross happens on the bar where the comparison changes.
- `stoploss`, `minimal_roi`, `trailing_stop*`: as in [backtesting.md](backtesting.md). Without an `exit`, only these close a trade.

## Indicators

| Type | Settings | Meaning |
|---|---|---|
| `sma`, `ema` | `period` | moving averages |
| `rsi` | `period` | relative strength index, 0 to 100 |
| `atr` | `period` | average true range |
| `highest`, `lowest` | `period` | highest high, lowest low (or of `source`) over the period |
| `roc` | `period` | rate of change, in percent |
| `stddev` | `period` | standard deviation of the price |
| `volume_sma` | `period` | average volume |
| `macd` | `fast`, `slow`, `signal` | outputs `line`, `signal`, `hist` |
| `bbands` | `period`, `deviations` | outputs `upper`, `middle`, `lower` |

The definitions follow TA-Lib's (moving average seeds, Wilder smoothing). Values before the first full window are empty and never trigger.

## Timing

Conditions are evaluated on the closed bar. The trade starts at the **next bar's open**; a stop or a profit target can close it inside a later bar. Entries happen on the bar of the signal only: after a stop, the next signal opens the next trade.

## Parameters and search

Every period and every number in a condition is a **parameter**: `fast_period`, `entry2_right`... (`list-strategies` shows them). `--param fast_period=12` changes one for a run, and `hyperopt --spaces buy` searches around them
(half to double the period, a few steps around a number). Run **validate** on what you find.

## Examples

`backproof build-strategy MyIdea --preset rsi_dip` saves an example under your name, ready to edit. The five examples are `sma_cross`, `rsi_dip`, `breakout`, `bollinger_reversion` and `macd_trend`.

## Limits

Long only (no shorts); no indicators of other pairs or bar lengths; no custom formulas. For those, write a Python strategy ([strategies.md](strategies.md), [freqtrade-strategies.md](freqtrade-strategies.md)).
