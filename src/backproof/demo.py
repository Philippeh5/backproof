"""Synthetic demo data, generated locally: no market data is distributed with this package.

DEMO_A, DEMO_B and DEMO_C are random walks with changing volatility and a slowly moving drift; demo_options.csv is a made-up option
chain priced from a simple smile. Use `download-data` for real prices.
"""
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from backproof.quant import options

BARS = 2500


def prices(seed, start_price, shared):
    rng = np.random.default_rng(seed)
    turbulent, drift, rows, close = False, 0.0, [], start_price
    for common in shared:
        turbulent = rng.random() < (0.93 if turbulent else 0.03)
        vol = 0.05 if turbulent else 0.022
        drift = 0.97 * drift + rng.normal(0, 0.0007)
        opening = close
        close = opening * np.exp(drift + vol * (0.7 * common + 0.714 * rng.standard_normal()))
        high = max(opening, close) * np.exp(abs(rng.normal(0, vol / 3)))
        low = min(opening, close) * np.exp(-abs(rng.normal(0, vol / 3)))
        rows.append((opening, high, low, close, rng.lognormal(8, 0.5)))
    frame = pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume"]).round(4)
    frame.insert(0, "date", pd.date_range("2019-01-01", periods=len(rows)).date)
    return frame


def option_chain(forward=50_000.0):
    asof = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = []
    for expiry in ("30JAN26", "27MAR26", "26JUN26", "25DEC26"):
        end = datetime.strptime(expiry, "%d%b%y").replace(hour=8, tzinfo=timezone.utc)
        t = (end - asof).total_seconds() / options.YEAR
        for moneyness in np.arange(0.65, 1.56, 0.05):
            strike = round(forward * moneyness, -2)
            x = np.log(strike / forward)
            vol = 0.55 - 0.18 * x / np.sqrt(t + 0.25) + 0.35 * x**2 / (t + 0.35)
            for letter, kind in (("C", "call"), ("P", "put")):
                premium = float(options.bs_price(forward, strike, t, 0.0, vol, kind)) / forward
                rows.append((f"DEMO-{expiry}-{strike:.0f}-{letter}", premium * 0.99, premium * 1.01, premium, vol * 100, forward, 10.0,
                             int(asof.timestamp() * 1000)))
    return pd.DataFrame(rows, columns=["instrument_name", "bid_price", "ask_price", "mark_price", "mark_iv", "underlying_price",
                                       "open_interest", "creation_timestamp"])


def files():
    """{file name: table}, always identical."""
    shared = np.random.default_rng(7).standard_normal(BARS)
    return {"DEMO_A.csv": prices(11, 100.0, shared), "DEMO_B.csv": prices(23, 40.0, shared), "DEMO_C.csv": prices(41, 250.0, shared * 0.4),
            "demo_options.csv": option_chain()}
