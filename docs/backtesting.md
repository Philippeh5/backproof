# Backtesting several pairs

```bash
backproof backtest -s SmaCross --pairs BTC/USDT ETH/USDT SOL/USDT --timeframe 1h --timerange 20250101- --max-open-trades 2 --stake-amount 1000
```

This mode runs one strategy on several pairs at once, with a limit on open trades and a stake per trade, the way Freqtrade's
`backtesting` does. A strategy is the same class as everywhere else; each pair gets its **own instance**, which sees only its own
bars. `validate` takes the same options and checks the account (see the end). Every sentence below is checked by a test.

## What a strategy says

`on_bar` returns an exposure as usual. In this mode only its sign counts: above 0 the pair is wanted **long**, below 0 **short**,
0 flat. The size of a trade is the stake, not the exposure. Shorts pay no funding or borrowing cost: results with shorts are optimistic
(the report says so when shorts were used).

A strategy may also set, as attributes: `stoploss` (negative, `-0.10` is ten percent against the entry), `minimal_roi`
(`{"0": 0.10, "60": 0.05, "120": 0}`: after that many minutes in the trade, leave when the profit reaches the value), and
`trailing_stop`, `trailing_stop_positive`, `trailing_stop_positive_offset`, `trailing_only_offset_is_reached`. `timeframe` gives
the strategy's bar length. These attributes are **refused** in every other command (`backtest` on one market, `validate`,
`stress`, `optimize`...), which do not apply them, so that their figures are never silently different.

## The order of events, bar after bar

1. **Orders decided at the previous close** are filled at this bar's open, with fee and slippage: first every exit (a signal that
   turned flat or to the other side), then entries, pair by pair **in the order given**. When free slots are fewer than the pairs
   that want in, the first pairs win: the result can depend on that order.
2. **Re-entry:** a pair that is flat and still wanted enters again on the next bar, including after a stop or a target (unlike the
   single-market engine, which waits for the strategy to change its answer).
3. **Inside the bar**, for every open trade, including one opened at this open:
   - a bar that opens beyond the stop or the target exits at its open;
   - otherwise the stop (or trailing stop) is tested first, filled at its level; then the target. If both are reached in the bar, the
     stop is assumed to come first;
   - the trailing level is computed from the highest price of **earlier** bars only (the entry price on the first bar);
   - the target in force is the one for the minutes elapsed at the bar's open.
4. **At the close** the account is valued (cash and open trades at the closing price) and the strategy decides for the next bar.
   Bars before `--timerange` start only feed the strategies.

An exit frees its slot for the **next** bar's entries, including an exit inside the bar (Freqtrade can use that slot at the same bar's
open: a difference listed in [freqtrade-parity.md](freqtrade-parity.md)).

### Details that decide the figures

- **Slippage** is paid on every fill, stops, targets and gaps included.
- **The first bar of the period** never gets an entry: a wish decided at its close is filled at the next bar's open (bars before the start only feed the strategies).
- **Trailing stop.** With `R` the best price of the earlier bars (the highest for a long, the lowest for a short) and `s` the stoploss: the stop is
  the entry price moved by `s`, or `R` moved by `|s|` if that is closer; once the profit at `R` has reached `trailing_stop_positive_offset`, the
  distance is `trailing_stop_positive` instead; with `trailing_only_offset_is_reached` the trailing starts only then. The reasons shown are
  `exit_signal`, `stop_loss`, `trailing_stop_loss` and `roi`.
- **Holes.** Candles missing inside the stored files are not invented: the strategy sees the bars that exist. The report warns about holes in
  markets that trade all the time (`download-data` fills them).

## Money

- The starting balance is the `cash` setting. A trade commits its stake and the entry fee; at exit the stake, the profit and the
  exit fee come back. A short is valued by `stake + stake x (entry - price) / entry`.
- `--stake-amount N` commits N each time; `unlimited` splits the available balance among the free slots. An entry that the balance
  cannot pay for is skipped and counted. An entry with no free slot is counted too.
- Fees and slippage are those of the settings, charged on every fill.
- Trade statistics here are in **money** (profit factor is the money won over the money lost); `backtest` on one market counts
  percent of the account. A trade still open at the end is valued net of its entry fee and reported apart; it is not a closed trade.

## Where it differs from Freqtrade

On the core (entries, signal exits, plain stop, slots, fees) a comparison matched trade for trade; with trailing stops and target
tables the order inside a bar differs, see [freqtrade-parity.md](freqtrade-parity.md).

## Dates

`--timerange 20250101-20250301` starts at the first instant and ends **before** the second, like `download-data`.

## Checking the result: `validate --pairs`

```bash
backproof validate -s SmaCross --pairs BTC/USDT ETH/USDT SOL/USDT --timeframe 1d --max-open-trades 2 --stake-amount 1000
```

The same eight checks as for one market, on the whole account: causality on the decisions of every pair; costs at 0, 1, 2 and 3
times the fees; random timing (every pair's decisions shifted in time together, exits unchanged); noise added to each pair
separately; the later data against buying and holding the pairs equally; and the deflated Sharpe ratio and the probability of
overfitting over the strategy's grid, each variant run as a multi-pair backtest (at most 100 variants). Finer data is not used, so
`fill_detail` is not applicable. A backtest alone, without these checks, proves little; a strategy that fails the look-ahead check
is reported **invalid**, and `hyperopt` refuses it.

## Forward test: `paper`

```bash
backproof paper -s SmaCross --pairs BTC/USDT ETH/USDT --timeframe 1h --stake-amount 100 --since 20261201
```

Each cycle downloads the new candles (unless `--no-download`), replays the strategy over everything stored since the start date exactly as
`backtest --pairs` does, and prints the trades that are new. No order is sent anywhere. A trade already told is never rewritten **while the stored
candles are unchanged**: when a re-download revises history, the cycle prints a WARNING naming the trades that are different now. A `STOP` file in
the directory ends the loop; `--once` and `--max-runs N` bound it. The result is `results/paper_*.json` (`starting_cash` is the balance it began with).
