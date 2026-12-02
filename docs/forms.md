# One form for backtest, hyperopt, trade and ai

The same fields appear in four places: the command line, the questions of `backproof form`, the web page and the `form-spec` command.
A value comes from, strongest first: **what you typed on the command line**, your answer to a question or the web field, the strategy (its
`timeframe`, exits and parameters), `backproof.json`, the built-in default. Only what you set yourself is written into the command.

## Straight from the terminal (no question)
```
backproof backtest -s SmaCross --pairs BTC/USDT ETH/USDT --timeframe 1h --timerange 20240101-20240601
```
Anything you leave out follows the strategy, then `backproof.json`.

## With questions
```
backproof form backtest -s SmaCross          # asks the open fields: pairs, timeframe, period, stake, open trades
backproof form hyperopt -s SmaCross --epochs 200
backproof form ai                            # backtest of the AdaptiveModel strategy; its parameters with --param NAME=VALUE
backproof form trade -s SmaCross             # asks, among others, whether it is REAL MONEY (the default is the test network)
```
Press Enter to keep the default shown in brackets (it says where it comes from). `--all` asks every field, `--print` only shows the command,
`--no-ask` skips the questions. Without a terminal, nothing is asked and the command runs with what it was given. The command is printed before it runs,
so you can copy it and write it yourself next time.

## On the web page
The "Strategy form" card has the same fields; empty ones show their default as a hint. **Run** starts backtest, hyperopt or ai; **Show the command**
gives the text, and for `trade` that is all the page does: it never starts a trade and cannot set `--live`.
