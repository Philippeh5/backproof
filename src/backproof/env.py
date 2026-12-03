"""Keys live in a `.env` file next to `backproof.json`, or in environment variables: never in the settings file, never in a result.

The file holds lines `NAME=value`. Variables already set in the environment win. Public price downloads need no key at all.
"""
import os
import re
import stat
import sys

NAME = re.compile(r"[A-Z][A-Z0-9_]{1,60}")
SECRET_WORDS = ("key", "secret", "password", "passphrase", "token", "uid", "apikey", "private")


def read(path):
    """The variables of a .env file. Quotes around a value are removed; blank lines and `#` comments are ignored."""
    found = {}
    if not path.is_file():
        return found
    for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        name, sep, value = text.removeprefix("export ").partition("=")
        name, value = name.strip(), value.strip()
        if not sep or not NAME.fullmatch(name):
            raise ValueError(f"{path.name} line {number} is not NAME=value")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        found[name] = value
    return found


def warn_if_readable(path):
    """Say so, once, when other users of this machine can read the file."""
    if path.is_file() and os.name == "posix" and path.stat().st_mode & (stat.S_IRGRP | stat.S_IROTH):
        print(f"warning: {path} can be read by other users of this machine: run `chmod 600 {path}`", file=sys.stderr)


def get(root, name, default=None):
    """One variable: the environment first, then the .env file of the directory."""
    if name in os.environ:
        return os.environ[name]
    path = root / ".env"
    try:
        value = read(path).get(name)
    except ValueError:
        value = None
    if value is not None:
        warn_if_readable(path)
    return default if value is None else value


def find_secret_fields(settings, where="backproof.json"):
    """Paths of settings whose name says they hold a secret, in a nested settings object."""
    bad = []
    if isinstance(settings, dict):
        for key, value in settings.items():
            low = str(key).lower().replace("_", "").replace("-", "")
            if any(w in low for w in SECRET_WORDS):
                bad.append(f"{where}.{key}")
            else:
                bad += find_secret_fields(value, f"{where}.{key}")
    elif isinstance(settings, list):
        for i, value in enumerate(settings):
            bad += find_secret_fields(value, f"{where}[{i}]")
    return bad


ALLOWED_KEYS = ("BINANCE_API_KEY", "BINANCE_API_SECRET", "BINANCE_TESTNET_API_KEY", "BINANCE_TESTNET_API_SECRET", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
                "COINGECKO_API_KEY", "TWELVEDATA_API_KEY")


def check_value(name, value):
    """Raise ValueError saying what is wrong with a value, before anything is written."""
    if name not in ALLOWED_KEYS:
        raise ValueError(f"{name} is not a setting of backproof")
    if value and not re.fullmatch(r"[A-Za-z0-9_\-+/=:.]{1,300}", value):
        raise ValueError(f"{name}: the value has characters that a key does not have (letters, digits and _ - + / = : . only)")


def set_values(path, updates):
    """Write NAME=value lines into the .env file: other lines (comments, other names) stay, the file is readable by its owner only. An empty value removes the name.
    Only the names of ALLOWED_KEYS are accepted; values are one line, without quotes or spaces."""
    for name, value in updates.items():
        check_value(name, value)
    lines = path.read_text("utf-8").splitlines() if path.is_file() else []
    done, out = set(), []
    for line in lines:
        text = line.strip()
        name = text.removeprefix("export ").partition("=")[0].strip() if text and not text.startswith("#") else None
        if name in updates:
            if name not in done and updates[name]:
                out.append(f"{name}={updates[name]}")
            done.add(name)  # a name written twice in the file is kept once
            continue
        out.append(line)
    out += [f"{n}={v}" for n, v in updates.items() if v and n not in done]
    if os.name == "posix":  # created readable by its owner only from the start
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write("\n".join(out) + "\n")
        path.chmod(0o600)
    else:
        path.write_text("\n".join(out) + "\n", "utf-8")


def which_are_set(root):
    """{name: bool}: which known keys have a value (never the values)."""
    have = {}
    path = root / ".env"
    if path.is_file():
        for line in path.read_text("utf-8").splitlines():  # a broken line elsewhere does not hide the keys that are fine
            text = line.strip().removeprefix("export ")
            name, sep, value = text.partition("=")
            if sep and NAME.fullmatch(name.strip()):
                have[name.strip()] = value.strip().strip("\"'")
    return {n: bool(os.environ.get(n) or have.get(n)) for n in ALLOWED_KEYS}
