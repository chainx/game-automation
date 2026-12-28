import csv
import json
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile

from board_reader import CARD_NAMES


def opening_hands(events, outstanding=None, owned_rare=None):
    """Count each opening hand once. Ignore Sudden Death redeals."""
    if outstanding is None:
        outstanding = Counter()
    if owned_rare is None:
        owned_rare = set()
    played, offered, rematch = [], [], False
    for event in events:
        kind = event["event"]
        if kind == "rules":
            played = []
            offered = []
            rematch = False
        elif kind == "deck":
            owned_rare.update(name for name in event["cards"] if name in CARD_NAMES[77:])
        elif kind == "draw":
            rematch = True
        elif kind == "opponent_move" and not rematch:
            played.append(event["card"])
        elif kind == "rewards":
            offered = event["offered"]
        elif kind == "complete":
            returned = Counter(event.get("reclaimed", []))
            taken = event["gained"] + list(returned.elements())
            cards = offered or (taken if len(taken) == 5 else played)
            if len(cards) == 5 and not (Counter(played) - Counter(cards)):
                # Previously lost copies are player cards, even when left unselected.
                native = Counter(cards) - (outstanding | returned)
                for name in owned_rare:
                    native.pop(name, None)
                if native:
                    yield native
            outstanding -= Counter(taken)
            outstanding.update(event["lost"])


def update_profile(path, log):
    copies, seen = Counter(), Counter()
    outstanding = Counter()
    owned_rare = set()
    hands = 0
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                copies[row["card"]] = int(row["copies"])
                seen[row["card"]] = int(row["hands_containing"])
                hands = int(row["total_hands"])
                outstanding[row["card"]] = int(row.get("outstanding", 0))
                if row.get("player_rare") == "1":
                    owned_rare.add(row["card"])
    previous = hands
    with log.open(encoding="utf8") as stream:
        for hand in opening_hands((json.loads(line) for line in stream), outstanding, owned_rare):
            copies.update(hand)
            seen.update(hand.keys())
            hands += 1
    total = copies.total()
    path.parent.mkdir(exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, newline="", encoding="utf8",
                            delete=False) as stream:
        writer = csv.writer(stream)
        writer.writerow("card level copies total_slots slot_percent hands_containing total_hands outstanding player_rare".split())
        for i, name in enumerate(CARD_NAMES):
            percent = round(100 * copies[name] / total, 3) if total else 0
            writer.writerow([name, i // 11 + 1, copies[name], total, percent, seen[name], hands,
                             outstanding[name], int(name in owned_rare)])
    Path(stream.name).replace(path)
    return hands - previous
