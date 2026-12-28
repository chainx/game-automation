"""Estimate the probability that an opponent draws each ordinary card.

Use past hands and the card levels the opponent can draw from. In auto mode,
start with equal chances. Once there are five observations per eligible card
on average, compare equal chances, a bell curve over card levels, and the
observed frequency of each card. The strategy uses the resulting weights
to judge how likely each possible opponent reply is.
"""
from collections import Counter
from math import exp, log, sqrt

from board_reader import CARD_NAMES


def fit_model(rows, mask=None, requested="auto"):
    counts = Counter(row[2] for row in rows if row[3] <= 7)
    if mask is None:
        mask = sum(1 << (level - 1) for level in {row[3] for row in rows if row[3] <= 7})
    cards = [i for i in range(77) if (mask or 127) & (1 << (i // 11))]
    observed = [counts[CARD_NAMES[i]] for i in cards]
    n = sum(observed)
    levels = [i // 11 + 1 for i in cards]
    mean = sum(l * c for l, c in zip(levels, observed)) / n if n else sum(levels) / len(cards)
    variance = sum(c * (l - mean)**2 for l, c in zip(levels, observed)) / n if n else 4
    sigma = max(0.5, sqrt(variance))
    models = {
        "uniform": [1] * len(cards),
        "normal": [exp(-0.5 * ((l - mean) / sigma)**2) for l in levels],
        "empirical": [c + 0.25 for c in observed],
    }
    penalties = {"uniform": 0, "normal": 2, "empirical": len(cards) - 1}
    scores = {}
    for name, weights in models.items():
        total = sum(weights)
        likelihood = sum(c * log(w / total) for c, w in zip(observed, weights))
        scores[name] = penalties[name] * log(max(n, 2)) - 2 * likelihood
    inferred = min(scores, key=scores.get) if n >= 5 * len(cards) else "uniform"
    selected = inferred if requested == "auto" else requested
    values = models[selected]
    scale = len(cards) / sum(values)
    return dict(inferred=inferred, selected=selected, scores=scores, samples=n,
                mean=mean, sigma=sigma, mask=mask,
                weights={i: w * scale for i, w in zip(cards, values)})
