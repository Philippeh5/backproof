# Paper and live trading

- **Paper** replays your strategy on fresh candles and sends no order anywhere.
- **Trade** sends orders to Binance spot. The default is the **test network**; real money needs `--live`.

Live trading is started **only from a terminal** (`backproof trade ...`), never from this page. The page can write the command for you and shows it to copy.

## Before real money

1. Backtest, then Validate.
2. Paper trade for weeks.
3. Run `trade` on the test network and check each order on the exchange.
4. Use API keys that can trade but **cannot withdraw**, limited to your machine's address.
5. Start with an amount you can lose.

## Safety

- Every order has a fixed identifier: the same decision is never sent twice.
- A `STOP` file in the directory stops all orders; `/stop` does the same from Telegram.
- Keys live in `.env`, readable by you alone. This page shows only whether a key is set, never its value.
- backproof was tested against a simulated exchange. Trading is risky and you can lose everything you put in.
