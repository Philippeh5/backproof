"""Questions in the terminal: `backproof setup` (first settings, keys, data, a first strategy) and `backproof build-strategy` (a strategy without code).

Every question shows its default in brackets; Enter keeps it. A wrong answer is asked again with the reason. Nothing is written until the last answer, and keys are typed
without echo and stored only in `.env` (readable by you alone).
"""
import getpass
import json

from backproof import env, ids, rules, settings
from backproof.errors import UsageError

TIMEFRAMES = ("5m", "15m", "1h", "4h", "1d")


def ask(question, default=None, check=None, read=input, write=print):
    """Ask until the answer passes `check` (which returns the value or raises UsageError/ValueError)."""
    while True:
        shown = f" [{default}]" if default not in (None, "") else ""
        text = read(f"{question}{shown}: ").strip()
        if text == "" and default is not None:
            text = str(default)
        try:
            return check(text) if check else text
        except (UsageError, ValueError) as e:
            write(f"  {e}")


def yes(question, default=False, read=input, write=print):
    word = ask(question + (" (y/n)"), "y" if default else "n", lambda t: t.lower() if t.lower() in ("y", "yes", "n", "no") else (_ for _ in ()).throw(ValueError("answer y or n")), read, write)
    return word.startswith("y")


def choose(question, options, default, read=input, write=print):
    write(question)
    for i, (key, text) in enumerate(options, 1):
        write(f"  {i}. {key}: {text}")

    def check(text):
        if text.isdigit() and 1 <= int(text) <= len(options):
            return options[int(text) - 1][0]
        if text in dict(options):
            return text
        raise ValueError(f"choose a number from 1 to {len(options)}")
    return ask("Your choice", default, check, read, write)


def number(text, low=None, high=None, whole=False):
    try:
        value = int(text) if whole else float(text)
    except ValueError:
        raise ValueError("a number is expected") from None
    if value != value or abs(value) == float("inf"):
        raise ValueError("a finite number is expected")
    if (low is not None and value < low) or (high is not None and value > high):
        raise ValueError(f"between {low} and {high}")
    return value


def pairs_of(text):
    words = text.replace(",", " ").split()
    if not words or len(words) > 50:
        raise ValueError("give 1 to 50 pairs such as BTC/USDT ETH/USDT")
    return [ids.check_pair(w.upper()) for w in words]


# ---- setup -----------------------------------------------------------------
def setup(ws_root, read=input, secret=getpass.getpass, write=print, download=None):
    """The first-run questions. Returns what was done, as lines of text."""
    from backproof.workspace import Workspace
    ws = Workspace(ws_root)
    now = settings.current(ws)
    done = []
    write("Welcome to backproof. A few questions; Enter keeps the value in brackets. Nothing here can lose money: trading is a separate, explicit step.\n")
    exchange = ask("Exchange (where the candles come from)", now["exchange.name"], lambda t: ids.check_exchange(t.lower()), read, write)
    pairs = ask("Pairs to work with (BTC/USDT ETH/USDT ...)", " ".join(now["exchange.pair_whitelist"]) or "BTC/USDT ETH/USDT", pairs_of, read, write)
    frame = ask(f"Bar length ({', '.join(TIMEFRAMES)}, or any of 1m 3m 30m 2h 6h 8h 12h)", now["timeframe"] if now["timeframe"] in ids.SECONDS else "1h", lambda t: (_ for _ in ()).throw(ValueError("unknown bar length")) if t not in ids.SECONDS else t, read, write)
    stake = ask('Money per trade, or "unlimited" (the free balance shared between the open trades)', now["stake_amount"], lambda t: t if t == "unlimited" else number(t, 0.0000001), read, write)
    slots = ask("Trades open at the same time", now["max_open_trades"], lambda t: number(t, 1, 1000, True), read, write)
    cash = ask("Starting money of a backtest", now["cash"], lambda t: number(t, 1), read, write)
    fee = ask("Fee per trade as a percent (Binance spot: 0.1)", now["fee"] * 100, lambda t: number(t, 0, 2) / 100, read, write)
    changes = {"exchange.name": exchange, "exchange.pair_whitelist": pairs, "timeframe": frame, "stake_amount": stake, "max_open_trades": slots, "cash": cash, "fee": round(fee, 8)}
    updates = {}
    if yes("Do you want to trade for real or on a test network later? (this asks for exchange keys)", False, read, write):
        write("Keys are typed without echo and stored in .env, readable by you alone. Use keys that can trade but NOT withdraw. Start with the test network keys.")
        for label, name in (("Binance TEST NETWORK key", "BINANCE_TESTNET_API_KEY"), ("Binance TEST NETWORK secret", "BINANCE_TESTNET_API_SECRET"), ("Binance real key (optional)", "BINANCE_API_KEY"),
                            ("Binance real secret (optional)", "BINANCE_API_SECRET")):
            value = secret(f"{label} (Enter to skip): ").strip()
            while value:
                try:
                    env.check_value(name, value)
                    updates[name] = value
                    break
                except ValueError as e:
                    write(f"  {e}")
                    value = secret(f"{label} (Enter to skip): ").strip()
        if yes("Telegram notices and commands? (needs a bot from @BotFather)", False, read, write):
            token = secret("Telegram bot token (Enter to skip): ").strip()
            while token:
                try:
                    env.check_value("TELEGRAM_BOT_TOKEN", token)
                    updates["TELEGRAM_BOT_TOKEN"] = token
                    break
                except ValueError as e:
                    write(f"  {e}")
                    token = secret("Telegram bot token (Enter to skip): ").strip()
            chat = ask("Your Telegram chat id (digits, with a minus sign for a group)", "", lambda t: (env.check_value("TELEGRAM_CHAT_ID", t), t)[1] if t else t, read, write)
            if chat:
                updates["TELEGRAM_CHAT_ID"] = chat
    # nothing is written before the last answer
    settings.apply(ws_root, changes)
    done.append(f"settings saved in backproof.json ({', '.join(pairs)} on {exchange}, {frame} bars)")
    if updates:
        env.set_values(ws_root / ".env", updates)
        done.append(f".env updated: {', '.join(sorted(updates))} (values not shown)")
    if download is not None and yes(f"Download the last year of {frame} candles for {', '.join(pairs)} now? (needs the internet and `pip install ccxt` for exchanges other than Binance)", True, read, write):
        try:
            download(exchange, pairs, frame)
            done.append("data downloaded")
        except UsageError as e:
            write(f"  the download did not work: {e}")
            done.append("data not downloaded (see the message above; `backproof download-data` later)")
    if yes("Create your first strategy now, without code?", True, read, write):
        path = build_strategy(ws_root, read=read, write=write)
        done.append(f"strategy saved in {path.name}")
    return done


# ---- build-strategy ----------------------------------------------------------
def _operand_text(names):
    return "a price (" + ", ".join(rules.PRICES) + ")" + (f", an indicator ({', '.join(n for n in names if n not in rules.PRICES)})" if len(names) > len(rules.PRICES) else "") + " or a number"


def _conditions(side, names, read, write):
    conditions = []
    while True:
        left = ask(f"  {side} condition {len(conditions) + 1}: left side ({_operand_text(names)})", None, lambda t: t if t in names else (_ for _ in ()).throw(ValueError(f"known: {', '.join(names)}")), read, write)
        op = choose("  how do they compare?", list(rules.OPS.items()), "1", read, write)

        def right_check(t):
            if t in names:
                return t
            return number(t)
        right = ask("  right side (a price, an indicator or a number)", None, right_check, read, write)
        conditions.append({"left": left, "op": op, "right": right})
        if len(conditions) >= rules.MAX_CONDITIONS or not yes("  add another condition?", False, read, write):
            break
    match = "all"
    if len(conditions) > 1:
        match = choose("  must all of them hold, or any one?", [("all", "all of them (and)"), ("any", "any one (or)")], "1", read, write)
    return {"match": match, "conditions": conditions}


def build_strategy(root, name=None, preset=None, read=input, write=print):
    """Ask what to trade and when, save `strategies/<Name>.rules.json`, and return its path."""
    from backproof.workspace import Workspace
    ws = Workspace(root)
    while True:
        name = name or ask("Name of the strategy (letters and digits)", "MyStrategy", lambda t: rules.validate({"name": t, "entry": {"match": "all", "conditions": [{"left": "close", "op": ">", "right": 1}]}})["name"], read, write)
        if not (ws.strategies / f"{name}.rules.json").exists() or yes(f"{name} already exists. Replace it?", False, read, write):
            break
        name = None
    if preset is None:
        options = [("none", "start from nothing")] + [(k, v["description"]) for k, v in rules.PRESETS.items()]
        preset = choose("Start from an example?", options, "1", read, write)
    spec = {"name": name, "indicators": [], **(json.loads(json.dumps(rules.PRESETS[preset])) if preset in rules.PRESETS else {})}
    spec["name"] = name
    if preset in rules.PRESETS:
        write("\nThe example says: " + rules.describe(rules.validate(spec)))
        if yes("Keep it as it is?", True, read, write):
            return rules.save(ws, spec)
        spec = {"name": name, "indicators": [], **{k: v for k, v in spec.items() if k in rules.EXIT_KEYS}}
    write("\nIndicators are the measures your conditions use. Add as many as you need.")
    while len(spec["indicators"]) < rules.MAX_INDICATORS and yes("Add an indicator?", not spec["indicators"], read, write):
        kind = choose("Which one?", [(k, v[2]) for k, v in rules.TYPES.items()], "1", read, write)
        iid = ask("Give it a short name (lowercase, e.g. fast)", kind, lambda t: t if rules.ID.fullmatch(t) and t not in [i["id"] for i in spec["indicators"]] and t not in rules.PRICES else (_ for _ in ()).throw(ValueError("a lowercase name not used yet")), read, write)
        while True:
            ind = {"id": iid, "type": kind}
            for key, default in rules.TYPES[kind][0].items():
                ind[key] = ask(f"  {key}", default, (lambda t: number(t, 0.1, 10)) if key == "deviations" else (lambda t: number(t, 1, rules.MAX_PERIOD, True)), read, write)
            if kind == "macd" and ind["fast"] >= ind["slow"]:
                write("  fast must be below slow: again")
                continue
            break
        spec["indicators"].append(ind)
    names = rules.operand_names({"indicators": spec["indicators"]})
    write("\nWhen to BUY (everything is looked at when a bar closes; the trade starts at the next open):")
    spec["entry"] = _conditions("buy", names, read, write)
    if yes("Leave the trade on conditions too? (otherwise only the stop and the profit target close it)", True, read, write):
        write("When to LEAVE:")
        spec["exit"] = _conditions("leave", names, read, write)
    if yes("Add a stop loss?", True, read, write):
        spec["stoploss"] = -ask("  maximum loss per trade, in percent", 8, lambda t: number(t, 0.1, 90) / 100, read, write)
    if yes("Add a profit target?", False, read, write):
        spec["minimal_roi"] = {"0": ask("  take the profit at, in percent", 6, lambda t: number(t, 0.1, 1000) / 100, read, write)}
    write("\n" + rules.describe(rules.validate(spec)))
    return rules.save(ws, spec)
