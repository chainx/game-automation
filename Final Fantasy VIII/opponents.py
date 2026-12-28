"""Resolve deck IDs to editable names without losing the previous workbook."""
import json
from pathlib import Path
import re
from xml.etree import ElementTree
from zipfile import ZipFile

DIRECTORY = Path(__file__).with_name("distributions")


def slug(name):
    key = "_".join(name.casefold().split())
    if not key or re.search(r'[\\/:*?"<>|\x00-\x1f]', key):
        raise ValueError("Invalid opponent name")
    return key


def opponent_names():
    path = DIRECTORY / "opponents.json"
    names = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    if not isinstance(names, dict) or any(
            not re.fullmatch(r"0|[1-9][0-9]*", k) or not isinstance(v, str)
            for k, v in names.items()):
        raise ValueError("Expected a JSON object mapping numeric deck IDs to names")
    for name in names.values():
        slug(name)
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


def workbook_id(path, stem):
    # Read only the small properties XML, not the observations in every book.
    with ZipFile(path) as book:
        if "docProps/core.xml" in book.namelist():
            props = ElementTree.fromstring(book.read("docProps/core.xml"))
            value = props.findtext("{http://purl.org/dc/elements/1.1/}identifier") or ""
            if value.startswith("ff8-deck-"):
                return value.removeprefix("ff8-deck-")
    match = re.fullmatch(r"deck_(\d+)_\d+_\d+_\d+", stem)
    if match:
        return match[1]
    if stem.isdecimal():
        return stem
    return None


def profile_paths(opponent):
    """Return existing path, desired save path, display name and stable key."""
    names = opponent_names()
    key = opponent_key(opponent, names)
    name = names.get(key)
    stem = slug(name or key)
    if any(k != key and slug(v) == stem for k, v in names.items()):
        raise ValueError(f"Conflicting workbook name for {key}")
    target = DIRECTORY / f"{stem}_distribution.xlsx"
    # A pending file can be the only copy when Excel locked the last save.
    candidates = set()
    for p in DIRECTORY.glob("*_distribution*.xlsx"):
        base = p.name.removesuffix(".xlsx").removesuffix(".pending")
        if not base.endswith("_distribution") or base.startswith("~$"):
            continue
        old = base.removesuffix("_distribution").casefold()
        owner = workbook_id(p, old)
        if old == stem and owner not in (None, key):
            raise ValueError(f"{base} belongs to deck {owner}")
        if owner == key or old == stem:
            candidates.add(p.with_name(base + ".xlsx"))
    if len(candidates) > 1:
        raise ValueError(f"Multiple workbooks for deck {key}. Refusing to overwrite them.")
    return next(iter(candidates), target), target, name or key, key
