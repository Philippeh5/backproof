"""A small local web page over the command line: run a check, read the reports.

Listens on 127.0.0.1 only and answers only to that name. There is no password. Running a strategy executes your Python files,
so never expose the page to a network you do not control. To use it from another machine, open an SSH tunnel, or put it behind a
private proxy that authenticates (a personal VPN) and name that proxy's address with `--allow-host`.
"""
import json
import re
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from backproof import data, env, forms, ids, ml, rules, settings
from backproof.workspace import UsageError, Workspace, packaged

DOWNLOAD_PAIRS, DOWNLOAD_BARS, DOWNLOAD_DAYS = 20, ("1m", "5m", "15m", "30m", "1h", "4h", "1d"), 3650
RUNS = ("backtest", "validate", "stress", "compare", "optimize", "walk-forward", "overfit", "ml", "ml-cv")
ASSETS = {"/favicon.svg": ("favicon.svg", "image/svg+xml"), "/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/charts.js": ("charts.js", "text/javascript"), "/wizard.js": ("wizard.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
MAX_PENDING = 5


HELP_PAGES = ("start", "strategies", "backtest", "validation", "live", "words")
NAME_ONLY = re.compile(r"[A-Za-z][A-Za-z0-9_]{1,40}")


class App:
    def __init__(self, ws, allow_keys=False):
        self.ws, self.jobs, self.lock, self.allow_keys = ws, {}, threading.Lock(), allow_keys
        self.listed, self.listed_for = None, None

    def command(self, *args):
        """Run the command line in a separate process: a crashing strategy cannot take the page down."""
        out = subprocess.run([sys.executable, "-m", "backproof", "--dir", str(self.ws.root), *args, "--json"], capture_output=True, text=True, timeout=3600)
        try:
            return out.returncode, json.loads(out.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return 3, {"error": (out.stderr or out.stdout).strip()[-800:] or "no output"}

    def strategies(self):
        """`list-strategies`, run again only when a strategy file or the settings changed: it takes a few seconds."""
        files = [*sorted(self.ws.strategies.glob("*.py")), self.ws.root / "backproof.json"]
        state = tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size) for f in files if f.is_file())
        if state != self.listed_for:
            code, listed = self.command("list-strategies")
            if code:
                return listed
            self.listed, self.listed_for = listed, state
        return self.listed

    def exchanges(self):
        if not hasattr(self, "_exchanges"):
            code, found = self.command("list-exchanges")
            self._exchanges = [e["exchange"] for e in found if e["exchange"] not in ("coingecko", "twelvedata", "...")] if code == 0 and isinstance(found, list) else ["binance"]
        return self._exchanges

    def reload(self):
        self.ws = Workspace(self.ws.root)
        self.listed_for = None

    def settings_view(self):
        return {"settings": settings.current(self.ws), "keys": env.which_are_set(self.ws.root), "keys_enabled": self.allow_keys, "exchanges": self.exchanges(),
                "timeframes": list(ids.SECONDS), "directory": self.ws.root.name}

    def save_settings(self, body):
        changes = body.get("changes")
        if not isinstance(changes, dict) or not changes or len(changes) > 20:
            raise UsageError("nothing to change")
        with settings.LOCK:  # the reload must not read the file while another save has it in a refused state
            out = settings.apply(self.ws.root, changes)
            self.reload()
        return {"settings": out}

    def save_keys(self, body):
        if not self.allow_keys:
            raise UsageError("saving keys from this page is switched off. Start the page with `backproof web --allow-keys` on your own machine, or use `backproof setup` in a terminal")
        values = body.get("values")
        if not isinstance(values, dict) or not values or any(not isinstance(v, str) for v in values.values()):
            raise UsageError("nothing to save")
        try:
            env.set_values(self.ws.root / ".env", values)
        except ValueError as e:
            raise UsageError(str(e)) from None
        return {"keys": env.which_are_set(self.ws.root)}  # which ones are set, never the values

    def coverage(self, query):
        """Which stored candle files exist for these pairs and bar length."""
        exchange = (query.get("exchange") or [self.ws.config["exchange"]["name"]])[0]
        frame = (query.get("timeframe") or [self.ws.config["timeframe"]])[0]
        pairs = [p for p in (query.get("pairs") or [""])[0].replace(",", " ").split() if p]
        if frame not in ids.SECONDS or not 0 < len(pairs) <= 50:
            raise UsageError("give 1 to 50 pairs and a known bar length")
        files = {d["symbol"]: d for d in data.listing(self.ws)}
        out = []
        for pair in pairs:
            stem = ids.stem(exchange, ids.check_pair(pair), frame)
            found = files.get(stem)
            out.append({"pair": pair, "file": stem, "rows": found["rows"] if found else 0, "first": found["first"][:10] if found else None, "last": found["last"][:16] if found else None})
        return {"timeframe": frame, "exchange": exchange, "pairs": out}

    def builder(self):
        return {"types": {k: {"params": v[0], "outputs": list(v[1]), "text": v[2]} for k, v in rules.TYPES.items()}, "ops": rules.OPS, "prices": list(rules.PRICES), "times": list(rules.TIMES),
                "presets": {k: {**v, "name": k} for k, v in rules.PRESETS.items()}, "timeframes": list(ids.SECONDS)}

    def describe_rules(self, body):
        try:
            spec = rules.validate(body.get("spec"))
        except (UsageError, TypeError, ValueError, AttributeError) as e:  # a half-written strategy is normal while typing: an answer, not an error
            return {"error": str(e)[:300]}
        return {"text": rules.describe(spec) or "Nothing to say yet.", "parameters": rules.parameters(spec), "spec": spec}

    def save_rules(self, body):
        path = rules.save(self.ws, body.get("spec"), overwrite=body.get("overwrite") is True)
        self.reload()
        return {"saved": path.name, "text": rules.describe(rules.validate(json.loads(path.read_text("utf-8"))))}

    def read_rules(self, name):
        if not NAME_ONLY.fullmatch(name or ""):
            raise UsageError("unknown strategy")
        path = self.ws.strategies / f"{name}.rules.json"
        if not path.is_file():
            raise UsageError("this strategy was not made with the builder")
        return {"spec": json.loads(path.read_text("utf-8"))}

    def delete_rules(self, body):
        name = body.get("name")
        if not isinstance(name, str) or not NAME_ONLY.fullmatch(name):
            raise UsageError("unknown strategy")
        path = self.ws.strategies / f"{name}.rules.json"
        if not path.is_file():
            raise UsageError("only strategies made with the builder can be deleted here")
        path.unlink()
        self.reload()
        return {"deleted": name}

    def help(self, name):
        if name not in HELP_PAGES:
            raise UsageError("no such help page")
        return {"name": name, "text": (packaged("webui") / "help" / f"{name}.md").read_text("utf-8"), "pages": list(HELP_PAGES)}

    def overview(self):
        listed = self.strategies()
        reports = sorted(self.ws.results.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True) if self.ws.results.is_dir() else []
        unreadable = {}
        files = data.listing(self.ws, unreadable)
        return {"directory": self.ws.root.name, "builder_made": sorted(p.name[: -len(".rules.json")] for p in self.ws.strategies.glob("*.rules.json")),
                "strategies": listed.get("strategies", []), "errors": {**listed.get("errors", {}), **unreadable},
                "data": files, "default_symbol": self.ws.config["symbol"], "models": list(ml.MODELS),
                "exchanges": self.exchanges(), "exchange": self.ws.config["exchange"]["name"],
                "reports": [p.stem for p in reports[:200]]}

    def arguments(self, body):
        """Only known commands with values checked against what exists reach the command line."""
        kind = body.get("command")
        if kind == "download-data":
            return self.download_arguments(body)
        if kind not in RUNS:
            raise UsageError("unknown command")
        symbols = {d["symbol"] for d in data.listing(self.ws)}
        listed = self.strategies().get("strategies", []) if kind not in ("ml", "ml-cv") else []
        several = {s["name"] for s in listed if s.get("multi")}
        if body.get("strategy") in several:
            return self.multi_arguments(kind, body, symbols)
        symbol = body.get("symbol")
        if symbol not in symbols:
            raise UsageError("unknown data file")
        args = [kind, "--symbol", symbol]
        if kind in ("ml", "ml-cv"):
            models = body.get("models")
            if not isinstance(models, list) or not models or any(m not in ml.MODELS for m in models):
                raise UsageError("choose at least one model")
            return args + ["--models", *models]
        known = {s["name"] for s in listed if s["name"] not in several}  # `compare` takes one-market strategies only
        chosen = body.get("strategies") if kind == "compare" else [body.get("strategy")]
        if not isinstance(chosen, list) or not chosen or any(s not in known for s in chosen):
            raise UsageError("unknown strategy")
        args += ["-s", *chosen]
        if body.get("detail"):
            if kind not in ("backtest", "validate", "stress") or body["detail"] not in symbols:
                raise UsageError("unknown detail file")
            args += ["--detail", body["detail"]]
        return args

    def download_arguments(self, body):
        """Public candles only: no key is ever used from this page, and the amount is limited."""
        exchange, pairs, frames, days = body.get("exchange"), body.get("pairs"), body.get("timeframes"), body.get("days")
        if not isinstance(exchange, str) or not re.fullmatch(r"[a-z0-9_]{2,40}", exchange) or exchange in ("coingecko", "twelvedata"):
            raise UsageError("choose an exchange that gives public candles")
        if not isinstance(pairs, list) or not 0 < len(pairs) <= DOWNLOAD_PAIRS or any(
                not isinstance(p, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,40}/[A-Za-z0-9._-]{1,40}(:[A-Za-z0-9._-]{1,40})?", p) for p in pairs):
            raise UsageError(f"give 1 to {DOWNLOAD_PAIRS} pairs written like BTC/USDT (no patterns here)")
        if not isinstance(frames, list) or not 0 < len(frames) <= 3 or any(f not in DOWNLOAD_BARS for f in frames):
            raise UsageError("choose 1 to 3 bar lengths")
        if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= DOWNLOAD_DAYS:
            raise UsageError(f"days: a whole number from 1 to {DOWNLOAD_DAYS}")
        mode = ["--trading-mode", "futures"] if body.get("futures") is True else []
        return ["download-data", "--exchange", exchange, "--pairs", *pairs, "--timeframes", *frames, "--days", str(days),
                "--max-pairs", str(DOWNLOAD_PAIRS), "--max-bars", "3000000", *mode]

    def multi_arguments(self, kind, body, symbols):
        if kind not in ("backtest", "validate", "optimize", "walk-forward", "overfit"):
            raise UsageError(f"{kind} does not run strategies on several markets")
        chosen = body.get("symbols")
        if (not isinstance(chosen, list) or len(chosen) < 2 or len(set(map(str, chosen))) != len(chosen)
                or any(s not in symbols for s in chosen)):
            raise UsageError("choose at least two different data files")
        if body.get("detail"):
            raise UsageError("finer data is not used on several markets")
        return [kind, "-s", body["strategy"], "--symbols", *chosen]

    def form_spec(self, mode, name):
        if mode not in forms.MODES or (name and not re.fullmatch(r"[A-Za-z0-9_]{1,60}", name)):
            raise UsageError("unknown mode or strategy")
        code, found = self.command("form-spec", mode, *(["-s", name] if name else []))
        if code:
            raise UsageError(str(found.get("error", "no spec"))[:300])
        return found

    def form_command(self, body):
        """The command of a form as text. Nothing is run: this is how `trade` is offered, to be pasted in your own terminal."""
        mode = body.get("mode")
        values = forms.from_web(mode, body)
        return {"command": forms.command_text(mode, values)}

    def start(self, body):
        if body.get("command") == "form":
            if body.get("mode") == "trade":
                raise UsageError("trade is never started from this page: copy its command into your terminal")
            args = forms.argv(body.get("mode"), forms.from_web(body.get("mode"), body))
        else:
            args = self.arguments(body)
        if sum(j["state"] in ("waiting", "running") for j in self.jobs.values()) >= MAX_PENDING:
            raise UsageError("too many runs are already waiting")
        job = {"id": uuid.uuid4().hex[:8], "created": time.time(), "state": "waiting", "command": " ".join(args), "result": None}
        for old in sorted((j for j in self.jobs.values() if j["state"] not in ("waiting", "running")), key=lambda j: j["created"])[:-60]:
            self.jobs.pop(old["id"], None)  # only the newest sixty finished runs are kept
        self.jobs[job["id"]] = job
        threading.Thread(target=self.work, args=(job, args), daemon=True).start()
        return job

    def work(self, job, args):
        with self.lock:  # one run at a time
            job["state"] = "running"
            try:
                code, result = self.command(*args)
            except subprocess.TimeoutExpired:
                code, result = 3, {"error": "stopped after one hour"}
            job["result"] = result
            job["state"] = "done" if code == 0 else "rejected" if code == 1 else "failed"

    def report(self, name):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or name.startswith("."):
            return None
        path = self.ws.results / f"{name}.md"
        if not path.is_file():
            return None
        try:
            found = json.loads(path.with_suffix(".json").read_text("utf-8"), parse_constant=lambda _: None)  # no NaN for a browser
        except (OSError, ValueError):
            found = None
        return {"name": name, "text": path.read_text("utf-8"), "data": found if isinstance(found, dict) else None,
                "picture": f"/picture/{name}.png" if path.with_suffix(".png").is_file() else None}


def server(ws, port, allowed=(), allow_keys=False):
    """`allowed`: other exact Host names the page answers to, for a private proxy in front of it."""
    app = App(ws, allow_keys)
    threading.Thread(target=app.strategies, daemon=True).start()  # ready before the first visit

    class Handler(BaseHTTPRequestHandler):
        timeout = 30  # a request that stalls does not hold a thread forever

        def log_message(self, *args):
            pass

        def send(self, code, body, kind="application/json"):
            payload = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
            try:
                self.reply(code, payload, kind)
            except (BrokenPipeError, ConnectionResetError):  # the reader left
                pass

        def reply(self, code, payload, kind):
            self.send_response(code)
            for key, value in (("Content-Type", f"{kind}; charset=utf-8"), ("Content-Length", str(len(payload))), ("Cache-Control", "no-store"),
                               ("X-Content-Type-Options", "nosniff"), ("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")):
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(payload)

        def local(self):
            real = self.server.server_address[1]
            if self.headers.get("Host") in (f"127.0.0.1:{real}", f"localhost:{real}", *allowed):
                return True
            self.send(403, {"error": "host refused"})
            return False

        def do_GET(self):
            if not self.local():
                return
            url = urlsplit(self.path)
            try:
                if url.path in ASSETS:
                    name, kind = ASSETS[url.path]
                    return self.send(200, (packaged("webui") / name).read_bytes(), kind)
                if url.path == "/api/overview":
                    return self.send(200, app.overview())
                if url.path == "/api/settings":
                    return self.send(200, app.settings_view())
                if url.path == "/api/coverage":
                    return self.send(200, app.coverage(parse_qs(url.query)))
                if url.path == "/api/builder":
                    return self.send(200, app.builder())
                if url.path == "/api/rules":
                    return self.send(200, app.read_rules(parse_qs(url.query).get("name", [""])[0]))
                if url.path == "/api/help":
                    return self.send(200, app.help(parse_qs(url.query).get("name", ["start"])[0]))
                if url.path == "/api/form":
                    query = parse_qs(url.query)
                    return self.send(200, app.form_spec(query.get("mode", [""])[0], query.get("strategy", [""])[0] or None))
                if url.path == "/api/jobs":
                    return self.send(200, sorted(app.jobs.values(), key=lambda j: -j["created"])[:50])
                if url.path == "/api/report":
                    found = app.report(parse_qs(url.query).get("name", [""])[0])
                    return self.send(200 if found else 404, found or {"error": "no such report"})
                picture = re.fullmatch(r"/picture/([A-Za-z0-9_-][A-Za-z0-9_.-]*\.png)", url.path)
                if picture and (ws.results / picture[1]).is_file():
                    return self.send(200, (ws.results / picture[1]).read_bytes(), "image/png")
                self.send(404, {"error": "not found"})
            except UsageError as e:
                self.send(400, {"error": str(e)[:300]})
            except Exception as e:
                self.send(500, {"error": str(e)[:300]})

        def do_POST(self):
            if not self.local():
                return
            if self.headers.get("X-Backproof") != "1":  # another web page cannot send this header
                return self.send(403, {"error": "refused"})
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 30000:
                    raise UsageError("invalid size")
                body = json.loads(self.rfile.read(size))
                posts = {"/api/run": app.start, "/api/form-command": app.form_command, "/api/save-settings": app.save_settings, "/api/save-keys": app.save_keys,
                         "/api/save-rules": app.save_rules, "/api/describe-rules": app.describe_rules, "/api/delete-rules": app.delete_rules}
                if self.path not in posts or not isinstance(body, dict):
                    raise UsageError("invalid request")
                self.send(200, posts[self.path](body))
            except (UsageError, ValueError, TypeError) as e:
                self.send(400, {"error": str(e)[:300]})
            except Exception as e:
                self.send(500, {"error": str(e)[:300]})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
