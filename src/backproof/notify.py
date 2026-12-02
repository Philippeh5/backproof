"""Telegram for `trade`: notices, and the commands of Freqtrade's bot (/status /balance /profit /count /stopentry /startentry /forceexit /stop /start /help)
from the one chat in `TELEGRAM_CHAT_ID` only; a message from any other chat is ignored. There is no command that places an order other than selling
what the bot holds, and none that changes a setting or reads a key.

Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env` (create the bot with @BotFather). Without both, nothing is sent.
A failure to send never stops the bot and never shows the token.
"""
import json
import time
from pathlib import Path
import urllib.request

from backproof import env


def http_post(url, payload, timeout=10):
    request = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as answer:  # noqa: S310 (fixed https host)
        return json.loads(answer.read() or b"null")


class Notifier:
    def __init__(self, token, chat, post=http_post, say=print):
        self.token, self.chat, self.post, self.say = token, chat, post, say
        self.failed, self.offset = False, 0

    @property
    def on(self):
        return bool(self.token and self.chat)

    def send(self, text):
        if not self.on:
            return False
        try:
            self.post(f"https://api.telegram.org/bot{self.token}/sendMessage", {"chat_id": self.chat, "text": text[:3500]})
            return True
        except Exception as e:  # a notice must never stop the bot
            if not self.failed:  # say it once
                self.say(f"  telegram notice failed ({type(e).__name__}); the bot goes on")
            self.failed = True
            return False

    def poll(self, offset, timeout):
        """New messages from the owner's chat: [(update_id, text)]. Other chats are dropped; errors give nothing."""
        if not self.on:
            return []
        try:
            answer = self.post(f"https://api.telegram.org/bot{self.token}/getUpdates", {"offset": offset, "timeout": timeout, "allowed_updates": ["message"]}, timeout + 10)
        except Exception as e:
            if not self.failed:
                self.say(f"  telegram commands failed ({type(e).__name__}); the bot goes on")
            self.failed = True
            return []
        out = []
        for u in (answer or {}).get("result", []):
            m = u.get("message") or {}
            same = str((m.get("chat") or {}).get("id")) == str(self.chat)
            out.append((u["update_id"], (m.get("text") or "").strip() if same else ""))
        return out

    def drain(self):
        """Forget what was sent while the bot was off: an old /forceexit must not run now."""
        got = self.poll(-1, 0)
        if got:
            self.offset = got[-1][0] + 1

    def wait(self, seconds, handle, clock=time.monotonic):
        """Sleep `seconds`, answering commands as they arrive (the long poll is the sleep)."""
        end = clock() + seconds
        while clock() < end:
            if not self.on:
                time.sleep(max(end - clock(), 0))
                return
            for number, text in self.poll(self.offset, int(min(max(end - clock(), 1), 20))):
                self.offset = number + 1
                if text.startswith("/"):
                    self.send(handle(text))
            if self.failed:  # telegram is down: do not spin
                time.sleep(min(5, max(end - clock(), 0)))

    def cycle(self, mode, result):
        """Tell about what happened in one cycle; silent when nothing did."""
        if result.get("halted"):
            return self.send(f"[{mode}] STOP file present: no order sent")
        lines = [f"{o['side']} {o['units']:g} {o['pair']} (~{o['expected_price']:g}): {result['outcomes'].get(o['client_id'])}" for o in result.get("orders", [])]
        if result.get("differences"):
            lines.append(f"DIFFERENCES between the strategy and the exchange: {result['differences']}")
        return self.send(f"[{mode}] " + "\n".join(lines)) if lines else False


def from_env(root, say=print):
    return Notifier(env.get(root, "TELEGRAM_BOT_TOKEN"), env.get(root, "TELEGRAM_CHAT_ID"), say=say)


HELP = ("/status open trades · /balance free money · /profit realised profit · /count open trades · /stopentry no new trade · /startentry again · "
        "/forceexit <pair|all> sell what the bot holds · /stop no order at all · /start orders again · /help")


class Control:
    """What the commands can do to a running bot, and nothing else. `stop_entries` is read by the cycle."""

    def __init__(self, venue, journal, pairs, limits, stop_file, version):
        self.venue, self.journal, self.pairs, self.limits, self.stop_file, self.version = venue, journal, pairs, limits, stop_file, version
        self.stop_entries = False

    def __call__(self, text):
        from backproof import live
        name, _, rest = text.partition(" ")
        name = name.lower().split("@")[0]
        book = live.Book(self.journal)
        held = book.positions()
        try:
            if name in ("/help", "/start_help"):
                return HELP
            if name == "/version":
                return f"backproof {self.version}"
            if name in ("/status", "/count"):
                if name == "/count":
                    return f"open trades: {len(held)} of {self.limits.max_open}"
                if not held:
                    return "no open trade"
                return "\n".join(f"{p}: {u:g} units, about {u * self.venue.price(p):,.2f} {live.venue_quote(p)}" for p, u in held.items())
            if name == "/balance":
                return "\n".join(f"{q}: {self.venue.free_quote(f'X/{q}'):,.2f} free" for q in dict.fromkeys(live.venue_quote(p) for p in self.pairs))
            if name == "/profit":
                total = sum(p for _, p in book._walk()[1])
                return f"realised profit of the bot: {total:+,.2f}; lost today: {book.lost_today():,.2f}"
            if name == "/stopentry":
                self.stop_entries = True
                return "no new trade will be opened; open trades follow the strategy (/startentry to allow again)"
            if name == "/startentry":
                self.stop_entries = False
                return "new trades are allowed again"
            if name == "/stop":
                Path(self.stop_file).write_text("stopped from Telegram\n")
                return "stopped: no order is sent until /start"
            if name == "/start":
                Path(self.stop_file).unlink(missing_ok=True)
                return "orders are sent again"
            if name == "/forceexit":
                targets = list(held) if rest.strip().lower() == "all" else [rest.strip().upper()]
                targets = [t for t in targets if t in held]
                if not targets:
                    return "nothing to sell there: " + (", ".join(held) or "no open trade")
                orders = [live.Order(live.client_id("force", p, live.now_utc().isoformat(), "exit"), p, "sell", live.round_down(self.venue, p, held[p]), True, self.venue.price(p)) for p in targets]
                out = live.execute(self.venue, orders, self.journal, None, None)
                return "; ".join(f"sell {o.units:g} {o.pair}: {out[o.client_id]}" for o in orders)
            return "unknown command. " + HELP
        except Exception as e:  # a command never stops the bot
            return f"{name} failed: {type(e).__name__}: {str(e)[:200]}"
