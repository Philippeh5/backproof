"""Binance spot, through the ccxt library: the only file of backproof that can send an order.

What it may call is a short list (markets, one ticker, create and fetch an order, open orders, the trades of an order, amount precision).
There is no call for balances, withdrawals, transfers, borrowing or futures, and a test fails if this file ever mentions one. Keys come
from `.env`: `BINANCE_TESTNET_API_KEY` and `BINANCE_TESTNET_API_SECRET` for the sandbox (the default), `BINANCE_API_KEY` and
`BINANCE_API_SECRET` for real money. Use keys limited to trading only. A key or a secret never appears in a message.
"""
from backproof import env, live
from backproof.errors import UsageError

ALLOWED = ("load_markets", "market", "fetch_ticker", "create_order", "fetch_order", "fetch_open_orders", "fetch_my_trades", "amount_to_precision", "price_to_precision", "fetch_balance", "cancel_order")


class BinanceSpot(live.Venue):
    name = "binance"
    spot = True

    def __init__(self, root, sandbox=True, ccxt_module=None):
        if ccxt_module is None:
            try:
                import ccxt as ccxt_module
            except ImportError:
                raise UsageError("live trading needs the ccxt library: pip install 'backproof[exchanges]'") from None
        self.ccxt, self.sandbox = ccxt_module, bool(sandbox)
        prefix = "BINANCE_TESTNET_" if sandbox else "BINANCE_"
        self._key, self._secret = env.get(root, prefix + "API_KEY"), env.get(root, prefix + "API_SECRET")
        if not self._key or not self._secret:
            raise UsageError(f"put {prefix}API_KEY and {prefix}API_SECRET in the .env file next to backproof.json "
                             f"({'testnet keys from testnet.binance.vision' if sandbox else 'keys limited to trading only'})")
        self._exchange = ccxt_module.binance({"apiKey": self._key, "secret": self._secret, "enableRateLimit": True, "verbose": False,
                                              "options": {"defaultType": "spot"}})
        if sandbox:
            self._exchange.set_sandbox_mode(True)
        self._check_endpoint()
        self._call("load_markets")

    def _scrub(self, text):
        for secret in (self._key, self._secret):
            if secret:
                text = text.replace(secret, "***")
        return text

    def _check_endpoint(self):
        """Sandbox must talk to the testnet and real money must not: checked in both directions before anything is sent."""
        urls = self._exchange.urls.get("api", {})
        found = list(urls.values()) if isinstance(urls, dict) else [urls]
        testnet = [("testnet" in str(u)) for u in found]
        if self.sandbox and not (testnet and all(testnet)):
            raise UsageError("sandbox mode is not pointing at the testnet: nothing was sent")
        if not self.sandbox and any(testnet):
            raise UsageError("live mode is pointing at a testnet: nothing was sent")

    def _call(self, name, *args):
        if name not in ALLOWED:
            raise UsageError(f"the call {name} is not allowed")
        try:
            return getattr(self._exchange, name)(*args)
        except Exception as e:
            raise self._translate(e) from None

    def _translate(self, e):
        c = self.ccxt
        text = self._scrub(f"{type(e).__name__}: {e}")[:300]
        if isinstance(e, (c.AuthenticationError, c.PermissionDenied)):
            return UsageError(f"the exchange refused the key: {text}")
        if isinstance(e, c.OrderNotFound):
            return LookupError(text)
        if isinstance(e, (c.InsufficientFunds, c.InvalidOrder, c.BadRequest)):
            return live.Rejected(text)
        return live.Timeout(text)  # a network problem or anything unclear: the outcome is unknown, so it is asked about, not repeated

    def price(self, pair):
        last = self._call("fetch_ticker", pair).get("last")
        if not last:
            raise live.Timeout("the exchange gave no last price")
        return float(last)

    def rules(self, pair):
        limits = self._call("market", pair).get("limits", {})
        return {"step": None, "min_units": (limits.get("amount") or {}).get("min"), "min_cost": (limits.get("cost") or {}).get("min")}

    def free_quote(self, pair):
        quote = self._call("market", pair)["quote"]
        return float((self._call("fetch_balance").get("free") or {}).get(quote) or 0.0)

    def round_units(self, pair, units):
        return float(self._call("amount_to_precision", pair, units))

    def place(self, order):
        params = {"newClientOrderId": order.client_id}
        if order.kind == "limit":
            self._call("create_order", order.pair, "limit", order.side, order.units, order.price, {**params, "timeInForce": "GTC"})
        elif order.kind == "stop":  # a stop-limit sell: triggered at `price`, then a limit order at `limit`
            self._call("create_order", order.pair, "STOP_LOSS_LIMIT", order.side, order.units, order.limit, {**params, "stopPrice": order.price, "timeInForce": "GTC"})
        else:
            self._call("create_order", order.pair, "market", order.side, order.units, None, params)

    def cancel(self, pair, client_id):
        try:
            self._call("cancel_order", "", pair, {"origClientOrderId": client_id})
        except LookupError:
            pass  # not found: it is already closed

    def quote(self, pair):
        t = self._call("fetch_ticker", pair)
        return {"bid": t.get("bid"), "ask": t.get("ask"), "last": t.get("last")}

    def round_price(self, pair, price):
        return float(self._call("price_to_precision", pair, price))

    def find(self, pair, client_id):
        try:
            found = self._call("fetch_order", "", pair, {"origClientOrderId": client_id})
        except LookupError:
            return None
        filled = float(found.get("filled") or 0.0)
        fees = {"base": 0.0, "quote": 0.0}
        if filled > 0:
            market = self._call("market", pair)
            for t in self._call("fetch_my_trades", pair, None, None, {"orderId": found["id"]}):
                fee = t.get("fee") or {}
                for kind in ("base", "quote"):
                    if fee.get("currency") == market[kind]:
                        fees[kind] += float(fee.get("cost") or 0.0)
        return {"status": found.get("status"), "filled": filled, "average": float(found.get("average") or found.get("price") or 0.0),
                "fee_base": fees["base"], "fee_quote": fees["quote"]}

    def open_orders(self):
        return [o.get("clientOrderId") for o in self._call("fetch_open_orders")]
