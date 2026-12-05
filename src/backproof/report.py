"""Turns results into Markdown, JSON files and pictures."""
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    return "\n".join(out + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def percent(x):
    return f"{x:+.1%}"


def ratio(x, form=".2f"):
    return "—" if x is None else format(x, form)


def metric_row(name, m, trades=None):
    return (name, percent(m["return"]), percent(m["cagr"]), f"{m['sharpe']:.2f}", f"{m['sortino']:.2f}", f"{m['max_drawdown']:.0%}",
            ratio(m.get("calmar")), "—" if trades is None else trades)


METRIC_HEADERS = ["", "Total return", "Per year", "Sharpe", "Sortino", "Max drawdown", "Calmar", "Trades"]


def demo_names(symbols):
    """The demonstration files among the markets named: DEMO_A, DEMO_B... are invented by `backproof init`, not prices of anything."""
    names = [symbols] if isinstance(symbols, str) else list(symbols)
    return [n for n in names if n.upper().startswith("DEMO_")]


def demo_banner(symbols):
    """A notice for the top of an output when the data is the invented demonstration data; empty for real data."""
    found = demo_names(symbols)
    if not found:
        return ""
    return (f"> **DEMONSTRATION DATA: {', '.join(found)} {'is' if len(found) == 1 else 'are'} invented** (random walks generated on your machine), not "
            "{}real market{}. Nothing below says anything about a real asset. For real prices: `backproof download-data BTC/USDT`.\n\n".format(
                "a " if len(found) == 1 else "", "" if len(found) == 1 else "s"))


def save(ws, name, data, text, graphs=None):
    """`graphs`: chart descriptions kept in the JSON file for the web page; they are not printed by the command line."""
    stored = {**data, "charts": graphs} if graphs and isinstance(data, dict) else data
    ws.result_path(name, "json").write_text(json.dumps(stored, indent=2, default=lambda v: v.item() if hasattr(v, "item") else str(v)) + "\n", "utf-8")
    ws.result_path(name, "md").write_text(text.rstrip() + "\n", "utf-8")
    return str(ws.result_path(name, "md"))


def surface(ws, name, points):
    days, money, vol = points[:, 0], points[:, 1], points[:, 2]
    fig = plt.figure(figsize=(12, 4.8))
    flat, deep = fig.add_subplot(1, 2, 1), fig.add_subplot(1, 2, 2, projection="3d")
    expiries = sorted(set(days))
    for expiry in expiries[:: max(len(expiries) // 5, 1)]:
        mask = days == expiry
        flat.plot(money[mask], vol[mask], marker=".", label=f"{expiry:.0f} days")
    flat.set(xlabel="strike / forward", ylabel="implied volatility (%)", title="Smile by expiry")
    flat.legend()
    if len(expiries) > 1:
        deep.plot_trisurf(money, days, vol, cmap="viridis", linewidth=0.1)
    deep.set(xlabel="strike / forward", ylabel="days", zlabel="IV (%)", title="Surface")
    fig.tight_layout()
    path = ws.result_path(name, "png")
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return str(path)
