# Data from exchanges

```bash
backproof list-exchanges
backproof list-pairs --exchange kraken --quote USD
backproof download-data --exchange kraken --pairs BTC/USD ETH/USD --timeframes 1h 1d --days 90
backproof download-data --exchange binance --pairs ".*/USDT" --timeframes 1d --max-pairs 400
backproof download-data --exchange binanceusdm --trading-mode futures --pairs BTC/USDT:USDT --timeframes 1h --timerange 20250101-
backproof list-data
```

Public candles need **no account and no key**. The default settings of the directory (`backproof.json`) name an exchange, a whitelist
of pairs and bar lengths, so that `backproof download-data` alone refreshes everything:

```bash
backproof new-config --exchange kraken --pairs BTC/USD ETH/USD --timeframes 1h 1d
backproof download-data --days 30
```

## Sources

| Exchange | What it is |
|---|---|
| `binance` | Built in, nothing to install: spot candles from Binance's public market data servers. |
| any other name | About a hundred exchanges through the [ccxt](https://github.com/ccxt/ccxt) library (MIT licence): `pip install 'backproof[exchanges]'`. `binanceusdm` is Binance's USDT-settled perpetual futures. Some exchanges refuse some countries. |
| `twelvedata` | Needs **your own key** (`TWELVEDATA_API_KEY=...` in `.env`; a free plan exists, with limits of its own). Stocks, ETFs and indices (`AAPL/STOCK`), forex (`EUR/USD`) and crypto (`BTC/USD`), bars from 1 minute to 1 week. Daily bars carry the date of the exchange's day, shorter ones are UTC. backproof waits between calls and reports the service's own message when it refuses. No list of markets: name the symbols. |
| `coingecko` | Needs **your own paid key** (Analyst plan or above): `COINGECKO_API_KEY=...` in the `.env` file. Daily and hourly candles through its `ohlc/range` endpoint, a pair is written `bitcoin/usd`. It sends **no volume** (the column is 0). The free key only gives candles of unusable lengths (down to four days), so it is refused. |

Every source gives completed candles only, refuses a bar length it does not have, and never changes the length of a candle.

## Naming

A pair is written as the exchange writes it: `BTC/USDT` spot, `BTC/USDT:USDT` perpetual future. The file is named from the exchange,
the pair and the bar length: `kraken.BTC_USD-1h.csv`. For Binance spot the short names of earlier versions are kept: `BTCUSDT.csv`
(daily) and `BTCUSDT-1h.csv`. Anywhere a data file is expected, `kraken:BTC/USD@1h` stands for `kraken.BTC_USD-1h`.

## How a download behaves

- **Updates continue from the last candle**, so a routine `--days 30` never leaves a hole; an older start is ignored unless you add
  `--prepend`. `--erase` starts the files again.
- Holes inside a stored file are fetched again at the next download; the gaps that remain are the exchange's own. Markets with nights and weekends (shares) are not
  reported as having holes.
- A file is **never made shorter**; where old and new candles overlap, the new ones win.
- A file is written whole or not at all: an interrupted run leaves every file valid. One pair failing does not stop the others, and
  the error names what was saved. The command can simply be run again.
- Gaps in the exchange's own candles are counted and reported.
- A pattern such as `.*/USDT` stands for every active market; more than `--max-pairs` (default 50) pairs, or more than `--max-bars`
  (20 million) candles, is refused until you accept it explicitly.
- The period is given one way: `--days N`, `--timerange YYYYMMDD-YYYYMMDD` (either end may be left out), or `--start`/`--end`
  (`YYYY-MM-DD`). With nothing given, bars of 4 hours or more start in 2019, shorter ones 30 days back. `--new-pairs-days N` sets the
  start for pairs that have no file yet.
- Only CSV files are written (`--data-format` refuses the others).

## Keys

Keys live in a **`.env` file** next to `backproof.json` (`NAME=value` lines), or in environment variables, which win. `init` writes a
`.gitignore` that excludes it and a `.env.example`. `backproof.json` itself **refuses** any setting that looks like a key or a
secret and points to `.env`. Run `chmod 600 .env`: a readable file is flagged. Nothing in a result, a report or an error message
contains a key, and the web page never uses one.
