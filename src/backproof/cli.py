"""Command line. Exit codes: 0 done, 1 `validate` rejected the strategy, 2 something the user can fix, 3 unexpected error."""
import argparse
import json
import os
import re
import sys

from backproof import __version__, commands
from backproof.workspace import UsageError, Workspace

NEEDS_NO_WORKSPACE = {"init", "start", "explain", "glossary", "setup", "build-strategy", "doctor", "price", "iv", "skill", "list-exchanges", "list-hyperoptloss", "tree"}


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


GROUPS = (("Start here", ("start", "init", "doctor", "setup", "explain", "glossary")),
          ("Try an idea", ("build-strategy", "new-strategy", "list-strategies", "backtest", "form", "compare", "validate", "stress", "signal-test", "optimize", "walk-forward",
                           "hyperopt", "overfit", "recursive-analysis", "list-reports", "show-report")),
          ("Data", ("download-data", "list-data", "list-exchanges", "list-markets", "list-pairs", "list-timeframes", "new-config", "show-config", "convert-data")),
          ("Run it forward, then (maybe) for real", ("paper", "trade", "show-trades", "web")))


class Parser(argparse.ArgumentParser):
    as_json = False  # set before parsing, so that a bad command line also answers in JSON
    full_help = False  # `--help-all`: the plain list of every command

    def format_help(self):
        """The top-level `--help` is grouped (six commands are enough to begin); `--help-all` and every command's own `--help` stay complete."""
        if self.full_help or self.prog != "backproof":
            return super().format_help()
        commands_ = {}
        for action in self._subparsers._group_actions:
            commands_.update({c.dest: c.help or "" for c in action._choices_actions})
        placed = {name for _, names in GROUPS for name in names}
        groups = [*GROUPS, ("Quantitative tools and the rest", tuple(n for n in commands_ if n not in placed))]
        lines = [f"usage: backproof [-h] [--help-all] [--json] [--dir DIR] [--version] COMMAND ...", "", self.description or "", ""]
        for title, names in groups:
            shown = [n for n in names if n in commands_]
            if shown:
                lines += [f"{title}:"] + [f"  {n:<20}{commands_[n]}" for n in shown] + [""]
        lines += ["New here? `backproof start` runs a five-minute tour offline. `backproof COMMAND --help` for one command, `backproof --help-all` for the plain list."]
        return "\n".join(lines) + "\n"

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
        p.add_argument("-s", "--strategy", default=None, help="the strategy to run (`backproof list-strategies`; asked for by name if you forget)")
        p.add_argument("--slippage-model", action="store_true", default=argparse.SUPPRESS,
                       help="charge extra slippage that grows with recent volatility and order size (a rule of thumb, not an order book: docs/backtesting.md)")
        if params:
            p.add_argument("--param", action="append", metavar="NAME=VALUE", help="override a parameter (repeatable)")
        market(p)

    add("init", commands.init, "create a user directory with demo data and examples").add_argument("path", nargs="?", default="backproof_data")
    add("show-config", commands.show_config, "show the settings in use")
    add("new-strategy", commands.new_strategy, "write a strategy template").add_argument("name")
    add("list-strategies", commands.list_strategies, "strategies found in the user directory").add_argument("--long", action="store_true", help="also show each strategy's parameters")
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
    g = strategy_p.add_argument_group("several pairs with a limit of open trades (any of these options selects this mode; see docs/backtesting.md)")
    g.add_argument("--pairs", nargs="+", help="pairs to trade (default: the whitelist of backproof.json)")
    g.add_argument("--exchange", help="where the data comes from (default: backproof.json)")
    g.add_argument("--timeframe", help="bar length (default: the strategy's, then backproof.json)")
    g.add_argument("--timerange", help="YYYYMMDD-YYYYMMDD, YYYYMMDD- or -YYYYMMDD; the end is exclusive")
    g.add_argument("--max-open-trades", type=positive, help="trades open at once (default: backproof.json, 3)")
    g.add_argument("--stake-amount", help="money committed to each trade, or unlimited (default: backproof.json)")
    g.add_argument("--fee", type=float, help="fee per trade for this run, a fraction: 0.001 is 0.1% (default: backproof.json)")
    g.add_argument("--breakdown", nargs="+", choices=("day", "week", "month"), help="closed profit by day, week or month")
    g.add_argument("--export", choices=("trades",), help="write every trade to a CSV file in results/")
    g.add_argument("--enable-protections", action="store_true", help="apply the `protections` of the strategy (StoplossGuard, MaxDrawdown, CooldownPeriod, LowProfitPairs)")
    g.add_argument("--enable-dynamic-pairlist", action="store_true", help="apply the `pairlists` of backproof.json (docs/freqtrade-strategies.md)")
    g.add_argument("--set", action="append", metavar="NAME=VALUE", help="an exit setting of the strategy, in JSON: stoploss=-0.1, minimal_roi='{\"0\": 0.05}' (repeatable)")
    p = add("compare", commands.compare, "several strategies side by side")
    p.add_argument("-s", "--strategy", nargs="+", required=True)
    market(p)
    p = detail(add("validate", commands.run_validate, "try to break a backtest: look-ahead, costs, luck, overfitting"))
    strategy(p)
    p.add_argument("--quick", action="store_true", help="fewer random draws for a first look (never a basis for a decision)")
    p.add_argument("--explain", action="store_true", help="add the question each check asks to the table (`backproof glossary` for the words)")
    several(p)
    g = p.add_argument_group("several pairs with a limit of open trades (any of these options validates the multi-pair backtest; docs/backtesting.md)")
    g.add_argument("--pairs", nargs="+", help="pairs to trade (default: the whitelist of backproof.json)")
    g.add_argument("--exchange", help="where the data comes from (default: backproof.json)")
    g.add_argument("--timeframe", help="bar length (default: the strategy's, then backproof.json)")
    g.add_argument("--timerange", help="YYYYMMDD-YYYYMMDD, YYYYMMDD- or -YYYYMMDD; the end is exclusive")
    g.add_argument("--max-open-trades", type=positive, help="trades open at once (default: backproof.json, 3)")
    g.add_argument("--stake-amount", help="money committed to each trade, or unlimited (default: backproof.json)")
    g.add_argument("--fee", type=float, help="fee per trade for this run, a fraction (default: backproof.json)")
    g.add_argument("--set", action="append", metavar="NAME=VALUE", help="an exit setting of the strategy, in JSON (repeatable)")
    g.add_argument("--enable-protections", action="store_true", help="apply the `protections` of the strategy")
    g.add_argument("--enable-dynamic-pairlist", action="store_true", help="apply the `pairlists` of backproof.json")
    p = detail(add("stress", commands.run_stress, "how fragile a result is: nearby settings, order of trades, market regimes"))
    strategy(p)
    p = add("hyperopt", commands.run_hyperopt, "search the settings and exits of a strategy on several pairs, keeping the later data out")
    strategy(p)
    for flag, kind, text in (("--pairs", None, "pairs to trade (default: the whitelist of backproof.json)"), ("--exchange", None, "where the data comes from"),
                             ("--timeframe", None, "bar length"), ("--timerange", None, "YYYYMMDD-YYYYMMDD; the end is exclusive"),
                             ("--max-open-trades", positive, "trades open at once"), ("--stake-amount", None, "money committed to each trade, or unlimited")):
        p.add_argument(flag, nargs="+" if flag == "--pairs" else None, type=kind, help=text)
    p.add_argument("--fee", type=float, help="fee per trade for this run, a fraction (default: backproof.json)")
    p.add_argument("--set", action="append", metavar="NAME=VALUE", help="fix an exit setting, in JSON (repeatable)")
    p.add_argument("--enable-protections", action="store_true", help="apply the `protections` of the strategy")
    p.add_argument("--enable-dynamic-pairlist", action="store_true", help="apply the `pairlists` of backproof.json")
    p.add_argument("-e", "--epochs", type=positive, default=100, help="candidates to try (default 100)")
    p.add_argument("--spaces", nargs="+", help="buy/enter, sell/exit, roi, stoploss, trailing, protection, trades, all; default: buy sell roi stoploss trailing")
    p.add_argument("--hyperopt-loss", default="SharpeHyperOptLoss", help="what to minimise: `backproof list-hyperoptloss`")
    p.add_argument("--min-trades", type=positive, default=10, help="candidates with fewer closed trades are worse than any other (default 10)")
    p.add_argument("--random-state", type=int, help="seed: the same seed and data give the same epochs (default: seed of backproof.json)")
    p.add_argument("-j", "--jobs", type=positive, default=1, help="candidates run at once, in parallel (Linux; default 1: the same seed and --jobs give the same epochs)")
    p.add_argument("--disable-param-export", action="store_true", help="do not save the best epoch in strategies/<Strategy>.json (which the next runs of the strategy use)")
    p.add_argument("--early-stop", type=positive, help="stop after this many epochs without a better candidate")
    p.add_argument("--holdout", type=float, help="share of the period kept out of the search and used to check the best five (default 0.3)")
    p.add_argument("--print-all", action="store_true", help="show every epoch, not only the best ten")
    p = add("form", commands.run_form, "write the command of backtest, hyperopt, trade or ai by answering questions (the strategy and backproof.json give the rest)")
    p.add_argument("mode", choices=("backtest", "validate", "hyperopt", "trade", "ai"))
    p.add_argument("rest", nargs=argparse.REMAINDER, help="the options of that command, typed as usual; what is not given is asked (--print: only show the command; --all: ask everything; --no-ask)")
    p = add("form-spec", commands.form_spec, "the fields of a form with their defaults (used by the web page)")
    p.add_argument("mode", choices=("backtest", "validate", "hyperopt", "trade", "ai"))
    p.add_argument("-s", "--strategy")
    p = add("convert-data", commands.convert_data, "convert candle files between csv, json, parquet and feather (the engine reads csv)")
    p.add_argument("--format-from", choices=("csv", "json", "parquet", "feather"), default="csv")
    p.add_argument("--format-to", choices=("csv", "json", "parquet", "feather"), required=True)
    p.add_argument("--pairs", nargs="+", help="file names (or regular expressions on them) to convert; default: all")
    p.add_argument("--erase", action="store_true", help="delete the source files after converting them")
    p.add_argument("--overwrite", action="store_true", help="replace files that already exist in the new format")
    p = add("show-trades", commands.show_trades, "the closed and open trades of the live bot, from its journal")
    p.add_argument("--live", action="store_true", help="the real-money journal (default: the test network's)")
    p = add("setup", commands.run_setup, "first-run questions: settings, keys (stored in .env), data, a first strategy without code")
    p = add("build-strategy", commands.run_build_strategy, "create a strategy without code: questions, or an example with --preset")
    p.add_argument("name", nargs="?", help="the name of the strategy")
    p.add_argument("--force", action="store_true", help="with --preset, replace a strategy of that name if there is one")
    p.add_argument("--preset", choices=("sma_cross", "rsi_dip", "breakout", "bollinger_reversion", "macd_trend"), help="save an example as it is, under that name")
    p = add("recursive-analysis", commands.run_recursive, "does the strategy decide the same whatever amount of history it starts with?")
    strategy(p)
    g = p.add_argument_group("the pairs, as in backtest")
    g.add_argument("--pairs", nargs="+", help="pairs to look at (default: the whitelist of backproof.json)")
    g.add_argument("--exchange")
    g.add_argument("--timeframe")
    g.add_argument("--timerange", help="YYYYMMDD-YYYYMMDD")
    g.add_argument("--max-open-trades", type=positive)
    g.add_argument("--stake-amount")
    g.add_argument("--set", action="append", metavar="NAME=VALUE", help="an exit setting of the strategy, in JSON")
    p.set_defaults(symbols=None, detail=None)
    add("doctor", commands.run_doctor, "check the installation, the settings, the data and the keys (names only), with the fix next to each problem")
    p = add("signal-test", commands.run_signal_test, "do the entry signals carry information? (average return after a signal against random bars)")
    strategy(p)
    g = p.add_argument_group("the pairs, as in backtest")
    g.add_argument("--pairs", nargs="+")
    g.add_argument("--exchange")
    g.add_argument("--timeframe")
    g.add_argument("--timerange")
    g.add_argument("--max-open-trades", type=positive)
    g.add_argument("--stake-amount")
    g.add_argument("--set", action="append", metavar="NAME=VALUE")
    p.add_argument("--horizon", type=positive, default=5, help="bars to look at after a signal (default 5)")
    p.add_argument("--runs", type=positive, default=2000, help="random draws for the p-value (default 2000)")
    p.set_defaults(symbols=None, detail=None)
    p = add("list-reports", commands.list_reports, "the saved reports, newest first")
    p.add_argument("--limit", type=positive, default=30)
    p = add("show-report", commands.show_report, "print a saved report again (the latest without a name)")
    p.add_argument("name", nargs="?")
    p = add("hyperopt-list", commands.hyperopt_list, "past hyperopt results")
    p = add("hyperopt-show", commands.hyperopt_show, "the settings of one hyperopt epoch, and the command that runs them")
    p.add_argument("--name", help="a result of `hyperopt-list` (default: the latest)")
    p.add_argument("--epoch", type=positive, help="an epoch number (default: the best)")
    add("list-hyperoptloss", commands.list_hyperoptloss, "what hyperopt can minimise")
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
    p = add("paper", commands.run_paper, "run a strategy forward on real candles with no order sent anywhere (paper trading)")
    p.add_argument("-s", "--strategy", required=True)
    p.add_argument("--param", action="append", metavar="NAME=VALUE")
    p.add_argument("--set", action="append", metavar="NAME=VALUE", help="an exit setting, in JSON")
    p.add_argument("--pairs", nargs="+", help="pairs to trade (default: the whitelist of backproof.json)")
    p.add_argument("--exchange")
    p.add_argument("--timeframe")
    p.add_argument("--max-open-trades", type=positive)
    p.add_argument("--stake-amount", help="money committed to each trade (unlimited is refused here)")
    p.add_argument("--since", help="YYYYMMDD: trades start here (default: today); earlier candles only feed the strategy")
    p.add_argument("--warmup-days", type=positive, default=30, help="days of candles before --since to download for a pair without a file (default 30)")
    p.add_argument("--once", action="store_true", help="one cycle, then stop")
    p.add_argument("--max-runs", type=positive, help="stop after this many cycles")
    p.add_argument("--every", type=int, help="seconds between cycles (default: the bar length plus 20 seconds)")
    p.add_argument("--no-download", action="store_true", help="use the candles already stored")
    p.add_argument("--name", help="name of the file in results/ (default: from the strategy and pairs)")
    p = add("trade", commands.run_trade, "run a strategy live on Binance spot: the test network by default, real money only with --live")
    p.add_argument("-s", "--strategy", required=True)
    p.add_argument("--param", action="append", metavar="NAME=VALUE")
    p.add_argument("--set", action="append", metavar="NAME=VALUE", help="an exit setting, in JSON")
    p.add_argument("--pairs", nargs="+", help="pairs to trade (default: the whitelist of backproof.json)")
    p.add_argument("--exchange", help="binance (the only adapter)")
    p.add_argument("--timeframe")
    p.add_argument("--stake-amount", help="money committed to each trade, or unlimited (the free balance shared by the free slots; default: backproof.json)")
    p.add_argument("--max-open-trades", type=positive, help="trades open at once (default: backproof.json, 3)")
    p.add_argument("--daily-loss-limit", type=float, help="optional: no new trade after the bot has lost this much today, in the quote currency")
    p.add_argument("--live", action="store_true", help="REAL MONEY (like dry_run false in Freqtrade); the default is the test network")
    p.add_argument("--once", action="store_true", help="one cycle, then stop")
    p.add_argument("--max-runs", type=positive, help="stop after this many cycles")
    p.add_argument("--every", type=int, help="seconds between cycles (default: the next bar plus 20 seconds)")
    p.add_argument("--max-slippage", type=float, default=None, help="optional: stop the cycle when a fill is this far (a fraction) from the expected price")
    p.add_argument("--equity-stop", type=float, help="optional safety net: when the bot's profit (closed and open trades) falls this much from its best, in the quote currency, write the STOP file")
    p.add_argument("--max-age", type=positive, default=2, help="refuse candles older than this many bars (default 2)")
    p = add("kelly", commands.run_kelly, "the fraction of an account to risk: for a bet, a strategy or an asset")
    p.add_argument("--win-rate", type=float, help="for a bet: the probability of winning")
    p.add_argument("--odds", type=float, help="for a bet: what a won unit pays")
    p.add_argument("--cap", type=float, default=5.0, help="largest leverage considered for a series (default 5)")
    p.add_argument("-s", "--strategy", help="use the returns of this strategy (default: buying and holding the data)")
    p.add_argument("--param", action="append", metavar="NAME=VALUE")
    market(p)
    p = add("tree", commands.run_tree, "price an option on a binomial tree (European or American)")
    for flag in ("spot", "strike", "days", "vol"):
        p.add_argument(f"--{flag}", type=float, required=True)
    p.add_argument("--rate", type=float, default=0.0)
    p.add_argument("--type", choices=("call", "put"), default="call")
    p.add_argument("--style", choices=("european", "american"), default="american")
    p.add_argument("--steps", type=positive, default=500)
    p = add("frontier", commands.run_frontier, "minimum-variance and maximum-Sharpe portfolios and the efficient frontier, in hindsight")
    p.add_argument("symbols", nargs="+", metavar="SYMBOL")
    p.add_argument("--risk-free", type=float, default=0.0, help="yearly rate, e.g. 0.03")
    p.add_argument("--allow-short", action="store_true", help="allow negative weights")
    market(p, symbol=False)
    p = add("kalman", commands.run_kalman, "a hedge ratio between two markets that moves slowly, estimated with a Kalman filter")
    p.add_argument("first")
    p.add_argument("second")
    p.add_argument("--process", type=float, default=1e-5, help="how fast the ratio may move (default 1e-5)")
    p.add_argument("--window", type=positive, default=90)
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
    p.add_argument("--allow-keys", action="store_true", help="let the page save exchange keys into .env (write only: it never shows them back); only on your own machine")
    add("start", commands.run_start, "five minutes, offline, on the demo data: a backtest, a quick validation, and what to do next").add_argument("path", nargs="?", default="my_research")
    strategy(add("trials", commands.run_trials, "the combinations tried and the times the later data was looked at, for a strategy"), params=False)
    p = add("explain", commands.run_explain, "what a word or a check means: `explain random_timing`, `explain sharpe`")
    p.add_argument("word", nargs="*")
    add("glossary", commands.run_glossary, "the words of the output, one line each")
    add("skill", skill, "print instructions for AI agents (SKILL.md)")
    return ap


def main(argv=None):
    Parser.as_json = "--json" in (sys.argv[1:] if argv is None else argv)
    raw = sys.argv[1:] if argv is None else list(argv)
    if "--help-all" in raw:  # the plain list of every command
        Parser.full_help = True
        argv = [x for x in raw if x != "--help-all"] + ["--help"]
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
            ws = Workspace(directory)
            if getattr(a, "slippage_model", False):
                ws.config["slippage_model"] = True
            data, text, code = a.func(a, ws)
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
