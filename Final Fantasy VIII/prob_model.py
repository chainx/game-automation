"""Game dealing rules and conditional closed-hand probabilities."""
from functools import lru_cache

from board_reader import CARD_NAMES

PUPU = CARD_NAMES.index("PuPu")
ROLLS = 1 << 15


def levels_for(mask):
    return [i for i in range(7) if mask & (1 << i)] or [0]


def roll_count(modulus, residue):
    return ROLLS // modulus + int(residue < ROLLS % modulus)


def game_model(mask):
    """Relative proposal weights before retrying duplicates and PuPu.

    FFVIII_EFIGS.dll RVAs 899F01 and 899F4C roll level and row.
    Marginals assume uniform 15-bit rolls, ignoring serial correlations.
    """
    levels = levels_for(mask)
    weights = {11 * level + row: roll_count(len(levels), j) * roll_count(11, row)
               for j, level in enumerate(levels) for row in range(11)
               if 11 * level + row != PUPU}
    scale = len(weights) / sum(weights.values())
    return dict(selected="game", mask=mask,
                weights={i: w * scale for i, w in weights.items()})


def deal(seed, mask, rares=(), chance=0):
    """Reproduce opening rolls from a 32-bit seed, returning hand and next bit."""
    def roll():
        nonlocal seed
        seed = (seed * 0x10DCD + 1) & 0xFFFFFFFF
        return seed >> 17

    levels = levels_for(mask)
    hand = []
    for card in sorted(set(rares)):
        if len(hand) == 5:
            break
        if roll() % 100 < (chance // 2 if hand else chance):
            hand.append(card)
    while len(hand) < 5:
        card = 11 * levels[roll() % len(levels)] + roll() % 11
        if card != PUPU and card not in hand:
            hand.append(card)
    return hand, roll() & 1


def hand_probability(weights, rares, chance):
    """Return P(required included, excluded absent) for a five-card deal.

    Independent uniform 15-bit rolls. Retrying a duplicate is equivalent to
    renormalising over all unpicked cards. Equal weights are interchangeable,
    so the recursion needs only group sizes, even for a 76-card pool.
    """
    rares = tuple(sorted(set(rares)))
    full, half = [sum(roll_count(100, i) for i in range(min(limit, 100))) / ROLLS
                  for limit in (chance, chance // 2)]
    groups = {}
    for card, weight in weights.items():
        groups[weight] = groups.get(weight, 0) | (1 << card)
    values, masks = tuple(groups), tuple(groups.values())
    total = sum(w * m.bit_count() for w, m in groups.items())
    rare_mask = sum(1 << card for card in rares)
    universe = sum(masks) | rare_mask

    @lru_cache(maxsize=8192)
    def ordinary(n, required, safe, remaining):
        if sum(required) > n:
            return 0.
        if not n:
            return 1.
        result = 0.
        for counts, forced in ((required, True), (safe, False)):
            for i, size in enumerate(counts):
                if size:
                    after = counts[:i] + (size - 1,) + counts[i+1:]
                    result += size * values[i] / remaining * ordinary(
                        n - 1, after if forced else required, safe if forced else after,
                        remaining - values[i])
        return result

    @lru_cache(maxsize=1024)
    def rare_counts(required, excluded):
        counts = [1.] + [0.] * 5
        for card in rares:
            bit = 1 << card
            following = [0.] * 6
            for k, mass in enumerate(counts):
                if not mass:
                    continue
                p = 0 if k == 5 else half if k else full
                if not required & bit:
                    following[k] += mass * (1 - p)
                if p and not excluded & bit:
                    following[k+1] += mass * p
            counts = following
        return counts

    @lru_cache(maxsize=8192)
    def probability(required=0, excluded=0):
        if required & (excluded | ~universe):
            return 0.
        forced = tuple((m & required).bit_count() for m in masks)
        free = tuple((m & ~(required | excluded)).bit_count() for m in masks)
        counts = rare_counts(required & rare_mask, excluded & rare_mask)
        return sum(p * ordinary(5 - k, forced, free, total)
                   for k, p in enumerate(counts) if p)

    return probability


def expected_worst(probability, required, groups):
    """Groups pair each reply score with a bit mask of cards giving it."""
    total = probability(required)
    if not total:
        raise ValueError("Revealed cards contradict the opponent deck")
    excluded = 0
    left = total
    result = 0.
    for score, cards in sorted(groups):
        excluded |= cards & ~required
        after = probability(required, excluded)
        result += score * (left - after)
        left = after
        if not left:
            break
    return result / total
