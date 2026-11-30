"""Price files are plain CSV: date,open,high,low,close,volume. Any market works if you bring the file."""
import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone

import pandas as pd

from backproof.workspace import UsageError

COLUMNS = ["open", "high", "low", "close", "volume"]
BINANCE = "https://data-api.binance.vision/api/v3/klines?symbol={s}&interval=1d&limit=1000&startTime={t}"
DERIBIT = "https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency={c}&kind=option"


def check_symbol(symbol):
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,30}", symbol) or symbol.startswith("."):
        raise UsageError(f"invalid symbol: {symbol!r}")
    return symbol


def validate_prices(df, name):
    missing = [c for c in COLUMNS if c not in df.columns]
    if missing:
        raise UsageError(f"{name}: missing columns {', '.join(missing)}")
    if len(df) < 2 or df.index.has_duplicates or not df.index.is_monotonic_increasing:
        raise UsageError(f"{name}: needs at least two rows with increasing, unique dates")
    values = df[["open", "high", "low", "close"]]
    if values.isna().any().any() or (values <= 0).any().any():
        raise UsageError(f"{name}: prices must be positive numbers")
    return df


def load(ws, symbol, start=None, end=None):
    path = ws.data / f"{check_symbol(symbol)}.csv"
    if not path.is_file():
        raise UsageError(f"no data for {symbol}: `backproof download-data {symbol}` or put {path.name} in {ws.data}")
    try:
        df = pd.read_csv(path, parse_dates=["date"], index_col="date")
    except (ValueError, KeyError) as e:
        raise UsageError(f"{path.name}: {e}") from None
    df = validate_prices(df, path.name).loc[start:end]
    if len(df) < 2:
        raise UsageError(f"{symbol}: no data between {start} and {end}")
    return df[COLUMNS].astype(float)


def listing(ws):
    out = []
    for path in sorted(ws.data.glob("*.csv")):
        head = pd.read_csv(path, nrows=0).columns
        if "close" in head:
            dates = pd.read_csv(path, usecols=["date"]).date
            out.append({"symbol": path.stem, "rows": len(dates), "first": str(dates.iloc[0]), "last": str(dates.iloc[-1])})
    return out


def _get(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "backproof"}), timeout=30) as r:
            return json.load(r)
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise UsageError(f"download failed: {e}") from None


def download(ws, symbol, start="2019-01-01"):
    """Completed daily candles from Binance's public market data (no account, no key)."""
    t = int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp() * 1000)
    now, rows = int(datetime.now(timezone.utc).timestamp() * 1000), []
    while True:
        batch = _get(BINANCE.format(s=check_symbol(symbol).upper(), t=t))
        rows += [k for k in batch if k[6] < now]
        if len(batch) < 1000:
            break
        t = batch[-1][0] + 1
    if not rows:
        raise UsageError(f"no candles returned for {symbol}")
    df = pd.DataFrame([k[:6] for k in rows], columns=["date", *COLUMNS])
    df["date"] = pd.to_datetime(df["date"], unit="ms").dt.date
    ws.data.mkdir(exist_ok=True)
    df.to_csv(ws.data / f"{symbol.upper()}.csv", index=False)
    return {"symbol": symbol.upper(), "rows": len(df), "first": str(df.date.iloc[0]), "last": str(df.date.iloc[-1])}


def download_options(ws, currency="BTC"):
    keep = ["instrument_name", "bid_price", "ask_price", "mark_price", "mark_iv", "underlying_price", "open_interest", "creation_timestamp"]
    if currency not in ("BTC", "ETH"):
        raise UsageError("currency must be BTC or ETH")
    df = pd.DataFrame(_get(DERIBIT.format(c=currency))["result"])[keep]
    ws.data.mkdir(exist_ok=True)
    path = ws.data / f"deribit_{currency.lower()}_options.csv"
    df.to_csv(path, index=False)
    return {"file": path.name, "quotes": len(df)}
