"""Adapters to real exchanges for live trading. Each is reviewed on its own; only the ones listed here exist."""
from backproof.errors import UsageError

REVIEWED = ("binance",)


def get(name, root, sandbox):
    if name not in REVIEWED:
        raise UsageError(f"live trading is only available on {', '.join(REVIEWED)} (spot): an exchange is added after its adapter has been reviewed")
    from backproof.venues.binance_spot import BinanceSpot
    return BinanceSpot(root, sandbox)
