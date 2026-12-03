# Running a backtest

A backtest replays your strategy on stored prices as if you had traded it, with fees and slippage. Use the *Run a backtest* page: it asks, step by step, what to trade, which strategy and which settings, then shows the command it will run so you can type it yourself next time.

## The steps

1. **Data.** Candles must be stored before a run. *Download data* fetches them (public candles, no key). More history means more trades to judge.
2. **Strategy and pairs.** The strategy is yours (built here, or a file in `strategies/`); the pairs are the markets it trades. With several pairs, trades share a limit on open trades.
3. **Settings.** Bar length, period, money per trade, number of open trades. Empty fields follow the strategy, then your saved settings.
4. **Check and run.** The summary says exactly what will run. *Validate* adds the checks against overfitting.

## Reading the report

- **Total return, Sharpe, max drawdown**: the headline figures. The drawdown is the worst fall from a peak; ask yourself if you could live through it.
- **Profit factor**: money won over money lost. Below 1 loses money.
- **Left by**: how trades ended (signal, stop, target, trailing stop).
- **Market**: what buying and holding did. A strategy that earns less than that did not add anything.

## Settings that change a result

- **Fees and slippage** are in `backproof.json`. Real costs are often higher than you hope.
- **Bar length**: shorter bars mean more trades and more cost.
- **Stop loss and targets**: in a backtest they trigger inside the bar in a fixed order (stop first when both could happen), which is cautious.

## The same thing in a terminal

`backproof form backtest` asks the questions; `backproof backtest -s MyStrategy --pairs BTC/USDT --timeframe 1h` runs it directly.
