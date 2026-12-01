"""Chart descriptions: plain data that the web page draws, and `picture` draws as a PNG for the command line."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.ticker import PercentFormatter  # noqa: E402

POINTS = 600  # points kept per line


def _number(x):
    return None if x is None or not np.isfinite(x) else round(float(x), 6)


def line(title, series, log=False, percent=False, lowest=False):
    """`series`: {name: pandas Series on the same dates}. Long series are thinned; with `lowest`, each step keeps its minimum
    so that no drawdown disappears."""
    names = list(series)
    index = series[names[0]].index
    for name in names[1:]:
        index = index.union(series[name].index)
    edges = np.unique(np.linspace(0, len(index), min(len(index), POINTS) + 1).astype(int))
    table = {name: series[name].reindex(index).to_numpy(dtype=float) for name in names}
    dates, values = [], {name: [] for name in names}
    for a, b in zip(edges[:-1], edges[1:]):
        dates.append(str(index[b - 1]).replace(" 00:00:00", ""))
        for name in names:
            part = table[name][a:b]
            part = part[np.isfinite(part)]
            values[name].append(_number((part.min() if lowest else part[-1]) if len(part) else None))
    return {"type": "line", "title": title, "x": dates, "series": [{"name": n, "values": values[n]} for n in names],
            "log": bool(log), "percent": bool(percent)}


def drawdown(title, equity):
    """`equity`: {name: equity series}."""
    return line(title, {n: e / e.cummax() - 1 for n, e in equity.items()}, percent=True, lowest=True)


def curves(equity, title="Equity"):
    """Equity and drawdown, the two charts most runs show."""
    log = all((e > 0).all() for e in equity.values())
    return [line(title, equity, log=log), drawdown("Drawdown", equity)]


CANDLES = 150
BANDS = (5, 25, 50, 75, 95)


def day(date):
    return str(date).replace(" 00:00:00", "")


def candles(title, prices, rounds=()):
    """The latest bars as candles, with where positions were taken and left."""
    part = prices.iloc[-CANDLES:]
    place = {date: i for i, date in enumerate(part.index)}
    marks = []
    for r in rounds:
        for date, kind in ((r.entered, "buy" if r.side > 0 else "sell"), (r.left, "sell" if r.side > 0 else "buy")):
            if date in place:
                marks.append({"at": place[date], "side": kind, "what": "entry" if date == r.entered else "exit",
                              "price": _number(part.open.iloc[place[date]]), "result": _number(r.result) if date == r.left else None})
    return {"type": "candles", "title": title, "x": [day(d) for d in part.index],
            "bars": [[_number(v) for v in row] for row in part[["open", "high", "low", "close"]].to_numpy()], "marks": marks,
            "note": f"The last {len(part)} bars. Triangles up are purchases, down are sales; exits show the trade's result. "
                    "A position still open at the end is not marked."}


def fan(title, x, paths, actual, name, note="", percent=False):
    """Where many simulated paths lie (percentiles at each step), and the one that happened. `paths`: (paths, steps)."""
    paths, actual = np.asarray(paths, dtype=float), np.asarray(actual, dtype=float)
    keep = np.unique(np.linspace(0, len(x) - 1, min(len(x), POINTS)).astype(int))
    levels = np.percentile(paths[:, keep], BANDS, axis=0)
    return {"type": "band", "title": title, "x": [str(x[i]) for i in keep],
            "bands": {f"p{b}": [_number(v) for v in row] for b, row in zip(BANDS, levels)},
            "series": [{"name": name, "values": [_number(actual[i]) for i in keep]}], "note": note, "percent": percent}


def monthly(equity):
    """Return of each calendar month, one row per year."""
    ends = equity.groupby([equity.index.year, equity.index.month]).last()
    change = ends / ends.shift(1).fillna(equity.iloc[0]) - 1
    years = sorted({y for y, _ in change.index})
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    table = [[change.get((y, m)) for m in range(1, 13)] for y in years]
    return {**heatmap("Return by month", "month", names, "year", years, table, "Partial first and last months are shown as they are."),
            "percent": True}


def rolling(equity, periods):
    """Sharpe ratio and volatility over a moving quarter of a year (at least 30 bars)."""
    window = max(int(round(periods / 4)), 30)
    r = equity.pct_change().iloc[1:]
    if len(r) < 2 * window:
        return []
    mean, std = r.rolling(window).mean(), r.rolling(window).std()
    sharpe = (mean / std.where(std > 1e-12) * np.sqrt(periods)).dropna()
    out = [line(f"Volatility per year, over {window} bars", {"Volatility": (std * np.sqrt(periods)).dropna()}, percent=True)]
    if len(sharpe) > 1:
        out.insert(0, {**line(f"Sharpe ratio over {window} bars", {"Sharpe": sharpe}), "levels": [{"value": 0, "label": "zero"}]})
    return out


def trade_results(rounds):
    if len(rounds) < 2:
        return []
    return [distribution("Result of each closed trade", histogram([r.result for r in rounds]), 0.0, "zero",
                         f"{len(rounds)} closed trades, in percent of the account.", percent=True)]


def correlation(closes):
    table = closes.pct_change().iloc[1:].corr()
    names = [str(n) for n in table.columns]
    return {**heatmap("Correlation of returns", "market", names, "market", names, table.to_numpy(), "1 moves together, -1 opposite."),
            "percent": False}


def scatter(title, x_name, y_name, series, note="", percent=False):
    """`series`: {name: [(x, y), ...]}, drawn as joined dots."""
    return {"type": "xy", "title": title, "x_name": x_name, "y_name": y_name, "note": note, "percent": percent,
            "series": [{"name": n, "points": [[_number(a), _number(b)] for a, b in points]} for n, points in series.items()]}


def histogram(values, bins=30):
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    if not len(values):
        return {"edges": [0.0, 1.0], "counts": [0]}
    low, high = float(values.min()), float(values.max())
    if high - low < 1e-12:
        low, high = low - 0.5, high + 0.5
    counts, edges = np.histogram(values, bins=bins, range=(low, high))
    return {"edges": [_number(e) for e in edges], "counts": [int(c) for c in counts]}


def distribution(title, found, value, label, note, percent=False):
    """A histogram of what chance or noise gives, with the real figure marked on it."""
    return {"type": "histogram", "title": title, **found, "mark": {"value": _number(value), "label": label}, "note": note, "percent": percent}


def bars(title, categories, series, percent=False, note=""):
    return {"type": "bars", "title": title, "categories": [str(c) for c in categories],
            "series": [{"name": n, "values": [_number(v) for v in values]} for n, values in series.items()], "percent": percent, "note": note}


def heatmap(title, x_name, x, y_name, y, values, note=""):
    return {"type": "heatmap", "title": title, "x_name": x_name, "x": [str(v) for v in x], "y_name": y_name, "y": [str(v) for v in y],
            "values": [[_number(v) for v in row] for row in values], "note": note}


def picture(ws, name, graphs):
    """All the charts of a run in one PNG."""
    columns = 2 if len(graphs) > 1 else 1
    rows = -(-len(graphs) // columns)
    fig, axes = plt.subplots(rows, columns, figsize=(6.5 * columns, 3.8 * rows), squeeze=False)
    for ax in axes.flat[len(graphs):]:
        ax.set_visible(False)
    for ax, g in zip(axes.flat, graphs):
        ax.set_title(g["title"], fontsize=10)
        if g["type"] == "line":
            for s in g["series"]:
                ax.plot(range(len(g["x"])), [np.nan if v is None else v for v in s["values"]], label=s["name"], linewidth=1.2)
            ticks = np.unique(np.linspace(0, len(g["x"]) - 1, 5).astype(int))
            ax.set_xticks(ticks, [g["x"][t][:10] for t in ticks], fontsize=8)
            if g["log"]:
                ax.set_yscale("log")
            for level in g.get("levels", []):
                ax.axhline(level["value"], color="grey", linewidth=0.8, linestyle="--")
            ax.legend(fontsize=8)
        elif g["type"] == "band":
            steps, b = range(len(g["x"])), {k: [np.nan if v is None else v for v in values] for k, values in g["bands"].items()}
            ax.fill_between(steps, b["p5"], b["p95"], alpha=0.15, color="C0", label="5% to 95%")
            ax.fill_between(steps, b["p25"], b["p75"], alpha=0.3, color="C0", label="25% to 75%")
            ax.plot(steps, b["p50"], color="C0", linewidth=1, linestyle="--", label="median")
            for s in g["series"]:
                ax.plot(steps, [np.nan if v is None else v for v in s["values"]], color="C1", linewidth=1.4, label=s["name"])
            ticks = np.unique(np.linspace(0, len(g["x"]) - 1, 5).astype(int))
            ax.set_xticks(ticks, [g["x"][t][:10] for t in ticks], fontsize=8)
            ax.legend(fontsize=7)
        elif g["type"] == "candles":
            for i, (o, h, low, c) in enumerate(g["bars"]):
                colour = "C0" if c >= o else "C3"
                ax.vlines(i, low, h, color=colour, linewidth=0.8)
                ax.vlines(i, min(o, c), max(o, c) if max(o, c) > min(o, c) else min(o, c) * 1.0001, color=colour, linewidth=2.6)
            for m in g["marks"]:
                ax.plot(m["at"], m["price"], marker="^" if m["side"] == "buy" else "v", color="black", markersize=6)
            ticks = np.unique(np.linspace(0, len(g["x"]) - 1, 5).astype(int))
            ax.set_xticks(ticks, [g["x"][t][:10] for t in ticks], fontsize=8)
        elif g["type"] == "xy":
            for s in g["series"]:
                points = [p for p in s["points"] if None not in p]
                ax.plot([p[0] for p in points], [p[1] for p in points], marker=".", linewidth=1, label=s["name"])
            ax.set(xlabel=g["x_name"], ylabel=g["y_name"])
            ax.legend(fontsize=7)
        elif g["type"] == "histogram":
            edges = g["edges"]
            ax.bar(edges[:-1], g["counts"], width=np.diff(edges), align="edge", alpha=0.7)
            if g["mark"]["value"] is not None:
                ax.axvline(g["mark"]["value"], color="black", linewidth=1.5, label=g["mark"]["label"])
                ax.legend(fontsize=8)
        elif g["type"] == "bars":
            width = 0.8 / len(g["series"])
            for k, s in enumerate(g["series"]):
                ax.bar(np.arange(len(g["categories"])) + k * width - 0.4 + width / 2, [0 if v is None else v for v in s["values"]],
                       width=width, label=s["name"])
            ax.set_xticks(range(len(g["categories"])), g["categories"], rotation=45 if len(g["categories"]) > 6 else 0, fontsize=8)
            ax.axhline(0, color="grey", linewidth=0.8)
            if len(g["series"]) > 1:
                ax.legend(fontsize=8)
        else:
            grid = np.array([[np.nan if v is None else v for v in row] for row in g["values"]])
            span = np.nanmax(np.abs(grid)) if np.isfinite(grid).any() else 1
            if g.get("sequential"):
                image = ax.imshow(grid, cmap="Blues", aspect="auto")
            else:
                image = ax.imshow(grid, cmap="RdBu", vmin=-span, vmax=span, aspect="auto")
            ax.set_xticks(range(len(g["x"])), g["x"], fontsize=8)
            ax.set_yticks(range(len(g["y"])), g["y"], fontsize=8)
            ax.set(xlabel=g["x_name"], ylabel=g["y_name"])
            fig.colorbar(image, ax=ax)
    for ax, g in zip(axes.flat, graphs):
        if g.get("percent") and g["type"] != "heatmap":
            axis = ax.xaxis if g["type"] == "histogram" else ax.yaxis
            axis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    fig.tight_layout()
    path = ws.result_path(name, "png")
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return str(path)
