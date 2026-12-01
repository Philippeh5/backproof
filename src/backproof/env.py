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
