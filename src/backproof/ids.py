"""How a market is named on disk and on the command line.

A pair is written as an exchange writes it: `BTC/USDT` for spot, `BTC/USDT:USDT` for a perpetual future settled in USDT.
A price file is named from the exchange, the pair and the bar length: `kraken.BTC_USD-1h`. Spot pairs of Binance keep the short
names of earlier versions (`BTCUSDT`, `BTCUSDT-1h`; a daily file has no suffix). On the command line, `kraken:BTC/USD@1h` stands for
the file of that name.
"""
import re

import pandas as pd

from backproof.errors import UsageError

SECONDS = {"1m": 60, "3m": 180, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "2h": 7200, "4h": 14400, "6h": 21600, "8h": 28800,
           "12h": 43200, "1d": 86400, "3d": 259200, "1w": 604800}
PAIR = re.compile(r"[A-Za-z0-9._-]{1,40}/[A-Za-z0-9._-]{1,40}(:[A-Za-z0-9._-]{1,40})?")
EXCHANGE = re.compile(r"[a-z0-9_]{2,40}")
REF = re.compile(r"([a-z0-9_]{2,40}):(.+)@([0-9]+[mhdw])")


def step(timeframe):
    if timeframe not in SECONDS:
        raise UsageError(f"unknown bar length {timeframe!r}: one of {', '.join(SECONDS)}")
    return pd.Timedelta(seconds=SECONDS[timeframe])


def check_pair(pair):
    if not PAIR.fullmatch(pair):
        raise UsageError(f"{pair!r} is not a pair: write BASE/QUOTE (BTC/USDT) or BASE/QUOTE:SETTLE (BTC/USDT:USDT)")
    return pair


def check_exchange(name):
    if not EXCHANGE.fullmatch(name):
        raise UsageError(f"invalid exchange name: {name!r}")
    return name


QUOTES = ("USDT", "USDC", "FDUSD", "BUSD", "TUSD", "USD", "EUR", "GBP", "TRY", "BTC", "ETH", "BNB")


def legacy_pair(symbol):
    """`BTCUSDT` is `BTC/USDT`: the short names of earlier versions, for the built-in Binance source."""
    if "/" in symbol:
        return check_pair(symbol)
    for quote in QUOTES:
        if symbol.upper().endswith(quote) and len(symbol) > len(quote):
            return f"{symbol[:-len(quote)].upper()}/{quote}"
    raise UsageError(f"cannot tell the quote currency of {symbol!r}: write the pair as BASE/QUOTE, for example BTC/USDT")


def stem(exchange, pair, timeframe):
    """Name of the price file (without .csv)."""
    check_exchange(exchange)
    check_pair(pair)
    step(timeframe)
    base, quote = pair.split(":")[0].split("/")
    if exchange == "binance" and ":" not in pair:  # the names of earlier versions
        return f"{base}{quote}".upper() + ("" if timeframe == "1d" else f"-{timeframe}")
    return f"{exchange}." + pair.replace("/", "_").replace(":", "_") + f"-{timeframe}"


def resolve(text):
    """`kraken:BTC/USD@1h` becomes a file name; anything else is a file name already."""
    found = REF.fullmatch(text)
    if not found:
        return text
    return stem(found[1], found[2], found[3])


def parse(name):
    """(exchange, pair or None, timeframe or None) of a file name, as far as it can be told."""
    found = re.fullmatch(r"([a-z0-9_]{2,40})\.([A-Za-z0-9.]+)_([A-Za-z0-9.]+)(?:_([A-Za-z0-9.]+))?-(" + "|".join(SECONDS) + ")", name)
    if found:
        base, quote, settle, timeframe = found[2], found[3], found[4], found[5]
        return found[1], f"{base}/{quote}" + (f":{settle}" if settle else ""), timeframe
    found = re.fullmatch(r"([A-Z0-9]+)-(" + "|".join(SECONDS) + ")", name)
    if found:
        return "binance", None, found[2]
    return None, None, None
