"""The Binance spot adapter against a strict fake of the ccxt library. It is not, and cannot be, tested against a real exchange here."""
import re
import types
from pathlib import Path

import pytest

from backproof import live, venues
from backproof.venues import binance_spot
from backproof.workspace import UsageError

SECRET = "SECRET-d41d8cd98f00b204e9800998ecf8427e"
KEY = "KEY-9a8b7c6d5e4f"


class NetworkError(Exception):
    pass


class RequestTimeout(NetworkError):
    pass


class ExchangeError(Exception):
    pass


class AuthenticationError(ExchangeError):
    pass


class PermissionDenied(ExchangeError):
    pass


class InsufficientFunds(ExchangeError):
    pass


class InvalidOrder(ExchangeError):
    pass


class OrderNotFound(InvalidOrder):
    pass


class BadRequest(ExchangeError):
    pass


class FakeBinance:
    """Every call is recorded, and anything that is not an ordinary market-data or order call does not exist."""

    calls = []
    script = []
    book = {}

    def __init__(self, config):
        self.config = config
        self.urls = {"api": {"public": "https://api.binance.com/api/v3", "private": "https://api.binance.com/api/v3"},
                     "test": {"public": "https://testnet.binance.vision/api/v3", "private": "https://testnet.binance.vision/api/v3"}}

    def set_sandbox_mode(self, enabled):
        if enabled:
            self.urls["api"] = dict(self.urls["test"])

    def _do(self, name, *args):
        FakeBinance.calls.append((name, args))
        step = FakeBinance.script.pop(0) if FakeBinance.script and FakeBinance.script[0][0] == name else None
        if step and step[1] == "raise":
            raise step[2]
        return step

    def load_markets(self):
        self._do("load_markets")

    def market(self, symbol):
        return {"base": "BTC", "quote": "USDT", "limits": {"amount": {"min": 0.0001}, "cost": {"min": 10.0}}}

    def fetch_ticker(self, symbol):
        self._do("fetch_ticker", symbol)
        return {"last": 50000.0}

    def price_to_precision(self, symbol, price):
        return f"{price:.2f}"

    def cancel_order(self, id, symbol, params):
        self._do("cancel_order", id, symbol, params)
        if params["origClientOrderId"] not in FakeBinance.book:
            raise OrderNotFound("unknown order")
        FakeBinance.book[params["origClientOrderId"]]["status"] = "canceled"

    def fetch_balance(self):
        self._do("fetch_balance")
        return {"free": {"USDT": 1234.5}, "total": {"USDT": 1300.0}}

    def amount_to_precision(self, symbol, amount):
        return f"{int(amount * 100000) / 100000:.5f}"

    def create_order(self, symbol, kind, side, amount, price, params):
        step = self._do("create_order", symbol, kind, side, amount, price, params)
        if step and step[1] == "accept_then_timeout":
            FakeBinance.book[params["newClientOrderId"]] = {"id": "1", "status": "closed", "filled": amount, "average": 50000.0}
            raise RequestTimeout(f"timed out for {SECRET}")
        FakeBinance.book[params["newClientOrderId"]] = {"id": "1", "status": "closed", "filled": amount, "average": 50000.0}

    def fetch_order(self, id, symbol, params):
        step = self._do("fetch_order", id, symbol, params)
        if step and step[1] == "raise":
            raise step[2]
        found = FakeBinance.book.get(params["origClientOrderId"])
        if found is None:
            raise OrderNotFound("no such order")
        return found

    def fetch_open_orders(self):
        self._do("fetch_open_orders")
        return []

    def fetch_my_trades(self, symbol, since, limit, params):
        self._do("fetch_my_trades", symbol, params)
        order = next(v for v in FakeBinance.book.values() if v["id"] == params["orderId"])
        return [{"fee": {"currency": "BTC", "cost": order["filled"] * 0.001}}]

    def __getattr__(self, name):
        raise AttributeError(f"{name} is not part of the strict fake: the adapter must not call it")


def fake_ccxt():
    FakeBinance.calls, FakeBinance.script, FakeBinance.book = [], [], {}
    return types.SimpleNamespace(binance=FakeBinance, NetworkError=NetworkError, RequestTimeout=RequestTimeout, ExchangeError=ExchangeError,
                                 AuthenticationError=AuthenticationError, PermissionDenied=PermissionDenied, InsufficientFunds=InsufficientFunds,
                                 InvalidOrder=InvalidOrder, OrderNotFound=OrderNotFound, BadRequest=BadRequest)


@pytest.fixture()
def root(tmp_path):
    (tmp_path / ".env").write_text(f"BINANCE_TESTNET_API_KEY={KEY}\nBINANCE_TESTNET_API_SECRET={SECRET}\nBINANCE_API_KEY=live-{KEY}\nBINANCE_API_SECRET=live-{SECRET}\n")
    (tmp_path / ".env").chmod(0o600)
    return tmp_path


def order(side="buy", units=0.002, bar="b"):
    return live.Order(live.client_id("S", "BTC/USDT", bar, "enter" if side == "buy" else "exit"), "BTC/USDT", side, units, side == "sell", 50000.0)


def test_the_sandbox_is_the_default_and_uses_its_own_keys_and_endpoint(root):
    venue = binance_spot.BinanceSpot(root, True, fake_ccxt())
    assert venue._exchange.config["apiKey"] == KEY and "testnet" in venue._exchange.urls["api"]["private"]
    real = binance_spot.BinanceSpot(root, False, fake_ccxt())
    assert real._exchange.config["apiKey"] == f"live-{KEY}" and "testnet" not in str(real._exchange.urls["api"])


def test_the_endpoint_is_checked_in_both_directions_before_anything_is_sent(root):
    class NoSandbox(FakeBinance):
        def set_sandbox_mode(self, enabled):
            pass

    module = fake_ccxt()
    module.binance = NoSandbox
    with pytest.raises(UsageError, match="not pointing at the testnet"):
        binance_spot.BinanceSpot(root, True, module)
    assert not [c for c in FakeBinance.calls if c[0] == "create_order"]

    class AlwaysTestnet(FakeBinance):
        def __init__(self, config):
            super().__init__(config)
            self.urls["api"] = dict(self.urls["test"])

    module.binance = AlwaysTestnet
    with pytest.raises(UsageError, match="pointing at a testnet"):
        binance_spot.BinanceSpot(root, False, module)


def test_missing_keys_are_named_without_showing_any_value(tmp_path):
    (tmp_path / ".env").write_text(f"BINANCE_API_KEY={KEY}\n")
    with pytest.raises(UsageError) as caught:
        binance_spot.BinanceSpot(tmp_path, True, fake_ccxt())
    assert "BINANCE_TESTNET_API_KEY" in str(caught.value) and KEY not in str(caught.value)


def test_an_order_is_a_market_order_with_its_client_id_and_nothing_else(root):
    venue = binance_spot.BinanceSpot(root, True, fake_ccxt())
    sent = order()
    venue.place(sent)
    name, args = next(c for c in FakeBinance.calls if c[0] == "create_order")
    assert args == ("BTC/USDT", "market", "buy", 0.002, None, {"newClientOrderId": sent.client_id}) and len(sent.client_id) <= 36
    assert re.fullmatch(r"[A-Za-z0-9_-]{1,36}", sent.client_id)
    assert venue.find("BTC/USDT", sent.client_id)["filled"] == 0.002 and venue.find("BTC/USDT", "bpunknown") is None
    assert {c[0] for c in FakeBinance.calls} <= set(binance_spot.ALLOWED)


def test_a_fee_paid_in_the_coin_bought_is_not_held(root, tmp_path):
    venue = binance_spot.BinanceSpot(root, True, fake_ccxt())
    book = live.Journal(tmp_path / "live" / "j.jsonl")
    live.execute(venue, [order()], book)
    assert live.Book(book).positions() == {"BTC/USDT": pytest.approx(0.002 * 0.999)}


def test_an_order_accepted_and_then_timed_out_is_found_and_never_sent_twice(root, tmp_path):
    venue = binance_spot.BinanceSpot(root, True, fake_ccxt())
    FakeBinance.script = [("create_order", "accept_then_timeout")]
    book = live.Journal(tmp_path / "live" / "j.jsonl")
    sent = order()
    assert live.execute(venue, [sent], book) == {sent.client_id: "filled"}
    assert live.execute(venue, [sent], book) == {sent.client_id: "already_there"}
    assert len([c for c in FakeBinance.calls if c[0] == "create_order"]) == 1


def test_exchange_errors_become_rejections_unknowns_or_a_refused_key(root, tmp_path):
    book = live.Journal(tmp_path / "live" / "j.jsonl")
    for error, outcome in ((InsufficientFunds("balance too low"), "rejected"), (InvalidOrder("below the minimum notional"), "rejected"), (BadRequest("bad"), "rejected"),
                           (RequestTimeout("slow"), "unknown"), (ExchangeError("maintenance"), "unknown")):
        venue = binance_spot.BinanceSpot(root, True, fake_ccxt())
        FakeBinance.script = [("create_order", "raise", error)]
        sent = order(bar=type(error).__name__)
        assert live.execute(venue, [sent], book)[sent.client_id] == outcome, error
    venue = binance_spot.BinanceSpot(root, True, fake_ccxt())
    FakeBinance.script = [("create_order", "raise", AuthenticationError("invalid key"))]
    with pytest.raises(UsageError, match="refused the key"):
        live.execute(venue, [order(bar="auth")], book)


def test_a_secret_inside_an_exception_never_reaches_a_message_or_the_journal(root, tmp_path):
    venue = binance_spot.BinanceSpot(root, True, fake_ccxt())
    book = live.Journal(tmp_path / "live" / "j.jsonl")
    for error in (InsufficientFunds(f"funds for {SECRET} and {KEY}"), AuthenticationError(f"bad {SECRET}"), RequestTimeout(f"timeout {KEY}")):
        FakeBinance.script = [("create_order", "raise", error)]
        try:
            live.execute(venue, [order(bar=str(id(error)))], book)
        except UsageError as e:
            assert SECRET not in str(e) and KEY not in str(e)
    assert SECRET not in book.path.read_text() and KEY not in book.path.read_text()


def test_only_the_allowed_calls_exist_and_the_source_never_mentions_money_movements(root):
    venue = binance_spot.BinanceSpot(root, True, fake_ccxt())
    for name in ("withdraw", "transfer", "borrow_margin", "create_deposit_address"):
        with pytest.raises(UsageError, match="not allowed"):
            venue._call(name)
    import ast
    tree = ast.parse(Path(binance_spot.__file__).read_text())
    tree.body = tree.body[1:]  # the module docstring says what the file does not do
    names = [n.id for n in ast.walk(tree) if isinstance(n, ast.Name)] + [n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)]
    names += [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    text = " ".join(names).lower().replace("fetch_my_trades", "")
    for word in ("withdraw", "transfer", "borrow", "loan", "margin", "future", "leverage", "deposit", "swap"):
        assert word not in text, word


def test_other_exchanges_are_refused_until_their_adapter_is_reviewed(root):
    with pytest.raises(UsageError, match="only available on binance"):
        venues.get("kraken", root, True)


def test_the_free_balance_is_read_only_for_the_quote_currency_and_nothing_else(root):
    venue = binance_spot.BinanceSpot(root, True, fake_ccxt())
    assert venue.free_quote("BTC/USDT") == 1234.5


def test_limit_stop_and_cancel_orders_use_the_documented_calls_and_nothing_else(root):
    venue = binance_spot.BinanceSpot(root, True, fake_ccxt())
    FakeBinance.calls.clear()
    venue.place(live.Order("c1", "BTC/USDT", "buy", 0.5, False, 50000.0, "limit", 49990.0, 60.0))
    venue.place(live.Order("c2", "BTC/USDT", "sell", 0.5, True, 45000.0, "stop", 45000.0, 0.0, 44550.0))
    made = [c for c in FakeBinance.calls if c[0] == "create_order"]
    assert made[0][1][1:4] == ("limit", "buy", 0.5) and made[0][1][4] == 49990.0 and made[0][1][5]["timeInForce"] == "GTC"
    assert made[1][1][1] == "STOP_LOSS_LIMIT" and made[1][1][4] == 44550.0 and made[1][1][5]["stopPrice"] == 45000.0
    assert venue.round_price("BTC/USDT", 49990.123) == 49990.12
    assert venue.quote("BTC/USDT")["last"] == 50000.0
    venue.cancel("BTC/USDT", "c1")
    venue.cancel("BTC/USDT", "never-sent")  # already gone: not an error
    assert [c[0] for c in FakeBinance.calls if c[0] == "cancel_order"] == ["cancel_order", "cancel_order"]
