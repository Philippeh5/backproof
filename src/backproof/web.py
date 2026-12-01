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

from backproof import data, ml
from backproof.workspace import UsageError, packaged

RUNS = ("backtest", "validate", "stress", "compare", "optimize", "walk-forward", "overfit", "ml", "ml-cv")
ASSETS = {"/favicon.svg": ("favicon.svg", "image/svg+xml"), "/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/charts.js": ("charts.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
MAX_PENDING = 5


class App:
    def __init__(self, ws):
        self.ws, self.jobs, self.lock = ws, {}, threading.Lock()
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

    def overview(self):
        listed = self.strategies()
        reports = sorted(self.ws.results.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True) if self.ws.results.is_dir() else []
        unreadable = {}
        files = data.listing(self.ws, unreadable)
        return {"directory": self.ws.root.name, "strategies": listed.get("strategies", []), "errors": {**listed.get("errors", {}), **unreadable},
                "data": files, "default_symbol": self.ws.config["symbol"], "models": list(ml.MODELS),
                "reports": [p.stem for p in reports[:200]]}

    def arguments(self, body):
        """Only known commands with values checked against what exists reach the command line."""
        kind = body.get("command")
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

    def start(self, body):
        args = self.arguments(body)
        if sum(j["state"] in ("waiting", "running") for j in self.jobs.values()) >= MAX_PENDING:
            raise UsageError("too many runs are already waiting")
        job = {"id": uuid.uuid4().hex[:8], "created": time.time(), "state": "waiting", "command": " ".join(args), "result": None}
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


def server(ws, port, allowed=()):
    """`allowed`: other exact Host names the page answers to, for a private proxy in front of it."""
    app = App(ws)
    threading.Thread(target=app.strategies, daemon=True).start()  # ready before the first visit

    class Handler(BaseHTTPRequestHandler):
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
                if url.path == "/api/jobs":
                    return self.send(200, sorted(app.jobs.values(), key=lambda j: -j["created"])[:50])
                if url.path == "/api/report":
                    found = app.report(parse_qs(url.query).get("name", [""])[0])
                    return self.send(200 if found else 404, found or {"error": "no such report"})
                picture = re.fullmatch(r"/picture/([A-Za-z0-9_-][A-Za-z0-9_.-]*\.png)", url.path)
                if picture and (ws.results / picture[1]).is_file():
                    return self.send(200, (ws.results / picture[1]).read_bytes(), "image/png")
                self.send(404, {"error": "not found"})
            except Exception as e:
                self.send(500, {"error": str(e)[:300]})

        def do_POST(self):
            if not self.local():
                return
            if self.headers.get("X-Backproof") != "1":  # another web page cannot send this header
                return self.send(403, {"error": "refused"})
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 4000:
                    raise UsageError("invalid size")
                body = json.loads(self.rfile.read(size))
                if self.path != "/api/run" or not isinstance(body, dict):
                    raise UsageError("invalid request")
                self.send(200, app.start(body))
            except (UsageError, ValueError, TypeError) as e:
                self.send(400, {"error": str(e)[:300]})
            except Exception as e:
                self.send(500, {"error": str(e)[:300]})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
