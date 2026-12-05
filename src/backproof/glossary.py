"""The words of the output, in one place: `backproof explain WORD`, `backproof glossary`, and the line under each check with `validate --explain`.

Checks reuse the sentences of `validate` (what each asks, what a failure means); the other words are written here and in the page of the web Guide
(`webui/help/words.md`). Nothing here judges anything."""
import re

from backproof import validate
from backproof.workspace import UsageError, packaged

MORE = {
    "sharpe": "Sharpe ratio: yearly return per unit of yearly volatility. Around 1 is decent, above 2 on a backtest is usually too good to be true. A noisy estimate: a few years of data cannot tell 0.3 from 0.9.",
    "sortino": "Sortino ratio: like Sharpe, but only the downside moves count as risk.",
    "calmar": "Calmar ratio: yearly growth divided by the worst drawdown.",
    "drawdown": "Max drawdown: the worst fall of the account from a peak to the next low. -50% means half of the peak was lost at some point.",
    "volatility": "Volatility: how much the account moves, as a yearly standard deviation of returns.",
    "out of sample": "Out of sample (hors échantillon): data the rule was not chosen on. `validate` keeps the last 30% (`validate.split`); each time you change the rule after seeing it, that part is less unseen.",
    "deflated sharpe": "Deflated Sharpe ratio: the probability that a Sharpe ratio beats what the best of N unskilled variants would show, after counting how many (N) were tried (`results/trials.json` counts `optimize` and `hyperopt`) and allowing for skewed returns.",
    "gates": "Gates: five quick questions printed under the verdict (at least 50 closed trades, ahead of buying and holding after costs, positive after the split date, return at least twice the worst drawdown, enough years of history to tell the Sharpe ratio from 0). They are shown; they do not change the verdict or the exit code.",
    "alpha": "Alpha and beta: regress the strategy's returns on the asset's. Beta is the exposure to the asset, alpha the yearly return left. With a t statistic under 2, alpha cannot be told from 0: the return is what the exposure explains.",
    "track record": "Years needed: how long a history it takes to tell the Sharpe ratio from 0 at 95% (Bailey and Lopez de Prado), and the interval the Sharpe ratio could have. Assumes independent returns: a minimum.",
    "looks": "Looks: how many times `validate` was run on the same data with different settings. Each one is made after seeing the part after the split, so it is less and less unseen (`backproof trials -s NAME`).",
    "verdict": "Verdict: REJECTED as soon as one check fails, NOT REJECTED otherwise. Never 'validated': passing does not show that the strategy will make money. Exit code 1 = rejected, a normal result.",
    "demo": "Demonstration data (DEMO_A, DEMO_B...): made-up random walks that `backproof init` creates so that everything works offline. They mean nothing as a market.",
    "slippage": "Slippage: the extra price paid because the order moves the market. Fees are the exchange's charge. `--slippage-model` makes slippage grow with volatility and order size (a rule of thumb, not an order book).",
    "trades": "Trades vs closed trades: the table's Trades counts orders (opening and closing a position is two); Closed trades counts positions that went round trip; the 50-trade gate counts those.",
    "buy and hold": "Buy and hold: buying once and doing nothing. A rule that does not beat it after costs, for the same risk, has little to offer.",
    "look-ahead": "Look-ahead: using information that was not yet known when the decision was taken. `causality` catches it by cutting and altering the future.",
    "overfitting": "Overfitting: a rule tuned until it fits the past, noise included. Great on that past, nothing more. The `overfitting` check measures it on a `grid` of variants.",
}


def entries():
    """{term: text}, lower case, in the order shown."""
    found = {}
    for name in validate.STEPS:
        found[name] = f"Check `{name}`: {validate.STEPS[name]} If it fails: {validate.MEANING[name]}."
    found.update(MORE)
    for line in (packaged("webui") / "help" / "words.md").read_text("utf-8").splitlines():
        made = re.match(r"- \*\*(.+?)\*\*: (.+)", line)
        if made:
            term = made[1].lower()
            if not any(term.split(" / ")[0] in known for known in found):
                found[term.split(" / ")[0]] = f"{made[1]}: {made[2]}"
    return found


def find(word):
    """The entries that answer `word` (spaces, dashes and underscores are the same), best first; empty when nothing does."""
    key = re.sub(r"[\s_-]+", " ", word.strip().lower())
    table = {re.sub(r"[\s_-]+", " ", k): v for k, v in entries().items()}
    if key in table:
        return {key: table[key]}
    return {k: v for k, v in table.items() if key and (key in k or k in key)}


def explain(word):
    found = find(word)
    if not found:
        raise UsageError(f"no entry for {word!r}: `backproof glossary` lists them")
    return found
