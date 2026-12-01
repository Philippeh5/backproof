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
            ax.legend(fontsize=8)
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
            image = ax.imshow(grid, cmap="RdBu", vmin=-span, vmax=span, aspect="auto")
            ax.set_xticks(range(len(g["x"])), g["x"], fontsize=8)
            ax.set_yticks(range(len(g["y"])), g["y"], fontsize=8)
            ax.set(xlabel=g["x_name"], ylabel=g["y_name"])
            fig.colorbar(image, ax=ax)
    for ax, g in zip(axes.flat, graphs):
        if g.get("percent"):
            axis = ax.xaxis if g["type"] == "histogram" else ax.yaxis
            axis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    fig.tight_layout()
    path = ws.result_path(name, "png")
    fig.savefig(path, dpi=110)
    plt.close(fig)
    return str(path)
