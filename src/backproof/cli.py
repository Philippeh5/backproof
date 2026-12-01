"""Command line. Exit codes: 0 done, 1 `validate` rejected the strategy, 2 something the user can fix, 3 unexpected error."""
import argparse
import json
import os
import re
import sys

from backproof import __version__, commands
from backproof.workspace import UsageError, Workspace

NEEDS_NO_WORKSPACE = {"init", "price", "iv", "skill", "list-exchanges"}


def positive(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive number")
    return value


def port(text):
    value = int(text)
    if not 0 <= value <= 65535:
        raise argparse.ArgumentTypeError("a port is a number from 0 to 65535")
    return value


def host(text):
    if not re.fullmatch(r"[A-Za-z0-9.-]{1,200}(:\d{1,5})?", text):
        raise argparse.ArgumentTypeError("a host name such as machine.example.net:8445")
    return text


class Parser(argparse.ArgumentParser):
    as_json = False  # set before parsing, so that a bad command line also answers in JSON

    def error(self, message):
        if Parser.as_json:
            raise UsageError(f"{self.prog}: {message}")
        super().error(message)


def skill(a):
    from backproof.workspace import packaged
    text = (packaged("templates") / "SKILL.md").read_text("utf-8")
    return {"skill": text}, text, 0


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print machine-readable output")
    common.add_argument("--dir", default=argparse.SUPPRESS, help="user directory (default: $BACKPROOF_DIR or the current directory)")
    ap = Parser(prog="backproof", parents=[common],
                                 description="Backtest a strategy, then try hard to prove the result wrong. Research only: no order is ever placed.")
    ap.add_argument("--version", action="version", version=f"backproof {__version__}")
    sub = ap.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def add(name, func, text):
        p = sub.add_parser(name, help=text, description=text, parents=[common])
        p.set_defaults(func=func)
        return p

    def market(p, symbol=True):
        if symbol:
            p.add_argument("--symbol", help="data file name without .csv (default: from the config)")
        p.add_argument("--start", help="first date, YYYY-MM-DD")
        p.add_argument("--end", help="last date, YYYY-MM-DD")

    def strategy(p, params=True):
        p.add_argument("-s", "--strategy", required=True)
        if params:
            p.add_argument("--param", action="append", metavar="NAME=VALUE", help="override a parameter (repeatable)")
        market(p)

    add("init", commands.init, "create a user directory with demo data and examples").add_argument("path", nargs="?", default="backproof_data")
    add("show-config", commands.show_config, "show the settings in use")
    add("new-strategy", commands.new_strategy, "write a strategy template").add_argument("name")
    add("list-strategies", commands.list_strategies, "strategies found in the user directory")
    add("list-data", commands.list_data, "price files available")
    add("list-exchanges", commands.list_exchanges, "exchanges that can be downloaded from")
    for name, func, text in (("list-markets", commands.list_markets, "markets of an exchange"), ("list-pairs", commands.list_pairs, "pairs of an exchange")):
        p = add(name, func, text)
        p.add_argument("--exchange")
        p.add_argument("--trading-mode", choices=("spot", "futures"), default="spot")
        p.add_argument("--quote", help="only this quote currency, for example USDT")
        p.add_argument("--base", help="only this base currency")
        p.add_argument("--all", action="store_true", help="also markets that no longer trade")
    add("list-timeframes", commands.list_timeframes, "bar lengths an exchange gives").add_argument("--exchange")
    p = add("new-config", commands.new_config, "set the exchange, pairs and bar lengths in backproof.json")
    p.add_argument("--exchange")
    p.add_argument("--pairs", nargs="+")
    p.add_argument("--timeframes", nargs="+")
    p = add("download-data", commands.download_data, "download candles from an exchange into price files, and keep them up to date")
    p.add_argument("symbols", nargs="*", metavar="PAIR", help="BTC/USDT, or BTCUSDT for Binance spot; more can be given with --pairs")
    p.add_argument("--exchange", help="binance (built in, spot), any other exchange (needs the exchanges extra), or coingecko (default: the one in backproof.json)")
    p.add_argument("--pairs", nargs="+", default=[], help="pairs, or patterns such as '.*/USDT' for every active market (default: the whitelist in backproof.json)")
    p.add_argument("--timeframes", "--interval", nargs="+", dest="timeframes", metavar="BAR", help="bar lengths, for example 1h 4h 1d (default: backproof.json)")
    p.add_argument("--days", type=positive, help="the last N days")
    p.add_argument("--timerange", help="YYYYMMDD-YYYYMMDD, YYYYMMDD- or -YYYYMMDD")
    p.add_argument("--start", help="first date, YYYY-MM-DD (nothing given: 2019-01-01 for bars of 4 hours or more, 30 days for shorter ones)")
    p.add_argument("--end", help="stop before this date, YYYY-MM-DD (default: now)")
    p.add_argument("--new-pairs-days", type=positive, help="for a pair without a file, download this many days")
    p.add_argument("--prepend", action="store_true", help="when the period starts before the stored data, download that earlier part too")
    p.add_argument("--erase", action="store_true", help="start the files again instead of completing them")
    p.add_argument("--trading-mode", choices=("spot", "futures"), default="spot", help="which markets a pattern stands for")
    p.add_argument("--include-inactive-pairs", action="store_true", help="patterns also match markets that no longer trade")
    p.add_argument("--max-pairs", type=positive, default=50, help="refuse more pairs than this (default 50)")
    p.add_argument("--max-bars", type=positive, default=20_000_000, help="refuse a request of more candles than this (default 20 million)")
    p.add_argument("--data-format", default="csv", choices=("csv", "feather", "parquet", "json", "hdf5"), help="only csv is supported")
    add("download-options", commands.download_options, "option quotes from Deribit public data").add_argument("--currency", default="BTC", choices=("BTC", "ETH"))
    def detail(p):
        p.add_argument("--detail", help="finer data of the same market, e.g. BTCUSDT-1m, to replay stops and targets")
        return p

    def several(p):
        p.add_argument("--symbols", nargs="+", metavar="SYMBOL", help="for strategies on several markets")

    strategy_p = detail(add("backtest", commands.backtest, "run a strategy on past data"))
    strategy(strategy_p)
    several(strategy_p)
    p = add("compare", commands.compare, "several strategies side by side")
    p.add_argument("-s", "--strategy", nargs="+", required=True)
    market(p)
    p = detail(add("validate", commands.run_validate, "try to break a backtest: look-ahead, costs, luck, overfitting"))
    strategy(p)
    several(p)
    p = detail(add("stress", commands.run_stress, "how fragile a result is: nearby settings, order of trades, market regimes"))
    strategy(p)
    p = add("ml", commands.run_ml, "walk-forward machine learning models, compared with random timing")
    p.add_argument("--models", nargs="+", default=["ridge", "logistic"], choices=("ridge", "logistic", "forest", "boosting"))
    p.add_argument("--horizon", type=positive, default=5, help="bars ahead the model tries to predict")
    p.add_argument("--train", type=positive, default=730)
    p.add_argument("--test", type=positive, default=90)
    p.add_argument("--threshold", type=float, default=0.55, help="probability needed to take a position")
    p.add_argument("--short", action="store_true", help="allow short positions")
    market(p)
    p = add("optimize", commands.run_optimize, "search parameters on the first part of the data")
    strategy(p, params=False)
    several(p)
    p.add_argument("--metric", default="sharpe", choices=("sharpe", "sortino", "cagr"))
    p.add_argument("--top", type=positive, default=10, help="how many combinations to show (default 10)")
    p = add("walk-forward", commands.run_walk_forward, "re-optimise on a rolling window and trade the next one")
    strategy(p, params=False)
    several(p)
    p.add_argument("--train", type=positive, default=730)
    p.add_argument("--test", type=positive, default=180)
    p.add_argument("--metric", default="sharpe", choices=("sharpe", "sortino", "cagr"))
    for name, func, text in (("price", commands.price, "option price and Greeks"), ("iv", commands.implied, "implied volatility of a premium")):
        p = add(name, func, text)
        if name == "iv":
            p.add_argument("--premium", type=float, required=True)
        p.add_argument("--spot", type=float, required=True)
        p.add_argument("--strike", type=float, required=True)
        p.add_argument("--days", type=float, required=True)
        p.add_argument("--rate", type=float, default=0.0, help="e.g. 0.05")
        p.add_argument("--type", choices=("call", "put"), default="call")
        if name == "price":
            p.add_argument("--vol", type=float, required=True, help="e.g. 0.6")
    add("surface", commands.surface, "implied volatility surface from option quotes").add_argument("--file", default="demo_options.csv")
    p = add("pairs", commands.run_pairs, "pairs trading between two markets")
    p.add_argument("first")
    p.add_argument("second")
    p.add_argument("--window", type=positive, default=90)
    p.add_argument("--entry", type=float, default=2.0)
    p.add_argument("--exit", type=float, default=0.5)
    p.add_argument("--stop", type=float, default=4.0)
    market(p, symbol=False)
    p = add("var", commands.value_at_risk, "Value at Risk forecasts and their backtest")
    market(p)
    p.add_argument("--window", type=positive, default=365)
    market(add("regimes", commands.run_regimes, "calm and turbulent regimes (hidden Markov model)"))
    p = add("overfit", commands.run_overfit, "probability that the best parameters are only best on the data that chose them")
    strategy(p, params=False)
    several(p)
    p.add_argument("--blocks", type=positive, default=12)
    p = add("ml-cv", commands.run_ml_cv, "combinatorial purged cross-validation of the models")
    p.add_argument("--models", nargs="+", default=["ridge", "logistic"], choices=("ridge", "logistic", "forest", "boosting"))
    p.add_argument("--horizon", type=positive, default=5)
    p.add_argument("--groups", type=positive, default=6)
    p.add_argument("--test-groups", type=positive, default=2)
    p.add_argument("--embargo", type=int, default=50, help="rows dropped after each test group; features look back 50 bars")
    p.add_argument("--threshold", type=float, default=0.55)
    p.add_argument("--short", action="store_true")
    market(p)
    p = add("cointegration", commands.run_cointegration, "Engle-Granger test between two markets")
    p.add_argument("first")
    p.add_argument("second")
    market(p, symbol=False)
    p = add("portfolio", commands.run_portfolio, "long-only portfolios re-weighted from past data, against equal weights")
    p.add_argument("symbols", nargs="+", metavar="SYMBOL")
    p.add_argument("--methods", nargs="+", default=["inverse-vol", "min-variance", "risk-parity"], choices=("equal", "inverse-vol", "min-variance", "risk-parity"))
    p.add_argument("--window", type=positive, default=90)
    p.add_argument("--rebalance", type=positive, default=30)
    market(p, symbol=False)
    p = add("garch", commands.run_garch, "GARCH(1,1) volatility, tested on later data")
    market(p)
    p.add_argument("--window", type=positive, default=30, help="rolling window it is compared with")
    p.add_argument("--horizon", type=positive, default=20)
    p = add("hedge", commands.run_hedge, "delta hedging a sold option, simulated")
    p.add_argument("--days", type=float, default=30)
    p.add_argument("--implied", type=float, default=0.6, help="volatility the option is sold at")
    p.add_argument("--realised", type=float, default=0.6, help="volatility the market then has")
    p.add_argument("--moneyness", type=float, default=1.0, help="strike / spot")
    p.add_argument("--rate", type=float, default=0.0)
    p.add_argument("--type", choices=("call", "put"), default="call")
    p.add_argument("--steps", type=int, nargs="+", default=[5, 30, 120])
    p.add_argument("--cost", type=float, default=0.0005)
    p.add_argument("--scenarios", type=int, default=20000)
    p = add("web", commands.run_web, "local web page to run checks and read reports")
    p.add_argument("--port", type=port, default=8765)
    p.add_argument("--allow-host", action="append", type=host, metavar="NAME[:PORT]",
                   help="also answer to this Host name, for a private authenticating proxy; there is no password (see the README)")
    add("skill", skill, "print instructions for AI agents (SKILL.md)")
    return ap


def main(argv=None):
    Parser.as_json = "--json" in (sys.argv[1:] if argv is None else argv)
    try:
        a = build_parser().parse_args(argv)
    except UsageError as e:
        return fail(str(e), 2, True)
    as_json = getattr(a, "json", False)
    directory = getattr(a, "dir", None) or os.environ.get("BACKPROOF_DIR") or "."
    try:
        if a.command in NEEDS_NO_WORKSPACE:
            data, text, code = a.func(a)
        else:
            data, text, code = a.func(a, Workspace(directory))
    except UsageError as e:
        return fail(str(e), 2, as_json)
    except KeyboardInterrupt:
        return fail("interrupted", 130, as_json)
    except Exception as e:  # most often an error inside a user strategy
        if os.environ.get("BACKPROOF_DEBUG"):
            raise
        return fail(f"{type(e).__name__}: {e} (set BACKPROOF_DEBUG=1 for the traceback)", 3, as_json)
    print(json.dumps(data, default=plain, allow_nan=False) if as_json else text)
    return code


def plain(value):
    """numpy numbers become JSON numbers; anything else unknown becomes text."""
    return value.item() if hasattr(value, "item") else str(value)


def fail(message, code, as_json):
    if as_json:
        print(json.dumps({"error": message}))
    else:
        print(f"error: {message}", file=sys.stderr)
    return code
