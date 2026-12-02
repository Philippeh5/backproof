"""Downloading candles from an exchange into price files, and keeping them up to date.

Rules that hold for every provider:
- a file is never made shorter: new candles are merged in, the new ones winning on shared dates;
- a routine update starts from the last stored candle, so nothing is left in between; an older start is only used with `prepend`;
- a file is written whole or not at all (a temporary file is renamed), so an interrupted run leaves every file valid;
- one pair failing does not stop the others, and a run can be repeated: finished pairs just fetch what is new.
"""
import os
import re
import sys
import tempfile
from datetime import datetime, timezone

import pandas as pd

from backproof import data, ids
from backproof.workspace import UsageError

META = re.compile(r"[*+?\[\](){}|^$\\]")
MAX_PAIRS = 50
MAX_BARS = 20_000_000


def now():
    return pd.Timestamp(datetime.now(timezone.utc)).tz_localize(None)


def window(days=None, timerange=None, start=None, end=None, timeframe="1d", at=None):
    """(first, last) of the period asked for, as naive UTC times; `last` is None for now."""
    at = at if at is not None else now()
    given = [x is not None for x in (days, timerange, start or end)]
    if sum(given) > 1:
        raise UsageError("choose one way to give the period: --days, --timerange or --start/--end")
    if days is not None:
        if days < 1:
            raise UsageError("--days must be at least 1")
        return at.floor("D") - pd.Timedelta(days=days), None
    if timerange:
        found = re.fullmatch(r"(\d{8})?-(\d{8})?", timerange)
        if not found or not (found[1] or found[2]):
            raise UsageError("--timerange is written YYYYMMDD-YYYYMMDD, YYYYMMDD- or -YYYYMMDD")
        first = data.check_date(f"{found[1][:4]}-{found[1][4:6]}-{found[1][6:]}", "--timerange") if found[1] else None
        last = data.check_date(f"{found[2][:4]}-{found[2][4:6]}-{found[2][6:]}", "--timerange") if found[2] else None
        if first is not None and last is not None and first >= last:
            raise UsageError("--timerange ends before it starts")
        return first, last
    first, last = data.check_date(start, "--start"), data.check_date(end, "--end")
    if first is not None and last is not None and first >= last:
        raise UsageError("the period ends before it starts")
    if first is None and last is None:  # nothing given: long history for slow bars, a month for fast ones
        first = pd.Timestamp("2019-01-01") if ids.step(timeframe) >= pd.Timedelta(hours=4) else at.floor("D") - pd.Timedelta(days=30)
    return first, last


def read(path):
    if not path.is_file():
        return None
    try:
        df = pd.read_csv(path, parse_dates=["date"])
        return df[["date", *data.COLUMNS]].sort_values("date").drop_duplicates("date", keep="last")
    except (ValueError, KeyError) as e:
        raise UsageError(f"{path.name} already exists and cannot be read ({e}): move it first") from None


def write(path, frame, timeframe):
    """Write through a temporary file in the same folder, so that a stop cannot leave half a file."""
    out = frame.copy()
    out["date"] = out["date"].dt.date if timeframe == "1d" else out["date"].dt.strftime("%Y-%m-%d %H:%M:%S")
    path.parent.mkdir(exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".part-", suffix=".csv")
    try:
        with os.fdopen(handle, "w", newline="") as f:
            out.to_csv(f, index=False)
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise


def periods(have, timeframe, first, last, prepend, erase, at):
    """The periods to fetch, and what to tell the user. Times are open times, UTC."""
    width, notes = ids.step(timeframe), []
    stop = min(last, at) if last is not None else at
    stop = stop.floor(f"{int(width.total_seconds())}s")  # completed candles only
    if have is None or erase or not len(have):
        return [(first if first is not None else pd.Timestamp("2000-01-01"), stop)], notes
    low, high = have["date"].iloc[0], have["date"].iloc[-1]
    out = []
    if first is not None and first < low:
        if prepend:
            out.append((first, low + width))
        else:
            notes.append(f"asked for data from {first:%Y-%m-%d}, before the stored {low:%Y-%m-%d}: not downloaded (use --prepend)")
    if high + width < stop:
        if first is not None and first > high + width:
            notes.append(f"continued from the last stored candle ({high:%Y-%m-%d}), not from {first:%Y-%m-%d}: no hole is left")
        out.append((high, stop))
    inside = holes(have, width)
    if inside:
        out += inside
        notes.append(f"{len(inside)} hole(s) inside the stored file are fetched again")
    return out, notes


def gaps(frame, timeframe):
    """(number, largest in bars) of the places where candles are missing in a market that trades around the clock. When fewer than
    9 bars in 10 are followed by the next one (shares, with their nights and weekends) the gaps are in the nature of the market:
    nothing is said."""
    width = ids.step(timeframe)
    dates = frame["date"] if "date" in frame else frame.index.to_series()
    steps = (dates.diff().dropna() / width).round().astype(int)
    if len(steps) >= 20 and (steps == 1).mean() < 0.9:  # shares: a night or a weekend after most sessions
        return 0, 0
    missing = steps - 1
    missing = missing[missing > 0]
    return (int(len(missing)), int(missing.max())) if len(missing) else (0, 0)


def holes(have, width):
    """Periods to fetch again: the places inside a stored file where candles are missing (only for a market that trades all the time)."""
    if have is None or len(have) < 3 or not gaps(have, "1d" if width == pd.Timedelta(days=1) else _name(width))[0]:
        return []
    dates = have["date"].reset_index(drop=True)
    wide = dates.diff() > width * 1.5
    return [(dates.iloc[i - 1], dates.iloc[i] + width) for i in wide[wide].index[:100]]


def _name(width):
    seconds = int(width.total_seconds())
    return next(k for k, v in ids.SECONDS.items() if v == seconds)


def one(ws, provider, exchange, pair, timeframe, first=None, last=None, prepend=False, erase=False, at=None, new_days=None):
    at = at if at is not None else now()
    path = ws.data / f"{ids.stem(exchange, pair, timeframe)}.csv"
    have = None if erase else read(path)
    if have is None and new_days is not None:  # a pair that has no file yet starts this many days back
        first = at.floor("D") - pd.Timedelta(days=new_days)
    spans, notes = periods(have, timeframe, first, last, prepend, erase, at)
    fresh = []
    for begin, stop in spans:
        rows = provider.candles(pair, timeframe, int(begin.value // 1_000_000), int(stop.value // 1_000_000))
        if rows:
            fresh.append(pd.DataFrame(rows, columns=["date", *data.COLUMNS]))
    if not fresh and have is None:
        raise UsageError(f"{exchange} sent no {timeframe} candles for {pair} in that period")
    added = 0
    if fresh:
        new = pd.concat(fresh)
        new["date"] = pd.to_datetime(new["date"], unit="ms")
        new[data.COLUMNS] = new[data.COLUMNS].astype(float)
        merged = new if have is None else pd.concat([have, new])
        merged = merged.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
        added = len(merged) - (0 if have is None else len(have))
        if have is None and first is not None and merged["date"].iloc[0] > first + 2 * ids.step(timeframe):
            notes.append(f"{exchange} only has {pair} from {merged['date'].iloc[0]:%Y-%m-%d %H:%M}")
        data.validate_prices(merged.set_index("date"), path.name)
    else:
        merged = have
    missing, largest = gaps(merged, timeframe)
    if missing:
        notes.append(f"{missing} gap(s) in the exchange's candles, the largest {largest} bar(s) long")
    if fresh:
        write(path, merged, timeframe)
    return {"file": path.stem, "pair": pair, "timeframe": timeframe, "rows": int(len(merged)), "added": int(added),
            "first": str(merged["date"].iloc[0]), "last": str(merged["date"].iloc[-1]), "gaps": missing, "notes": notes}


def expand(provider, patterns, futures=False, include_inactive=False, blacklist=(), limit=MAX_PAIRS):
    """Plain pairs stay as they are; a pattern such as `.*/USDT` stands for every market of the exchange it matches."""
    out, markets = [], None
    for text in patterns:
        if not META.search(text):
            out.append(ids.check_pair(text))
            continue
        try:
            rule = re.compile(text)
        except re.error as e:
            raise UsageError(f"{text!r} is not a valid pattern: {e}") from None
        markets = markets if markets is not None else provider.markets(futures)
        out += [m["pair"] for m in markets if rule.fullmatch(m["pair"]) and (include_inactive or m["active"])]
    out = [p for p in dict.fromkeys(out) if not any(re.fullmatch(b, p) for b in blacklist)]
    if not out:
        raise UsageError("no pair matches" + (" (spot markets; for perpetual futures add --trading-mode futures)" if not futures else ""))
    if len(out) > limit:
        raise UsageError(f"{len(out)} pairs match: downloading that many is long and large; name fewer, or accept it with --max-pairs {len(out)}")
    return out


def run(ws, exchange, pairs, timeframes, first=None, last=None, prepend=False, erase=False, futures=False, include_inactive=False,
        max_pairs=MAX_PAIRS, max_bars=MAX_BARS, provider=None, at=None, say=None, new_days=None):
    """Download every pair in every bar length. Returns the rows of what was done; raises when something failed, naming what was saved."""
    from backproof import providers
    provider = provider or providers.get(exchange, ws.root)
    if futures and exchange == "binance":
        raise UsageError("the built-in Binance source is spot only: use `--exchange binanceusdm` for futures")
    for timeframe in timeframes:
        provider.check_timeframe(timeframe)
    blacklist = ws.config["exchange"]["pair_blacklist"]
    pairs = expand(provider, pairs, futures, include_inactive, blacklist, max_pairs)
    at = at if at is not None else now()
    estimate = sum(((min(last, at) if last is not None else at) - (first if first is not None else at - pd.Timedelta(days=30))) / ids.step(tf)
                   for tf in timeframes) * len(pairs)
    if estimate > max_bars:
        raise UsageError(f"about {estimate:,.0f} candles requested ({len(pairs)} pairs): above {max_bars:,}; shorten the period, or accept it with --max-bars")
    done, failed = [], []
    say = say or (lambda text: print(text, file=sys.stderr, flush=True))
    for pair in pairs:
        for timeframe in timeframes:
            try:
                row = one(ws, provider, exchange, pair, timeframe, first, last, prepend, erase, at, new_days)
                done.append(row)
                say(f"{exchange} {pair} {timeframe}: {row['added']} new, {row['rows']} in all ({row['first'][:10]} to {row['last'][:10]})")
                for note in row["notes"]:
                    say(f"  note: {note}")
            except UsageError as e:
                failed.append(f"{pair} {timeframe}: {e}")
    if failed:
        saved = ", ".join(f"{r['pair']} {r['timeframe']}" for r in done) or "nothing"
        raise UsageError("; ".join(failed) + f" (saved: {saved})")
    return done
