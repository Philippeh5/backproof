# Start here

backproof tests a trading idea on past prices and then **tries to prove the result wrong**. A good backtest curve proves little; surviving the checks proves more.

## Three steps

1. **Settings.** Pick the exchange, the pairs and the bar length on the *Start* page. Nothing here can lose money.
2. **A strategy.** Open *Build a strategy*, pick an example or add your own conditions. No code: you choose what to look at and when to buy or leave.
3. **A backtest.** Open *Run a backtest*, answer the steps, press Run. The report shows the result and, with *Validate*, whether it holds up.

## What you get

- A backtest with fees and slippage, several pairs at once, stop loss, profit targets and trailing stops.
- **Validate**: eight checks against look-ahead bias, luck and overfitting. It says *Rejected* or *Not rejected*. "Not rejected" is not "profitable".
- Hyperopt: a search for better settings that keeps part of the data out of the search, so you see how the best result did on data it never saw.
- Paper trading and live trading on Binance spot (test network first), with Telegram notices. Live trading is started only from a terminal, never from this page.

## Good habits

- Start with a short list of pairs and a bar length you understand.
- Read *Validate* before looking at the profit.
- Test the idea on a period you did not use to design it.
- Real money only after weeks of paper or test-network trading, and only an amount you can lose.
