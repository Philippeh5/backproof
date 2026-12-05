"""The user directory: configuration, strategies, data and results. Nothing is written anywhere else."""
import json
import math
import re
import shutil
from importlib import resources
from pathlib import Path

from backproof import env, ids
from backproof.errors import UsageError  # noqa: F401  (re-exported: everything imports it from here)

CONFIG = "backproof.json"
DEFAULTS = {
    "symbol": "DEMO_A",
    "cash": 10000.0,
    "fee": 0.001,
    "slippage": 0.0005,
    "slippage_model": False,
    "slippage_impact": 1.0,
    "slippage_window": 20,
    "periods_per_year": "auto",
    "exchange": {"name": "binance", "pair_whitelist": [], "pair_blacklist": []},
    "pairlists": None,
    "timeframes": ["1d"],
    "timeframe": "1d",
    "max_open_trades": 3,
    "stake_amount": "unlimited",
    "seed": 0,
    "validate": {"split": 0.7, "random_runs": 300, "perturbations": 200, "noise": 0.25, "cut_points": 8,
                 "max_p_value": 0.05, "blocks": 12, "max_overfit_probability": 0.5, "max_unseen_loss": 0.2, "min_positive_perturbations": 0.8, "min_deflated_sharpe": 0.95,
                 "min_trades": 50, "min_return_to_drawdown": 2.0, "min_track_record_years": 1.0},
}


def _number(low, high, text, low_ok=True, high_ok=True, whole=False):
    def accepts(value):
        if isinstance(value, bool) or not isinstance(value, int if whole else (int, float)) or not math.isfinite(value):
            return False
        return (value >= low if low_ok else value > low) and (value <= high if high_ok else value < high)
    return accepts, text


_SHARE = _number(0, 1, "a number from 0 to 1")
LATER = "Freqtrade setting that backproof does not run yet; it is refused so that it is not silently ignored."
FREQTRADE = {k: LATER for k in ("trading_mode", "margin_mode", "unfilledtimeout", "entry_pricing", "exit_pricing", "protections",
                                "freqai", "strategy", "telegram", "api_server", "dry_run", "db_url", "initial_state", "force_entry_enable")}
FREQTRADE.update({
    "unfilledtimeout": "Set it on the strategy class: see docs/live-trading.md.",
    "entry_pricing": "Set it on the strategy class: see docs/live-trading.md.",
    "exit_pricing": "Set it on the strategy class: see docs/live-trading.md.",
    "protections": "Set it on the strategy class (a `protections` property): see docs/freqtrade-strategies.md.",
    "stoploss": "Set it on the strategy class (`stoploss = -0.10`): see docs/backtesting.md.",
    "minimal_roi": "Set it on the strategy class (`minimal_roi = {\"0\": 0.10}`): see docs/backtesting.md.",
    "trailing_stop": "Set it on the strategy class: see docs/backtesting.md.",
    "trailing_stop_positive": "Set it on the strategy class: see docs/backtesting.md.",
    "trailing_stop_positive_offset": "Set it on the strategy class: see docs/backtesting.md.",
    "trailing_only_offset_is_reached": "Set it on the strategy class: see docs/backtesting.md.",
    "dry_run_wallet": "The starting balance is the `cash` setting.",
    "stake_currency": "The quote currency comes from the pairs (BTC/USDT).",
})


def _pairs(v):
    return isinstance(v, list) and len(v) <= 2000 and all(isinstance(p, str) and 0 < len(p) < 80 for p in v)


RULES = {
    "exchange.name": (lambda v: isinstance(v, str) and bool(ids.EXCHANGE.fullmatch(v)), "an exchange name such as binance or kraken"),
    "exchange.pair_whitelist": (_pairs, "a list of pairs such as BTC/USDT, or patterns such as .*/USDT"),
    "exchange.pair_blacklist": (_pairs, "a list of pairs or patterns"),
    "pairlists": (lambda v: v is None or (isinstance(v, list) and all(isinstance(p, dict) and isinstance(p.get("method"), str) for p in v)), "a list of dicts with a method, like Freqtrade's (docs/freqtrade-strategies.md)"),
    "timeframe": (lambda v: v in ids.SECONDS, f"a bar length among {', '.join(ids.SECONDS)}"),
    "max_open_trades": (lambda v: type(v) is int and 1 <= v <= 1000, "a whole number from 1 to 1000"),
    "stake_amount": (lambda v: v == "unlimited" or (isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0),
                     '"unlimited" or a positive amount'),
    "timeframes": (lambda v: isinstance(v, list) and bool(v) and all(t in ids.SECONDS for t in v), f"a list of bar lengths among {', '.join(ids.SECONDS)}"),
    "symbol": (lambda v: isinstance(v, str) and bool(v), "the name of a data file"),
    "cash": _number(0, 1e15, "a positive amount", low_ok=False),
    "fee": _number(0, 0.02, "a fraction per trade from 0 to 0.02 (0.001 means 0.1%)"),
    "slippage": _number(0, 0.1, "a fraction per trade from 0 to 0.1 (0.0005 means 0.05%)"),
    "slippage_model": (lambda v: isinstance(v, bool), "true or false (docs/backtesting.md: the slippage model)"),
    "slippage_impact": _number(0, 10, "a number from 0 to 10"),
    "slippage_window": _number(2, 1000, "a whole number from 2 to 1000", whole=True),
    "seed": _number(0, 2**32 - 1, "a whole number, 0 or more", whole=True),
    "validate.split": _number(0, 1, "a number between 0 and 1", low_ok=False, high_ok=False),
    "validate.random_runs": _number(20, 100_000, "a whole number from 20", whole=True),
    "validate.perturbations": _number(10, 100_000, "a whole number from 10", whole=True),
    "validate.noise": _number(0, 5, "a number above 0, at most 5", low_ok=False),
    "validate.cut_points": _number(1, 1000, "a whole number from 1", whole=True),
    "validate.max_p_value": _number(0, 1, "a number between 0 and 1", low_ok=False, high_ok=False),
    "validate.blocks": (lambda v: type(v) is int and 4 <= v <= 16 and v % 2 == 0, "an even whole number from 4 to 16"),
    "validate.max_overfit_probability": _SHARE,
    "validate.max_unseen_loss": _SHARE,
    "validate.min_positive_perturbations": _SHARE,
    "validate.min_deflated_sharpe": _SHARE,
    "validate.min_trades": _number(1, 1_000_000, "a whole number from 1", whole=True),
    "validate.min_return_to_drawdown": _number(0, 1000, "a number from 0 (2 means a return of at least twice the worst drawdown)"),
    "validate.min_track_record_years": _number(0, 1000, "a number of years from 0"),
}


class Workspace:
    def __init__(self, root):
        self.root = Path(root).resolve()
        path = self.root / CONFIG
        if not path.is_file():
            raise UsageError(f"no {CONFIG} in {self.root}: run `backproof init {root}` first, or pass --dir")
        try:
            given = json.loads(path.read_text("utf-8"))
        except ValueError as e:
            raise UsageError(f"{path} is not valid JSON: {e}") from None
        if not isinstance(given, dict) or not isinstance(given.get("validate", {}), dict):
            raise UsageError(f"{CONFIG} holds an object, and so does its \"validate\" setting")
        if secrets := env.find_secret_fields(given, CONFIG):
            raise UsageError(f"{', '.join(secrets)}: keys and secrets do not belong in {CONFIG}. Put them in the .env file next to it "
                             "(NAME=value lines) or in environment variables")
        later = {k: v for k, v in given.items() if k in FREQTRADE}
        if later:
            raise UsageError(f"{', '.join(sorted(later))}: not supported yet. {FREQTRADE[next(iter(later))]}")
        if not isinstance(given.get("exchange", {}), dict):
            raise UsageError(f'{CONFIG}: "exchange" is an object such as {{"name": "binance", "pair_whitelist": ["BTC/USDT"]}}')
        unknown = set(given) - set(DEFAULTS)
        unknown |= {f"exchange.{k}" for k in set(given.get("exchange", {})) - set(DEFAULTS["exchange"])}
        unknown |= {f"validate.{k}" for k in set(given.get("validate", {})) - set(DEFAULTS["validate"])}
        if unknown:
            raise UsageError(f"unknown settings in {CONFIG}: {', '.join(sorted(unknown))}")
        self.config = {**DEFAULTS, **given, "validate": {**DEFAULTS["validate"], **given.get("validate", {})},
                       "exchange": {**DEFAULTS["exchange"], **given.get("exchange", {})}}
        periods = self.config["periods_per_year"]
        if periods != "auto" and not (isinstance(periods, (int, float)) and not isinstance(periods, bool) and periods > 0):
            raise UsageError(f'{CONFIG}: periods_per_year is "auto" or a positive number of trading days per year')
        for key, (accepts, meaning) in RULES.items():
            group, _, name = key.rpartition(".")
            value = (self.config[group] if group else self.config)[name]
            if not accepts(value):
                raise UsageError(f"{CONFIG}: {key} must be {meaning}, not {value!r}")
        self.strategies = self.root / "strategies"
        self.data = self.root / "data"
        self.results = self.root / "results"

    def result_path(self, name, suffix):
        self.results.mkdir(exist_ok=True)
        return self.results / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', name)}.{suffix}"


ENV_EXAMPLE = """# Copy this file to .env and fill in what you use. The .env file is ignored by git; never share it.
# Public candles from exchanges need no key. These are for sources that sell access to their data:
# COINGECKO_API_KEY=
# TWELVEDATA_API_KEY=
# Live trading on Binance spot (docs/live-trading.md). Sandbox keys first; use keys that can trade but NOT withdraw:
# BINANCE_TESTNET_API_KEY=
# BINANCE_TESTNET_API_SECRET=
# BINANCE_API_KEY=
# BINANCE_API_SECRET=
# Telegram notices and commands from `trade` (your chat only): create a bot with @BotFather
# TELEGRAM_BOT_TOKEN=
# TELEGRAM_CHAT_ID=
"""


OPTIONAL_LIBRARIES = (("ccxt", "exchanges other than Binance, and live trading: pip install 'backproof[exchanges]'"), ("scikit-learn", "machine learning: pip install 'backproof[ml]'"),
                      ("pyarrow", "parquet and feather files: pip install 'backproof[formats]'"), ("statsmodels", "cointegration and some tests"), ("arch", "GARCH volatility"))


def packaged(folder):
    return resources.files("backproof") / folder


def create(root):
    """New user directory with synthetic demo data and example strategies. Existing files are never overwritten."""
    root = Path(root)
    created = []
    for sub in ("strategies", "data", "results"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    wanted = [(packaged("templates") / name, root / "strategies" / name) for name in ("examples.py", "cheater.py", "portfolios.py", "ai.py")]
    for source, target in wanted:
        if not target.exists():
            with resources.as_file(source) as path:
                shutil.copy(path, target)
            created.append(str(target.relative_to(root)))
    from backproof import demo
    missing = {name: table for name, table in demo.files().items() if not (root / "data" / name).exists()}
    for name, table in missing.items():
        table.to_csv(root / "data" / name, index=False)
        created.append(f"data/{name}")
    for name, text in ((".gitignore", ".env\n.part-*\n"), (".env.example", ENV_EXAMPLE)):
        if not (root / name).exists():
            (root / name).write_text(text, "utf-8")
            created.append(name)
    if not (root / CONFIG).exists():
        (root / CONFIG).write_text(json.dumps(DEFAULTS, indent=2) + "\n", "utf-8")
        created.append(CONFIG)
    return created
