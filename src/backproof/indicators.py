"""A few indicators with the definitions of TA-Lib (own code), so that Freqtrade-style strategies using `talib.abstract` run when TA-Lib is not installed.

SMA, EMA (seeded with the mean of the first `timeperiod` values), RSI and ATR (Wilder smoothing), MACD, BBANDS (population standard deviation).
The values before the first full window are NaN. If the real TA-Lib is installed it is used instead and this file is never loaded.
"""
import sys
import types

import numpy as np
import pandas as pd


def _real(data, price="close"):
    if isinstance(data, pd.DataFrame):
        return data[price].astype(float)
    return pd.Series(np.asarray(data, float))


def SMA(data, timeperiod=30, price="close"):
    return _real(data, price).rolling(timeperiod).mean()


def _ema(x, n):
    out = np.full(len(x), np.nan)
    v = np.asarray(x, float)
    if len(v) < n:
        return pd.Series(out, index=getattr(x, "index", None))
    start = int(np.argmax(~np.isnan(v))) if np.isnan(v).any() else 0
    first = start + n - 1
    if first >= len(v):
        return pd.Series(out, index=getattr(x, "index", None))
    out[first] = v[start:first + 1].mean()
    k = 2.0 / (n + 1)
    for i in range(first + 1, len(v)):
        out[i] = v[i] * k + out[i - 1] * (1 - k)
    return pd.Series(out, index=getattr(x, "index", None))


def EMA(data, timeperiod=30, price="close"):
    return _ema(_real(data, price), timeperiod)


def _wilder(x, n, first):
    """Wilder smoothing of `x` starting at position `first` with the mean of x[first-n+1..first]."""
    out = np.full(len(x), np.nan)
    if first >= len(x):
        return out
    out[first] = x[first - n + 1:first + 1].mean()
    for i in range(first + 1, len(x)):
        out[i] = (out[i - 1] * (n - 1) + x[i]) / n
    return out


def RSI(data, timeperiod=14, price="close"):
    s = _real(data, price)
    d = s.diff().to_numpy()
    gain, loss = np.where(d > 0, d, 0.0), np.where(d < 0, -d, 0.0)
    gain[0] = loss[0] = 0.0
    up, down = _wilder(gain, timeperiod, timeperiod), _wilder(loss, timeperiod, timeperiod)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(down == 0, np.where(np.isnan(up), np.nan, 100.0), 100 - 100 / (1 + up / down))
    return pd.Series(out, index=s.index)


def ATR(high, low=None, close=None, timeperiod=14):
    if isinstance(high, pd.DataFrame):
        frame = high
        if isinstance(low, (int, np.integer)):  # ATR(dataframe, 14)
            timeperiod = int(low)
        high, low, close = frame["high"], frame["low"], frame["close"]
    h, l, c = (np.asarray(v, float) for v in (high, low, close))
    prev = np.concatenate([[np.nan], c[:-1]])
    tr = np.nanmax(np.vstack([h - l, np.abs(h - prev), np.abs(l - prev)]), axis=0)
    tr[0] = 0.0
    return pd.Series(_wilder(tr, timeperiod, timeperiod), index=getattr(high, "index", None))


def MACD(data, fastperiod=12, slowperiod=26, signalperiod=9, price="close"):
    s = _real(data, price)
    macd = _ema(s, fastperiod) - _ema(s, slowperiod)
    signal = _ema(macd, signalperiod)
    return pd.DataFrame({"macd": macd, "macdsignal": signal, "macdhist": macd - signal})


def BBANDS(data, timeperiod=5, nbdevup=2.0, nbdevdn=2.0, matype=0, price="close"):
    s = _real(data, price)
    mid, sd = s.rolling(timeperiod).mean(), s.rolling(timeperiod).std(ddof=0)
    return pd.DataFrame({"upperband": mid + nbdevup * sd, "middleband": mid, "lowerband": mid - nbdevdn * sd})


def install_shim():
    """`import talib.abstract as ta` works when TA-Lib is not installed."""
    import importlib.util
    try:
        if "talib" in sys.modules or importlib.util.find_spec("talib") is not None:
            return
    except (ImportError, ValueError):
        pass
    top, abstract = types.ModuleType("talib"), types.ModuleType("talib.abstract")
    for name in ("SMA", "EMA", "RSI", "ATR", "MACD", "BBANDS"):
        setattr(top, name, globals()[name])
        setattr(abstract, name, globals()[name])
    top.abstract, top._backproof = abstract, True
    sys.modules["talib"], sys.modules["talib.abstract"] = top, abstract


def HIGHEST(data, timeperiod=14, price="high"):
    return _real(data, price).rolling(timeperiod).max()


def LOWEST(data, timeperiod=14, price="low"):
    return _real(data, price).rolling(timeperiod).min()


def ROC(data, timeperiod=10, price="close"):
    """Rate of change in percent, as TA-Lib's ROC."""
    s = _real(data, price)
    return (s / s.shift(timeperiod) - 1.0) * 100.0


def STDDEV(data, timeperiod=5, price="close"):
    return _real(data, price).rolling(timeperiod).std(ddof=0)
