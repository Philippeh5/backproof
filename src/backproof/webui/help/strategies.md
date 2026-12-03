# Building a strategy without code

A strategy is a list of **indicators** (measures computed from the prices) and **conditions** (when to buy and when to leave). You write them in the *Build a strategy* page; backproof saves them as a small data file (`strategies/<Name>.rules.json`). The file is never run as code, so nothing you type can harm your machine.

## Indicators

| Indicator | What it measures |
|---|---|
| sma, ema | The average price over the last N bars (the second one gives more weight to recent bars). |
| rsi | How strong the recent rises were compared with the falls, from 0 to 100. Low = sold off, high = stretched. |
| atr | The size of a typical move. Useful to compare the size of a move with the usual one. |
| highest, lowest | The highest or lowest price of the last N bars. |
| roc | The change in percent over N bars. |
| stddev | How much the price moves around its average (volatility). |
| volume_sma | The average traded volume. |
| macd | The gap between a fast and a slow average, with a signal line and a histogram. |
| bbands | A band around the average, two standard deviations wide by default. |

The *source* of an indicator is the price it looks at (close by default); it can also be another indicator, for example an average of the RSI.

## Conditions

A condition compares two things: a price (open, high, low, close, volume), an indicator, or a number. The comparisons are *is above*, *is below*, *is at least*, *is at most*, **crosses above** and **crosses below**. A cross happens on the bar where the comparison changes.

Put several conditions together with **all** (every one must hold) or **any** (one is enough).

## When the trade happens

Everything is decided when a bar closes. The trade starts at the **next bar's open**, which is what you could really do. Add a *stop loss* (leave when the price falls by that share) and a *profit target* to limit the damage and take the gains.

## When: the time of the bar

Besides prices and indicators, a condition can use the **hour** (0 to 23, UTC), the **weekday** (0 is Monday, 6 is Sunday), the **day** of the month and the **month**. For example, "hour is at least 8" and "hour is below 20" together (all of them) keep a strategy out of the night; "weekday is below 5" keeps it out of weekends.

## Examples

- *Averages cross*: buy when the fast average crosses above the slow one; leave when it crosses back.
- *Buy the dip in an uptrend*: RSI below 30 and the close above its 200-bar average; leave when RSI is above 60.
- *Breakout*: buy a new 20-bar high; leave under the 10-bar low.

## After saving

The numbers (periods and values in conditions) become the **parameters** of your strategy. Hyperopt can search around them, and `--param name=value` changes one in a run. Always run **Validate**: a rule that looks good on one period is often luck.
