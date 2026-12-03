"""Reports on what the live bot did, from its journal (Freqtrade's /trades, /daily, /weekly, /monthly, /performance, /profit, /status and `show-trades`)."""
import pandas as pd


def duration(minutes):
    days, rest = divmod(int(minutes), 1440)
    hours, mins = divmod(rest, 60)
    return (f"{days}d " if days else "") + (f"{hours}h " if hours else "") + f"{mins}m"


def last_trades(closed, n=10):
    if not closed:
        return "no closed trade yet"
    return "\n".join(f"{t['pair']}: {t['ratio']:+.2%} ({t['profit']:+,.2f}) in {duration(t['minutes'])}, closed {t['closed'][:16]}" for t in closed[-n:][::-1])


def by_period(closed, how, n=7):
    """Profit of the trades closed per day, week (starting Monday) or month, newest first."""
    if not closed:
        return "no closed trade yet"
    frame = pd.DataFrame(closed)
    when = pd.to_datetime(frame["closed"], utc=True).dt.tz_localize(None)
    key = when.dt.strftime("%Y-%m-%d") if how == "day" else (when - pd.to_timedelta(when.dt.day_of_week, unit="D")).dt.strftime("%Y-%m-%d") if how == "week" else when.dt.strftime("%Y-%m")
    grouped = frame.groupby(key)["profit"].agg(["sum", "count"]).sort_index(ascending=False).head(n)
    return "\n".join(f"{day}: {row['sum']:+,.2f} ({int(row['count'])} trade{'s' if row['count'] != 1 else ''})" for day, row in grouped.iterrows())


def performance(closed):
    if not closed:
        return "no closed trade yet"
    frame = pd.DataFrame(closed)
    out = frame.groupby("pair").agg(profit=("profit", "sum"), count=("profit", "count"), ratio=("ratio", "mean")).sort_values("profit", ascending=False)
    return "\n".join(f"{pair}: {row['profit']:+,.2f} ({int(row['count'])} trades, {row['ratio']:+.2%} on average)" for pair, row in out.iterrows())


def profit(closed, lost_today=0.0):
    if not closed:
        return "no closed trade yet"
    frame = pd.DataFrame(closed)
    won = frame[frame["profit"] > 0]
    best, worst = frame.loc[frame["profit"].idxmax()], frame.loc[frame["profit"].idxmin()]
    return (f"closed profit {frame['profit'].sum():+,.2f} in {len(frame)} trades, {len(won) / len(frame):.0%} won, average {frame['ratio'].mean():+.2%} and {duration(frame['minutes'].mean())}\n"
            f"best {best['pair']} {best['profit']:+,.2f}, worst {worst['pair']} {worst['profit']:+,.2f}; lost today: {lost_today:,.2f}")


def status(open_, prices):
    if not open_:
        return "no open trade"
    lines = []
    for t in open_:
        now = prices.get(t["pair"])
        value = t["units"] * now if now else None
        line = f"{t['pair']}: {t['units']:g} units since {t['opened'][:16]}"
        if value is not None and t["cost"]:
            line += f", {value / t['cost'] - 1:+.2%} ({value - t['cost']:+,.2f})"
        lines.append(line)
    return "\n".join(lines)


def table(closed, open_):
    """`show-trades`: everything in one text."""
    return "Closed:\n" + last_trades(closed, 50) + "\n\nOpen:\n" + status(open_, {})
