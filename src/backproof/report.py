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


def metric_row(name, m, trades=None):
    return (name, percent(m["return"]), percent(m["cagr"]), f"{m['sharpe']:.2f}", f"{m['sortino']:.2f}", f"{m['max_drawdown']:.0%}",
            "—" if trades is None else trades)


METRIC_HEADERS = ["", "Total return", "Per year", "Sharpe", "Sortino", "Max drawdown", "Trades"]


def save(ws, name, data, text):
    ws.result_path(name, "json").write_text(json.dumps(data, indent=2, default=lambda v: v.item() if hasattr(v, "item") else str(v)) + "\n", "utf-8")
    ws.result_path(name, "md").write_text(text.rstrip() + "\n", "utf-8")
    return str(ws.result_path(name, "md"))


def lines(ws, name, series, title, log=False):
    fig, ax = plt.subplots(figsize=(11, 4.5))
    for label, values in series.items():
        ax.plot(values.index, values.to_numpy(), label=label)
    ax.set(title=title, yscale="log" if log else "linear")
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    path = ws.result_path(name, "png")
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return str(path)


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
