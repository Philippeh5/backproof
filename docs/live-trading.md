# Live trading: the rules it must follow (design)

**Status: designed, not released.** `backproof` sends no order today. This page fixes the rules that the live mode must obey
before it exists, so that they are not decided in a hurry later. The paper mode (`backproof paper`) already runs a strategy forward
on real candles with nothing sent anywhere, and the order logic in `live.py` is tested against a fake exchange that fails on
purpose. What is missing on purpose is the adapter that talks to a real exchange.

## Who may do what

- **Only the owner of the keys starts live trading, on a terminal he is sitting at.** Starting it asks for a confirmation typed by
  hand that names the stake cap, the number of open trades and the daily loss limit. The confirmation is **refused** when the
  output is JSON, when the input is not a terminal, and when run by a script or an agent. There is no `--yes`.
- **Agents never start it, never read `.env`, never look for the command.** `skill` says so.
- **The web page can never reach it.** The page has no password.
- **CI never runs it.** Tests use a fake exchange.

## Keys

- Keys are in `.env` (see [data.md](data.md)), never in `backproof.json`, never in a result, never in a log; a test sets a canary
  secret and checks every command, including the failing ones, for it.
- Use keys that can **trade but not withdraw**, restricted to the machine's address if the exchange allows it. Try them on the
  exchange's sandbox or with a tiny stake first.

## Limits that cannot be left out

- A **stake amount** (never `unlimited`), a **maximum number of open trades**, and a **daily loss limit** after which no new
  trade opens until the next day. Starting without them is refused.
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

1. Paper trading (done). 2. The order logic and its failure tests (done, against a fake exchange). 3. An adapter for one exchange,
tried on its sandbox, reviewed by the owner before any real order. 4. Telegram notices.
