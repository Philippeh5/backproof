"""Price files are plain CSV: date,open,high,low,close,volume. Any market works if you bring the file."""
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from backproof.workspace import UsageError

COLUMNS = ["open", "high", "low", "close", "volume"]
BINANCE = "https://data-api.binance.vision/api/v3/klines?symbol={s}&interval={i}&limit=1000&startTime={t}"
INTERVALS = ("1m", "5m", "15m", "30m", "1h", "4h", "1d")
MAX_BARS = 1_000_000
DETAIL_TOLERANCE = 0.002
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
    values = df[["open", "high", "low", "close"]].apply(pd.to_numeric, errors="coerce")
    volume = pd.to_numeric(df["volume"], errors="coerce")
    wrong = (~np.isfinite(values) | (values <= 0)).any(axis=1) | ~np.isfinite(volume) | (volume < 0)
    if wrong.any():
        raise UsageError(f"{name}: prices must be positive numbers and volume a number, not negative (first problem: {df.index[wrong][0]})")
    top, bottom = values[["open", "close"]].max(axis=1), values[["open", "close"]].min(axis=1)
    broken = (values.high < top * (1 - 1e-3)) | (values.low > bottom * (1 + 1e-3))  # 0.1% of room for rounding in vendor files
    if broken.any():
        raise UsageError(f"{name}: high must be the highest and low the lowest price of each bar (first problem: {df.index[broken][0]})")
    return df.assign(**{c: values[c] for c in values}, volume=volume)


def check_date(text, option):
    """Only unambiguous dates: YYYY-MM-DD, optionally followed by a time."""
    if text is None:
        return None
    if not re.match(r"\d{4}-\d{2}-\d{2}($|[ T])", str(text)):
        raise UsageError(f"{option} {text!r}: write dates as YYYY-MM-DD")
    try:
        return pd.Timestamp(datetime.fromisoformat(str(text)))
    except ValueError:
        raise UsageError(f"{option} {text!r}: there is no such date (YYYY-MM-DD)") from None


def load(ws, symbol, start=None, end=None):
    first, last = check_date(start, "--start"), check_date(end, "--end")
    path = ws.data / f"{check_symbol(symbol)}.csv"
    available = {p.stem for p in ws.data.glob("*.csv")}
    if symbol not in available:  # exact name, also on file systems that ignore case
        wanted = symbol[:-4] if symbol.lower().endswith(".csv") else symbol
        close = [name for name in sorted(available) if name.lower() == wanted.lower()]
        hint = f"did you mean {close[0]}?" if close else f"`backproof download-data {wanted.upper()}` or put {wanted}.csv in {ws.data}"
        raise UsageError(f"no data for {symbol}: {hint}")
    try:
        df = pd.read_csv(path, parse_dates=["date"], index_col="date")
        if not isinstance(df.index, pd.DatetimeIndex):
            raise ValueError("the date column holds something that is not a date")
    except (ValueError, KeyError) as e:
        raise UsageError(f"{path.name}: {e}") from None
    df = validate_prices(df, path.name)
    if last is not None and len(str(end)) == 10:
        last += pd.Timedelta(days=1) - pd.Timedelta(microseconds=1)  # the whole last day, for intraday data
    df = df.loc[first:last]
    if len(df) < 2:
        raise UsageError(f"{symbol}: fewer than two bars between {start or 'the start'} and {end or 'the end'}")
    return df[COLUMNS].astype(float)


def check_detail(prices, detail, name):
    """Finer data must be finer, cover the bars, and reproduce their high and low: otherwise it is another market,
    shifted prices or data with parts missing."""
    step = prices.index.to_series().diff().median()
    if not detail.index.to_series().diff().median() < step:
        raise UsageError(f"{name} is not finer than the data being tested")
    edges = prices.index.append(pd.DatetimeIndex([prices.index[-1] + step]))
    starts, ends = detail.index.searchsorted(edges[:-1]), detail.index.searchsorted(edges[1:])
    covered = ends > starts
    if covered.mean() < 0.9:
        raise UsageError(f"{name} covers {covered.mean():.0%} of the bars being tested; at least 90% is needed")
    opened = detail.open.to_numpy()[starts[covered]]
    gap = float(np.median(np.abs(opened / prices.open.to_numpy()[covered] - 1)))
    if gap > 0.01:
        raise UsageError(f"{name} does not look like the same market: its prices differ by {gap:.0%} at the start of the bars")
    # reduceat over [start, end) of every covered bar: the pairs are interleaved and only the even results are kept
    bounds = np.column_stack([starts[covered], ends[covered]]).ravel()
    high = np.maximum.reduceat(np.append(detail.high.to_numpy(), -np.inf), bounds)[::2]
    low = np.minimum.reduceat(np.append(detail.low.to_numpy(), np.inf), bounds)[::2]
    off = np.maximum(np.abs(high / prices.high.to_numpy()[covered] - 1), np.abs(low / prices.low.to_numpy()[covered] - 1))
    wrong = float((off > DETAIL_TOLERANCE).mean())
    if wrong > 0.1:
        raise UsageError(f"{name} does not reproduce the high and low of {wrong:.0%} of the bars (more than {DETAIL_TOLERANCE:.1%} apart, "
                         "10% of bars allowed): parts are missing, or it comes from another source or price adjustment")


def check_together(frames):
    """Markets that are going to be compared bar by bar need the same bar length and mostly the same timestamps."""
    steps = {name: f.index.to_series().diff().median() for name, f in frames.items()}
    if len(set(steps.values())) > 1:
        raise UsageError("these markets do not have the same bar length (" + ", ".join(f"{n}: {s}" for n, s in steps.items())
                         + "): their closes would be taken at different moments")
    first = max(f.index[0] for f in frames.values())
    last = min(f.index[-1] for f in frames.values())
    if first > last:
        raise UsageError("these markets share no period: " + ", ".join(f"{n} runs from {f.index[0]} to {f.index[-1]}" for n, f in frames.items()))
    inside = [f.index[(f.index >= first) & (f.index <= last)] for f in frames.values()]
    shared = inside[0]
    for index in inside[1:]:
        shared = shared.intersection(index)
    fewest = min(len(index) for index in inside)
    if not fewest or len(shared) < 0.9 * fewest:
        raise UsageError(f"these markets have only {len(shared)} common dates out of {fewest} in the period they share: "
                         "check that their timestamps mean the same moment")


def listing(ws, errors=None):
    """The price files. Files that cannot be read are skipped and, if `errors` is given, explained there."""
    out = []
    for path in sorted(ws.data.glob("*.csv")):
        try:
            head = pd.read_csv(path, nrows=0).columns
            if "close" in head:
                dates = pd.read_csv(path, usecols=["date"]).date
                out.append({"symbol": path.stem, "rows": len(dates), "first": str(dates.iloc[0]), "last": str(dates.iloc[-1])})
        except (ValueError, KeyError, IndexError, OSError) as e:
            if errors is not None:
                errors[path.name] = str(e)
    return out


def _get(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "backproof"}), timeout=30) as r:
            return json.load(r)
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise UsageError(f"download failed: {e}") from None


def download(ws, symbol, start="2019-01-01", interval="1d", end=None):
    """Completed candles from Binance's public market data (no account, no key). Intraday files are named SYMBOL-1h.csv."""
    if interval not in INTERVALS:
        raise UsageError(f"interval must be one of {', '.join(INTERVALS)}")
    try:
        t = int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp() * 1000)
        now = int(datetime.now(timezone.utc).timestamp() * 1000)
        stop = min(now, int(datetime.fromisoformat(end).replace(tzinfo=timezone.utc).timestamp() * 1000)) if end else now
    except ValueError:
        raise UsageError("dates are written YYYY-MM-DD") from None
    if t >= stop:
        raise UsageError("--start must be before --end, and in the past")
    rows, requests = [], 0
    while t < stop:
        requests += 1
        if requests % 25 == 0:
            print(f"{symbol} {interval}: {len(rows)} candles so far…", file=sys.stderr, flush=True)
        batch = _get(BINANCE.format(s=check_symbol(symbol).upper(), i=interval, t=t))
        rows += [k for k in batch if k[6] < stop]  # completed candles only
        if len(rows) > MAX_BARS:
            raise UsageError(f"more than {MAX_BARS} candles: choose a later --start or an --end")
        if len(batch) < 1000:
            break
        t = batch[-1][0] + 1
    if not rows:
        raise UsageError(f"no candles returned for {symbol}")
    df = pd.DataFrame([k[:6] for k in rows], columns=["date", *COLUMNS])
    df["date"] = pd.to_datetime(df["date"], unit="ms")
    if interval == "1d":
        df["date"] = df["date"].dt.date
    name = symbol.upper() + ("" if interval == "1d" else f"-{interval}")
    ws.data.mkdir(exist_ok=True)
    path = ws.data / f"{name}.csv"
    kept = 0
    if path.is_file():  # never shorten a history that is already there: merge, the new download wins on shared dates
        try:
            old = pd.read_csv(path, parse_dates=["date"])
            new = df.assign(date=pd.to_datetime(df["date"]))
            step = pd.Timedelta(interval.replace("m", "min").replace("d", "D"))
            if len(old) and (new.date.min() > old.date.max() + step or new.date.max() < old.date.min() - step):
                raise UsageError(f"{path.name} holds {old.date.min()} to {old.date.max()} and the new candles {new.date.min()} to "
                                 f"{new.date.max()}: joining them would leave a hole. Choose --start and --end so that they overlap, "
                                 "or move the old file")
            merged = pd.concat([old[["date", *COLUMNS]], new]).drop_duplicates("date", keep="last").sort_values("date")
        except (ValueError, KeyError, TypeError) as e:
            raise UsageError(f"{path.name} already exists and cannot be merged ({e}): move it first") from None
        kept = len(merged) - len(new)
        if interval == "1d":
            merged["date"] = merged["date"].dt.date
        df = merged
    df.to_csv(path, index=False)
    return {"symbol": name, "rows": len(df), "first": str(df.date.iloc[0]), "last": str(df.date.iloc[-1]), "kept_from_before": kept}


def download_options(ws, currency="BTC"):
    keep = ["instrument_name", "bid_price", "ask_price", "mark_price", "mark_iv", "underlying_price", "open_interest", "creation_timestamp"]
    if currency not in ("BTC", "ETH"):
        raise UsageError("currency must be BTC or ETH")
    df = pd.DataFrame(_get(DERIBIT.format(c=currency))["result"])[keep]
    ws.data.mkdir(exist_ok=True)
    path = ws.data / f"deribit_{currency.lower()}_options.csv"
    df.to_csv(path, index=False)
    return {"file": path.name, "quotes": len(df)}
