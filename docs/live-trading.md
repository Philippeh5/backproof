# Live trading: the rules it obeys

**Status: Binance spot adapter written, tested only against a strict simulated exchange, never against a real one.** Trading is
risky: you can lose everything you put in, and this software has no warranty (MIT). Try the sandbox first
(`BINANCE_TESTNET_API_KEY` / `BINANCE_TESTNET_API_SECRET` in `.env`), then a stake you can lose. `backproof trade -s Strategy
--pairs BTC/USDT --stake-amount 50 --max-open-trades 1 --once` runs one cycle in the sandbox; `--live` is real money.

## Design choices to know
- **Spot only**: no shorts, no margin, no futures. A short wish is refused.
- **The bot has its own book**: it holds, and sells, only what its own fills in the journal say; coins already in your wallet are never touched.
- **Start**: the first cycle acts on what the strategy wants *now*; an entry the strategy made earlier is not chased. The start is kept across restarts.
- **Candles must be fresh** (`--max-age`); a run on stale data is refused. With `--max-slippage`, a fill further from the expected price halts the bot.
- **One bot per directory** (a lock file).
- **No protection against an agent or a person with a terminal and your keys.** Keep keys trade-only (no withdrawal) and address-restricted.
- Only `src/backproof/venues/binance_spot.py` sends orders, through an allow-list of ccxt calls; a test fails if withdrawal, transfer, margin or futures words appear.

## Same settings as Freqtrade, nothing more
`trade` takes the settings you know: `--stake-amount` (an amount or `unlimited`, the free balance shared by the free slots, 99% of it),
`--max-open-trades`, the exit settings (`stoploss`, `minimal_roi`, `trailing_stop*`), `--timeframe`, `--pairs`, with the defaults of
`backproof.json`. It runs on the test network until you say `--live` (like `dry_run: false`). There is no typed confirmation and no required
limit. Two optional extras Freqtrade does not have: `--daily-loss-limit` and `--max-slippage`.
- **Agents never start it, never read `.env`.** The tool's `skill` says so.
- **The web page can never reach it.** The page has no password.
- **CI never runs it.** Tests use a fake exchange.

## Keys

- Keys are in `.env` (see [data.md](data.md)), never in `backproof.json`, never in a result, never in a log; a test sets a canary
  secret and checks every command, including the failing ones, for it.
- Use keys that can **trade but not withdraw**, restricted to the machine's address if the exchange allows it. Try them on the
  exchange's sandbox or with a tiny stake first.

## Limits

- Optional **daily loss limit**: after it, no new trade opens until the next day.
- A **kill switch**: while a file named `STOP` exists in the directory, no order is sent and open positions are left as they are
  until the owner decides. It is checked before every order.

## Orders that cannot be sent twice

- Every order carries a **client order id** made from the strategy, the pair, the bar it was decided on and the action:
  asking for the same order again gives the same id, and the exchange refuses a second order with an id it knows.
- After a **timeout** the outcome of an order is unknown: the program asks the exchange for that id before doing anything else,
  and never sends it blind a second time.
- At startup, and before every cycle, the positions and open orders **on the exchange** are compared with what the strategy
  intends. Orders that nobody asked for are reported and not touched; a position that the strategy did not open is not closed.
- Every order and every answer is appended to a journal file before the next step.

## What polling cannot do

The program looks at completed candles. A stop that is reached *inside* a candle is seen only at its close, unless the stop is
also placed as an order on the exchange. A live run therefore behaves worse than a backtest in fast markets. Use the exchange's
own stop orders for protection.

## Order of work

1. Paper trading (done). 2. The order logic and its failure tests (done, fake exchange). 3. Binance spot adapter (written; sandbox trial by its owner still to do). 4. Telegram notices (done, send-only).


## Order style: limit orders, timeouts, stop on the exchange
Read from the strategy, with Freqtrade's names; without them the bot sends market orders.
```python
order_types = {"entry": "limit", "exit": "limit", "stoploss_on_exchange": True, "stoploss_on_exchange_limit_ratio": 0.99}
unfilledtimeout = {"entry": 10, "exit": 30, "unit": "minutes"}      # defaults; "seconds" also accepted
entry_pricing = {"price_side": "same", "price_last_balance": 0.0}   # same | other | bid | ask
exit_pricing = {"price_side": "same", "price_last_balance": 0.0}
stoploss = -0.10
```
- A limit order takes the best bid or ask of the ticker (`same` = the bid to buy and the ask to sell); `price_last_balance` moves it towards the last price. The order book depth is not used.
- The bot waits for the fill up to the timeout (a STOP file ends the wait), then cancels what is left and **keeps what was filled** (partial fills are real positions). An unfilled entry is not chased;
  an unfilled exit is sent again by the next cycle.
- `stoploss_on_exchange`: once an entry is filled a stop-limit sell is placed at the stoploss (limit at the ratio below). Before any other exit it is cancelled (and if it fired meanwhile, that sale is
  recorded and nothing else is sold). A stop that fired between two cycles is found at the start of the next one. The stop stays at its initial level: no trailing on the exchange. A refused stop is
  written in the journal and retried each cycle; the bot's own candle-close stop still applies.
- **Tested against a simulated exchange only.** The exact Binance parameters of `STOP_LOSS_LIMIT` have not been tried on its test network: try it there first.

## The bot's trade history
The journal is the database: `live/journal-sandbox.jsonl` (or `-live`). `backproof show-trades` (`--live` for the real-money journal) rebuilds the trades from the fills (a trade opens with a buy and closes when what it bought has been sold,
partial sales included; a few grains left by rounding do not keep it open) and prints the closed ones with profit, ratio and duration, and the open ones. Telegram answers `/trades`, `/daily`, `/weekly`,
`/monthly`, `/performance`, `/profit` and `/status` from the same figures (UTC days, weeks starting Monday).

## An equity stop
`trade --equity-stop 200`: when the bot's profit (closed and open trades, in the quote currency) falls 200 from its best, it writes the `STOP` file and a Telegram message tells you. Nothing more is sent
until you look and delete the file; open positions are left as they are. It is a safety net on top of the strategy's own stops, not a replacement.

## Telegram
Put `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env` (bot from @BotFather). `trade` then sends a message for each order, each difference with the
exchange, a STOP, and when it stops on an error. It also answers Freqtrade's commands, **from that one chat only** (other chats are ignored):
`/status` (open trades with their profit) `/trades [n]` `/daily` `/weekly` `/monthly [n]` `/performance` `/count` `/balance` `/profit` `/stopentry` `/startentry` `/forceexit <pair|all>` `/stop` `/start` `/help` `/version`.
No command changes a setting, reads a key or buys; `/forceexit` sells only what the bot holds. Messages sent while the bot was off are forgotten at
startup. A failed notice never stops the bot and never shows the token. Use a **private chat** with your bot: in a group, any member could send commands. `/stop` pauses the orders and the bot keeps running (`/start` resumes; a STOP file made by hand is deleted by hand); `/forceexit` is refused while stopped. Anyone who controls your Telegram account controls these commands: protect it.
