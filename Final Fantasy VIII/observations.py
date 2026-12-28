import json
from pathlib import Path
from collections import Counter
from tempfile import NamedTemporaryFile

from board_reader import CARD_NAMES
from prob_excel import read_profile, write_book
from opponents import profile_paths


def opening_hands(events, outstanding=None, owned_rare=None, rows=None):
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
                    if rows is not None:
                        source = "Trade screen" if offered else (
                            "Full trade" if len(taken) == 5 else "Board")
                        for card in native.elements():
                            rows.append((str(event["match"]), event["time"], card,
                                         CARD_NAMES.index(card)//11 + 1, source, event["outcome"]))
                    yield native
            outstanding -= Counter(taken)
            outstanding.update(event["lost"])


def update_profile(log, opponent):
    path, target, title, key = profile_paths(opponent)
    workbook = path.with_suffix(".xlsx")
    pending = path.with_suffix(".pending.xlsx")
    parameters = {}
    rows, lost, owned_rare, mask = read_profile(pending if pending.exists() else workbook, parameters)
    recorded = {row[0] for row in rows}
    outstanding = Counter(lost)

    def events(stream):
        nonlocal mask
        active = False
        for line in stream:
            event = json.loads(line)
            if event["event"] == "rules":
                active = str(event.get("opponent")) == str(opponent)
                if active and event.get("parameters"):
                    parameters.update(event["parameters"])
                    mask = event["parameters"]["level_mask"] & 127 or 1
            if active and str(event.get("match")) not in recorded:
                yield event

    with log.open(encoding="utf8") as stream:
        added = sum(1 for _ in opening_hands(events(stream), outstanding, owned_rare, rows))
    path.parent.mkdir(exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix=".xlsx", delete=False) as tmp:
        temp_book = Path(tmp.name)
    try:
        write_book(temp_book, title, rows, outstanding, owned_rare, mask,
                   key if key.isdecimal() else None, parameters)
        temp_book.replace(pending)
    finally:
        temp_book.unlink(missing_ok=True)
    try:
        pending.replace(workbook)
    except PermissionError:
        print(f"Workbook open. Latest observations saved to {pending}", flush=True)
    else:
        if workbook != target:
            if target.exists():
                raise FileExistsError(target)
            workbook.rename(target)
    return added
