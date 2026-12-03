"""One description of the settings of backtest, hyperopt, trade and ai, used by `backproof form` (questions in the terminal) and by the web page.

A value comes from, in this order of strength: what you typed on the command line, an answer to a question or a field of the web form, the
strategy (its `timeframe`, exits, parameters), `backproof.json`, the built-in default. Only what you set yourself is written into the command,
so the command stays short and the rest follows the strategy and the settings file. `trade` is never started from the web page.
"""
import json
import re
import shlex

from backproof import strategy
from backproof.workspace import UsageError

EXITS = ("stoploss", "minimal_roi", "trailing_stop", "trailing_stop_positive", "trailing_stop_positive_offset", "trailing_only_offset_is_reached")
MODES = ("backtest", "validate", "hyperopt", "trade", "ai")
# name, flag, kind, label, modes, asked (True: a question by default; False: with --all)
FIELDS = (
    ("strategy", "-s", "text", "Strategy", MODES, True),
    ("pairs", "--pairs", "list", "Pairs (BTC/USDT ETH/USDT)", MODES, True),
    ("exchange", "--exchange", "text", "Exchange", MODES, False),
    ("timeframe", "--timeframe", "text", "Bar length (1h, 4h, 1d...)", MODES, True),
    ("timerange", "--timerange", "text", "Period YYYYMMDD-YYYYMMDD", ("backtest", "validate", "hyperopt", "ai"), True),
    ("stake_amount", "--stake-amount", "stake", "Stake per trade (amount or unlimited)", MODES, True),
    ("max_open_trades", "--max-open-trades", "int", "Open trades at most", MODES, True),
    ("fee", "--fee", "float", "Fee per trade (a fraction: 0.001 is 0.1%)", ("backtest", "validate", "hyperopt", "ai"), False),
    ("epochs", "--epochs", "int", "Epochs (candidates to try)", ("hyperopt",), True),
    ("spaces", "--spaces", "list", "Spaces (buy roi stoploss trailing all)", ("hyperopt",), False),
    ("hyperopt_loss", "--hyperopt-loss", "text", "What to minimise", ("hyperopt",), False),
    ("min_trades", "--min-trades", "int", "Fewest trades for a good candidate", ("hyperopt",), False),
    ("random_state", "--random-state", "int", "Seed", ("hyperopt",), False),
    ("early_stop", "--early-stop", "int", "Stop after this many epochs without progress", ("hyperopt",), False),
    ("holdout", "--holdout", "float", "Share kept out of the search", ("hyperopt",), False),
    ("breakdown", "--breakdown", "list", "Profit by day, week or month", ("backtest", "ai"), False),
    ("export", "--export", "text", "Write the trades (trades)", ("backtest", "ai"), False),
    ("enable_protections", "--enable-protections", "bool", "Apply the protections of the strategy", ("backtest", "validate", "hyperopt", "ai"), False),
    ("enable_dynamic_pairlist", "--enable-dynamic-pairlist", "bool", "Apply the pairlists of backproof.json", ("backtest", "validate", "hyperopt", "ai"), False),
    ("daily_loss_limit", "--daily-loss-limit", "float", "Daily loss limit (optional)", ("trade",), False),
    ("max_slippage", "--max-slippage", "float", "Largest slippage tolerated (optional)", ("trade",), False),
    ("every", "--every", "int", "Seconds between cycles", ("trade",), False),
    ("live", "--live", "bool", "REAL MONEY instead of the test network", ("trade",), True),
    ("once", "--once", "bool", "One cycle, then stop", ("trade",), False),
)
KINDS = {n: (f, k, label, modes, asked) for n, f, k, label, modes, asked in FIELDS}
NUMBERS = {"int": int, "float": float}
SAFE = re.compile(r"[A-Za-z0-9_./:][A-Za-z0-9_./:\-]{0,79}")  # never a leading "-": a word cannot become an option
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,59}")
MINIMUM = {"max_open_trades": 1, "epochs": 1, "min_trades": 1, "early_stop": 1, "every": 1, "stake_amount": 1e-12, "holdout": 0.0, "fee": 0.0}
MAXIMUM = {"max_open_trades": 1000, "epochs": 500, "holdout": 0.9, "fee": 0.02, "daily_loss_limit": 1e12, "max_slippage": 1.0}
CHOICES = {"export": ("trades",)}


def fields(mode):
    return [f for f in FIELDS if mode in f[4]]


def strategy_class(ws, name, mode):
    name = name or ("AdaptiveModel" if mode == "ai" else None)
    return strategy.get(ws, name) if name else None


def defaults(ws, mode, name=None):
    """{field: (value, where it comes from)} for the fields that have a default, for the chosen strategy."""
    cfg, out = ws.config, {}
    cls = strategy_class(ws, name, mode)
    out["pairs"] = (cfg["exchange"]["pair_whitelist"], "backproof.json")
    out["exchange"] = (cfg["exchange"]["name"], "backproof.json")
    out["timeframe"] = (cls.timeframe, "strategy") if cls is not None and cls.timeframe else (cfg["timeframe"], "backproof.json")
    out["stake_amount"], out["max_open_trades"] = (cfg["stake_amount"], "backproof.json"), (cfg["max_open_trades"], "backproof.json")
    if mode == "hyperopt":
        out.update(epochs=(100, "built in"), hyperopt_loss=("SharpeHyperOptLoss", "built in"), min_trades=(10, "built in"), holdout=(0.3, "built in"),
                   random_state=(cfg["seed"], "backproof.json"), spaces=(["buy", "sell", "roi", "stoploss", "trailing"], "built in"))
    if cls is not None:
        for e in EXITS:
            if getattr(cls, e, None) not in (None, False, 0.0):
                out[e] = (getattr(cls, e), "strategy")
        for k, v in cls.params.items():
            out["param." + k] = (v, "strategy")
    return out


def parse(kind, text, choices=None):
    """The command-line words for one typed answer. Raises UsageError with what was expected."""
    text = str(text).strip()
    if kind == "bool":
        if text.lower() in ("y", "yes", "true", "1", "on"):
            return True
        if text.lower() in ("n", "no", "false", "0", "off", ""):
            return False
        raise UsageError("answer yes or no")
    if kind == "list":
        words = text.replace(",", " ").split()
        if not words or any(not SAFE.fullmatch(w) for w in words):
            raise UsageError("give words separated by spaces")
        return words
    if kind == "stake":
        if text == "unlimited":
            return text
        kind = "float"
    if kind in NUMBERS:
        if not re.fullmatch(r"[-+]?\d+(\.\d+)?([eE][-+]?\d+)?", text):
            raise UsageError(f"expected a number ({kind})")
        try:
            value = NUMBERS[kind](text)
        except ValueError:
            raise UsageError(f"expected a number ({kind})") from None
        if value != value or value in (float("inf"), float("-inf")):
            raise UsageError("expected a finite number")
        return value
    if not SAFE.fullmatch(text) and not re.fullmatch(r"\d{8}-?\d{0,8}|-\d{8}", text):
        raise UsageError("expected a short word without spaces")
    return text


def _unset(value):
    """Nothing given: None, empty text, an empty list, or False. A number 0 IS given (`--fee 0`, `--holdout 0`)."""
    return value is None or value is False or (isinstance(value, (str, list)) and not value)


def argv(mode, values):
    """The command for the values the user set. Keys: field names, `param.NAME`, `exit.NAME`; a missing key follows the strategy and the settings."""
    if mode not in MODES:
        raise UsageError("unknown mode")
    if mode == "ai" and not values.get("strategy"):
        values = {**values, "strategy": "AdaptiveModel"}
    if not values.get("strategy"):
        raise UsageError("choose a strategy")
    out = ["backtest" if mode == "ai" else mode]
    allowed = {f[0] for f in fields(mode)}
    for name, flag, kind, _, modes, _ in FIELDS:
        if name not in values or name not in allowed or _unset(values[name]):
            continue
        value = values[name]
        if kind == "bool":
            out.append(flag)
        elif kind == "list":
            out += [flag, *(value if isinstance(value, list) else parse("list", value))]
        else:
            out += [f"{flag}={value}"] if str(value).startswith("-") else [flag, str(value)]  # "=" keeps a leading "-" from being read as an option
    for key, value in values.items():
        if key.startswith("param.") and value not in (None, ""):
            if not NAME.fullmatch(key[6:]):
                raise UsageError(f"{key}: not a parameter name")
            out += ["--param", f"{key[6:]}={value}"]
        elif key.startswith("exit.") and key[5:] in EXITS and value not in (None, ""):
            out += ["--set", f"{key[5:]}={value if isinstance(value, str) else json.dumps(value)}"]
    return out


def command_text(mode, values):
    return shlex.join(["backproof", *argv(mode, values)])


def given(rest):
    """The field names already settled by words typed on the command line."""
    flags = {f: n for n, f, *_ in FIELDS}
    names = {flags[w] for w in rest if w in flags}
    if any(w == "--param" for w in rest):
        names.add("param")
    return names


def ask(ws, mode, rest, every=False, read=input, write=print):
    """Questions for what the command line left open; empty answer keeps the default. Returns the extra words to add to `rest`."""
    done = given(rest)
    name = None
    if "-s" in rest and rest.index("-s") + 1 < len(rest):
        name = rest[rest.index("-s") + 1]
    elif "--strategy" in rest and rest.index("--strategy") + 1 < len(rest):
        name = rest[rest.index("--strategy") + 1]
    values = {}
    if name is None and mode != "ai":
        found, _ = strategy.load_all(ws)
        write("Strategies: " + ", ".join(sorted(found)))
        name = read("Strategy: ").strip()
        values["strategy"] = parse("text", name)
    shown = defaults(ws, mode, name)
    for fname, flag, kind, label, modes, asked in fields(mode):
        if fname in ("strategy",) or flag in rest or (not asked and not every):
            continue
        default = shown.get(fname)
        hint = "no" if kind == "bool" else (f"{' '.join(map(str, default[0])) if isinstance(default[0], list) else default[0]} ({default[1]})" if default else "none")
        while True:
            answer = read(f"{label} [{hint}]: ").strip()
            if answer == "":
                break
            try:
                values[fname] = parse(kind, answer)
                break
            except UsageError as e:
                write(f"  {e}")
    words = argv(mode, {**values, "strategy": name or "AdaptiveModel"})[1:]
    if "-s" in rest or "--strategy" in rest or (mode == "ai" and "strategy" not in values):
        words = [w for i, w in enumerate(words) if not (w == "-s" or (i and words[i - 1] == "-s"))]
    return words


def kind_of(value):
    return "bool" if isinstance(value, bool) else "int" if isinstance(value, int) else "float" if isinstance(value, float) else "text"


def spec(ws, mode, name=None):
    """What a form shows: every field of the mode with its default and where that comes from; the exits and the parameters of the strategy."""
    shown = defaults(ws, mode, name)
    rows = [{"name": n, "label": label, "kind": kind, "asked": asked, "default": shown.get(n, (None, None))[0], "source": shown.get(n, (None, None))[1]}
            for n, f, kind, label, modes, asked in fields(mode) if n != "strategy"]
    cls = strategy_class(ws, name, mode)
    exits = [{"name": e, "default": shown[e][0] if e in shown else None, "source": "strategy" if e in shown else None} for e in EXITS]
    params = [{"name": k, "default": v, "kind": kind_of(v), "source": "strategy"} for k, v in (cls.params.items() if cls else [])]
    return {"mode": mode, "strategy": name or ("AdaptiveModel" if mode == "ai" else None), "fields": rows, "exits": exits, "params": params}


JSONISH = re.compile(r'[0-9{}":., \-eE+]{1,200}|true|false')


def from_web(mode, body):
    """The command for a web request, every value checked; the page never sets `live`."""
    if mode not in MODES:
        raise UsageError("unknown mode")
    name = body.get("strategy") or ("AdaptiveModel" if mode == "ai" else "")
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise UsageError("the strategy is a name such as SmaCross")
    values = {"strategy": name}
    given = body.get("values")
    if not isinstance(given, dict) or len(given) > 40:
        raise UsageError("invalid values")
    allowed = {f[0]: f for f in fields(mode)}
    for key, raw in given.items():
        if raw in (None, "", []):
            continue
        if key == "live" or key == "strategy":
            raise UsageError(f"{key} cannot be set from this page")
        if key in allowed:
            kind = allowed[key][2]
            values[key] = parse(kind, " ".join(map(str, raw)) if isinstance(raw, list) else str(raw))
            if key in MINIMUM and values[key] != "unlimited" and not values[key] >= MINIMUM[key]:
                raise UsageError(f"{key}: too small")
            if key in MAXIMUM and values[key] != "unlimited" and not values[key] <= MAXIMUM[key]:
                raise UsageError(f"{key}: too large")
            if key in CHOICES and values[key] not in CHOICES[key]:
                raise UsageError(f"{key}: one of {', '.join(CHOICES[key])}")
            if key == "breakdown" and any(w not in ("day", "week", "month") for w in values[key]):
                raise UsageError("breakdown: day, week or month")
            if key == "spaces" and any(w not in ("default", "all", "buy", "sell", "enter", "exit", "roi", "stoploss", "trailing", "protection", "trades") for w in values[key]):
                raise UsageError("spaces: buy, sell, roi, stoploss, trailing, protection, trades or all")
        elif key.startswith("param."):
            if not NAME.fullmatch(key[6:]) or isinstance(raw, (dict, list)):
                raise UsageError(f"{key}: invalid")
            if isinstance(raw, float) and raw != raw or (isinstance(raw, (int, float)) and not isinstance(raw, bool) and abs(raw) > 1e15) or (isinstance(raw, str) and raw.lower().lstrip("+-") in ("nan", "inf", "infinity")) or (isinstance(raw, float) and raw in (float("inf"), float("-inf"))):
                raise UsageError(f"{key}: expected a finite value")
            values[key] = parse("text", str(raw)) if not isinstance(raw, (bool, int, float)) else raw
        elif key.startswith("exit.") and key[5:] in EXITS:
            text = raw if isinstance(raw, str) else json.dumps(raw)
            if not JSONISH.fullmatch(text):
                raise UsageError(f"{key}: expected a number, true/false or a JSON object")
            try:
                parsed = json.loads(text, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
                numbers = [parsed] if not isinstance(parsed, dict) else [*parsed.keys(), *parsed.values()]
                if any(isinstance(n, float) and abs(n) == float("inf") for n in numbers):
                    raise ValueError("infinite")
            except ValueError:
                raise UsageError(f"{key}: expected a finite number, true/false or a JSON object") from None
            values[key] = text
        else:
            raise UsageError(f"{key} is not a setting of {mode}")
    if mode == "hyperopt" and values.get("epochs", 0) > 500:
        raise UsageError("epochs: at most 500 from this page")
    if len(values.get("pairs", [])) > 20:
        raise UsageError("at most 20 pairs from this page")
    return values
