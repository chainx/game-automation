"""Editable labels for Triple Triad deck IDs."""
import json
from pathlib import Path
import re

DIRECTORY = Path(__file__).parent


def slug(name):
    return "_".join(str(name).casefold().split())


def opponent_names():
    path = DIRECTORY / "opponent.json"
    names = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    if not isinstance(names, dict) or any(
            not re.fullmatch(r"0|[1-9][0-9]*", k) or not isinstance(v, str)
            for k, v in names.items()):
        raise ValueError("Expected a JSON object mapping numeric deck IDs to names")
    return names


def opponent_key(opponent, names):
    key = slug(str(opponent))
    match = re.fullmatch(r"deck_(\d+)_\d+_\d+_\d+", key)
    if match:
        key = match[1]
    if not key.isdecimal():
        ids = [k for k, v in names.items() if slug(v) == key]
        if len(ids) > 1:
            raise ValueError("Ambiguous opponent name. Use the numeric ID.")
        if not ids:
            return str(opponent)
        key = ids[0]
    return key
