"""Read the live FF8 Remastered Triple Triad board on Windows.

No third-party dependencies. No game-memory writes.
Use read_board() for board-only reads or read_game_state() / --state for matches.
The DLL-relative pointer is specific to the user's tested game build.

Observed on Steam Remastered, 32-bit pointers. Offsets below are hexadecimal.
[DLL+18961A8]+8F38 holds 110 bytes indexed by card ID. Low seven bits for
IDs 0-76 and F0 for owned IDs 77-109 reproduced totals 87/12/7/3.
[DLL+1896504]+7A8 holds CARDGAME arguments. At +7AD the Deck ID matched
all five selected rare cards' temporary location bytes for Zell (40)
and the Balamb Garden library entrance player (50) in the same process.
At +8ADC/+8ADD, 14 02 matched Sudden Death + Plus / Diff, 14 03 matched
Direct. The mask cleared in inventory. Other masks and restart stability
still need live verification. These fields alone cannot identify a turn.
[DLL+18965CC]-A4 starts player slots 5-9 (ID byte every 24 hex bytes).
Played slots matched the board at +40 even after ownership changes.
"""
import argparse
from pathlib import Path
import ctypes as ct
from ctypes import wintypes as wt
import json
import os
import sys
import time
from contextlib import contextmanager

PROCESS = "FFVIII.exe"
MODULE = "FFVIII_EFIGS.dll"
POINTER_RVA = 0x018965CC
# CARDGAME script arguments. These persist after leaving the match.
CARDGAME_RVA = 0x01896504
CARDGAME_OFFSET = 0x7A8
BOARD_OFFSET = 0x40
SAVE_RVA = 0x018961A8
INVENTORY_OFFSET = 0x8F38
RULES_OFFSET = 0x8ADC
PLAYER_OFFSET = -0xA4
HAND_STRIDE = 0x24
RULE_NAMES = ("open", "same", "plus", "random", "sudden_death", "unknown",
              "same_wall", "elemental")
TRADE_NAMES = {1: "One", 2: "Diff", 3: "Direct", 4: "All"}
ROW_STRIDE = 0x28
CELL_STRIDE = 8
BOARD_SIZE = 2 * ROW_STRIDE + 3 * CELL_STRIDE
_cards = json.loads(Path(__file__).with_name("cards.json").read_text(encoding="utf8"))
CARD_NAMES = tuple(card["name"] for card in _cards)
CARDS = tuple(tuple(card[key] for key in ("north", "east", "south", "west", "element"))
              for card in _cards)
ELEMENTS = {0: "None", 1: "Fire", 2: "Ice", 4: "Thunder", 8: "Earth",
            16: "Poison", 32: "Wind", 64: "Water", 128: "Holy"}
OWNERS = {0: "Red", 1: "Blue"}
CELL_OFFSETS = tuple(r*ROW_STRIDE + c*CELL_STRIDE
                     for r in range(3) for c in range(3))


class PROCESSENTRY32W(ct.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD),
                ("th32ProcessID", wt.DWORD), ("th32DefaultHeapID", ct.c_size_t),
                ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", wt.LONG),
                ("dwFlags", wt.DWORD), ("szExeFile", wt.WCHAR * 260)]


class MODULEENTRY32W(ct.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("th32ModuleID", wt.DWORD),
                ("th32ProcessID", wt.DWORD), ("GlblcntUsage", wt.DWORD),
                ("ProccntUsage", wt.DWORD), ("modBaseAddr", ct.c_void_p),
                ("modBaseSize", wt.DWORD), ("hModule", wt.HMODULE),
                ("szModule", wt.WCHAR * 256), ("szExePath", wt.WCHAR * 260)]


class WindowsMemory:
    def __init__(self):
        if os.name != "nt":
            raise RuntimeError("This reader must run on Windows with FF8 running.")
        self.k = ct.WinDLL("kernel32", use_last_error=True)
        signatures = {
            "CreateToolhelp32Snapshot": ([wt.DWORD, wt.DWORD], wt.HANDLE),
            "Process32FirstW": ([wt.HANDLE, ct.POINTER(PROCESSENTRY32W)], wt.BOOL),
            "Process32NextW": ([wt.HANDLE, ct.POINTER(PROCESSENTRY32W)], wt.BOOL),
            "Module32FirstW": ([wt.HANDLE, ct.POINTER(MODULEENTRY32W)], wt.BOOL),
            "Module32NextW": ([wt.HANDLE, ct.POINTER(MODULEENTRY32W)], wt.BOOL),
            "OpenProcess": ([wt.DWORD, wt.BOOL, wt.DWORD], wt.HANDLE),
            "ReadProcessMemory": ([wt.HANDLE, ct.c_void_p, ct.c_void_p,
                                   ct.c_size_t, ct.POINTER(ct.c_size_t)], wt.BOOL),
            "CloseHandle": ([wt.HANDLE], wt.BOOL),
        }
        for name, (args, ret) in signatures.items():
            fn = getattr(self.k, name)
            fn.argtypes = args
            fn.restype = ret

    @contextmanager
    def snapshot(self, flags, pid=0):
        invalid = ct.c_void_p(-1).value
        for _ in range(5):
            handle = self.k.CreateToolhelp32Snapshot(flags, pid)
            if handle not in (None, invalid):
                break
            if ct.get_last_error() != 24:  # ERROR_BAD_LENGTH: retry module enumeration
                raise ct.WinError(ct.get_last_error())

            time.sleep(0.02)
        else:
            raise ct.WinError(ct.get_last_error())
        try:
            yield handle
        finally:
            self.k.CloseHandle(handle)

    def find_pid(self):
        with self.snapshot(0x2) as snap:  # TH32CS_SNAPPROCESS
            entry = PROCESSENTRY32W()
            entry.dwSize = ct.sizeof(entry)
            ok = self.k.Process32FirstW(snap, ct.byref(entry))
            if not ok:
                raise ct.WinError(ct.get_last_error())
            matches = []
            while ok:
                if entry.szExeFile.casefold() == PROCESS.casefold():
                    matches.append(int(entry.th32ProcessID))
                ok = self.k.Process32NextW(snap, ct.byref(entry))
        if len(matches) != 1:
            if not matches:
                raise RuntimeError(f"{PROCESS} not found. Start the game first.")
            raise RuntimeError(f"Multiple game processes: {matches}. Use --pid.")
        return matches[0]

    def find_module(self, pid):
        with self.snapshot(0x8 | 0x10, pid) as snap:
            entry = MODULEENTRY32W()
            entry.dwSize = ct.sizeof(entry)
            ok = self.k.Module32FirstW(snap, ct.byref(entry))
            if not ok:
                raise ct.WinError(ct.get_last_error())
            while ok:
                if entry.szModule.casefold() == MODULE.casefold():
                    return int(entry.modBaseAddr), int(entry.modBaseSize)
                ok = self.k.Module32NextW(snap, ct.byref(entry))
        raise RuntimeError(f"{MODULE} not loaded in PID {pid}.")

    @contextmanager
    def open(self, pid):
        # PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ only
        handle = self.k.OpenProcess(0x1000 | 0x10, False, pid)
        if not handle:
            raise ct.WinError(ct.get_last_error())
        try:
            yield handle
        finally:
            self.k.CloseHandle(handle)

    def read(self, handle, address, size):
        buf = (ct.c_ubyte * size)()
        count = ct.c_size_t()
        if not self.k.ReadProcessMemory(handle, address, buf, size, ct.byref(count)):
            raise OSError(f"Read failed at 0x{address:X}: {ct.WinError(ct.get_last_error())}")
        if count.value != size:
            raise OSError(f"Short read at 0x{address:X}: {count.value}/{size} bytes")
        return bytes(buf)


def decode_board(raw):
    """Decode a 104-byte board snapshot without needing Windows."""
    if len(raw) != BOARD_SIZE:
        raise ValueError(f"Expected {BOARD_SIZE} bytes, got {len(raw)}")
    cells = []
    for index, offset in enumerate(CELL_OFFSETS):
        b = raw[offset:offset+CELL_STRIDE]
        status, card, hand, owner, element = b[0], b[2], b[3], b[4], b[5]
        # Status 6 is also occupied. Captured cards can remain in this state
        # after the animation, including while the next player selects a card.
        # 0x82 persisted on an occupied centre square during Caraway's game.
        # Keep other unverified statuses unknown until observed.
        occupied = True if status in (2, 6, 0x82) else False if status in (0, 1) else None
        mod = int.from_bytes(b[6:7], "little", signed=True)
        cells.append({
            "row": index//3, "column": index%3, "offset": offset,
            "status": status, "occupied": occupied,
            "card_id": card if occupied else None,
            "card": (CARD_NAMES[card] if card < len(CARD_NAMES)
                     else f"Unknown ID {card}") if occupied else None,
            "hand_slot": hand if occupied else None,
            "owner_id": owner if occupied else None,
            "owner": OWNERS.get(owner, f"Unknown ({owner})") if occupied else None,
            "board_element_id": element,
            "board_element": ELEMENTS.get(element, f"Unknown ({element})"),
            "modifier": mod if occupied else None,
            "raw": b.hex(" ").upper(),
        })
    return [cells[i:i+3] for i in range(0, 9, 3)]


def pointer_size(read, module_base):
    dos = read(module_base, 64)
    if dos[:2] != b"MZ":
        raise RuntimeError("Module does not have a valid DOS header.")
    pe_offset = int.from_bytes(dos[0x3C:0x40], "little")
    if not 0x40 <= pe_offset <= 0x100000:
        raise RuntimeError("Unexpected PE header offset.")
    pe = read(module_base+pe_offset, 26)
    if pe[:4] != b"PE\0\0":
        raise RuntimeError("Module does not have a valid PE header.")
    magic = int.from_bytes(pe[24:26], "little")
    if magic not in (0x10B, 0x20B):
        raise RuntimeError(f"Unknown PE optional header magic: {magic:#x}")
    return 4 if magic == 0x10B else 8


def stable_board(read, module_base, module_size, attempts=5):
    """Resolve the pointer anew and verify two consecutive cell snapshots."""
    width = pointer_size(read, module_base)
    if POINTER_RVA + width > module_size:
        raise RuntimeError("Pointer offset lies outside the DLL. Check your game build.")
    slot = module_base + POINTER_RVA

    def resolve():
        ptr = int.from_bytes(read(slot, width), "little")
        if ptr == 0:
            raise RuntimeError("Board pointer is null. Enter a Triple Triad match.")
        return ptr + BOARD_OFFSET

    last_error = None
    for _ in range(attempts):
        try:
            base = resolve()
            first = read(base, BOARD_SIZE)
            second = read(base, BOARD_SIZE)
            if resolve() == base and all(
                first[o:o+8] == second[o:o+8] for o in CELL_OFFSETS
            ):
                return base, second
            last_error = RuntimeError("Board changed during read.")
        except (OSError, RuntimeError) as exc:
            last_error = exc
        time.sleep(0.03)
    raise RuntimeError(f"No stable board snapshot: {last_error}")


def read_board(pid=None):
    """Return a JSON-serializable dict with the resolved base and 3x3 grid."""
    mem = WindowsMemory()
    pid = mem.find_pid() if pid is None else pid
    module_base, module_size = mem.find_module(pid)
    with mem.open(pid) as handle:
        base, raw = stable_board(lambda a, n: mem.read(handle, a, n),
                                 module_base, module_size)
    board = decode_board(raw)
    warnings = []
    for row in board:
        for cell in row:
            pos = f"({cell['row']}, {cell['column']})"
            if cell["occupied"] is None:
                warnings.append(f"Unknown occupancy at {pos}: {cell['status']}")
            if cell["board_element_id"] not in ELEMENTS:
                warnings.append(f"Unknown element at {pos}")
            if cell["occupied"] and (cell["card_id"] >= len(CARD_NAMES)
                                     or cell["owner_id"] not in OWNERS):
                warnings.append(f"Unexpected card or owner at {pos}")
    return {"pid": pid, "module_base": module_base, "board_base": base,
            "board": board, "warnings": warnings}


# FF8 Modding Wiki, Game Save Format. Cards are at save-file offset 0x12E0.
MAGIC_OFFSET = INVENTORY_OFFSET - 0x12E0 + 0x490 + 0x10
ITEM_OFFSET = INVENTORY_OFFSET - 0x12E0 + 0xB44


def decode_stock(data):
    """Return item counts and pooled magic for the six permanent characters."""
    def slots(raw, limit):
        counts = {}
        for key, count in zip(raw[::2], raw[1::2]):
            if not count:
                continue
            if not 1 <= key <= limit or count > 100 or key in counts:
                raise ValueError("Invalid FFVIII inventory slot")
            counts[key] = count
        return counts

    if len(data) != ITEM_OFFSET - MAGIC_OFFSET + 396:
        raise ValueError("Incomplete FFVIII inventory")
    spells = {}
    for start in range(0, 6 * 152, 152):
        for key, count in slots(data[start:start + 64], 50).items():
            spells[key] = spells.get(key, 0) + count
    return slots(data[-396:], 198), spells


def read_stock(pid):
    mem = WindowsMemory()
    module, _ = mem.find_module(pid)
    with mem.open(pid) as handle:
        def read(address, length):
            return mem.read(handle, address, length)

        width = pointer_size(read, module)
        def snapshot():
            save = int.from_bytes(read(module + SAVE_RVA, width), "little")
            return decode_stock(read(save + MAGIC_OFFSET, ITEM_OFFSET - MAGIC_OFFSET + 396))

        stock = snapshot()
        if stock != snapshot():
            raise ValueError("FFVIII inventory changed during reward selection")
        return stock


def visible_opponent_cards(state, slots):
    """Exclude played and player-held slots, including redistributed hands."""
    if not state["rules"]["open"] or slots is None or len(slots) != 10:
        return None
    used = set()
    cards = [c for row in state["board"] for c in row if c["occupied"]]
    cards += [dict(hand_slot=c["slot"], card_id=c["card_id"])
              for c in state["player_hand"] if not c["played"]]
    for card in cards:
        slot = card["hand_slot"]
        if slot not in range(10) or slot in used or slots[slot] != card["card_id"]:
            return None
        used.add(slot)
    if any(c >= len(CARD_NAMES) for c in slots):
        return None
    return [c for i, c in enumerate(slots) if i not in used]


def read_game_state(pid=None):
    """Read a settled match. Hand records can persist outside gameplay."""
    mem = WindowsMemory()
    pid = mem.find_pid() if pid is None else pid
    module, size = mem.find_module(pid)
    with mem.open(pid) as handle:
        def read(address, length):
            return mem.read(handle, address, length)

        width = pointer_size(read, module)
        if POINTER_RVA + width > size:
            raise RuntimeError("Unsupported DLL size")

        def snapshot():
            save = int.from_bytes(read(module + SAVE_RVA, width), "little")
            match = int.from_bytes(read(module + POINTER_RVA, width), "little")
            if not save or not match:
                raise RuntimeError("Game pointers unavailable")
            rules = read(save + RULES_OFFSET, 2)
            first = 0 if rules[0] & 1 else 5
            hand = read(match + PLAYER_OFFSET + (first - 5) * HAND_STRIDE,
                        (9 - first) * HAND_STRIDE + 1)
            script = int.from_bytes(read(module + CARDGAME_RVA, width), "little")
            args = read(script + CARDGAME_OFFSET, 10) if script else None
            return (save, match, read(save + INVENTORY_OFFSET, 110),
                    rules, hand[::HAND_STRIDE],
                    read(match + BOARD_OFFSET, BOARD_SIZE), args)

        for _ in range(5):
            sample = snapshot()
            if sample == snapshot():
                break
            time.sleep(0.03)
        else:
            raise RuntimeError("Game state changed during read")

    save, match, cards, (mask, trade), hand, raw, args = sample
    opponent = None
    if args and int.from_bytes(args[:4], "little") == mask and args[4] == trade:
        opponent = dict(deck_id=args[5], strategy=args[6], search=args[7],
                        level_mask=args[8], rare_chance=args[9])
    board = decode_board(raw)
    played = {cell["hand_slot"] for row in board for cell in row if cell["occupied"]}
    state = {
        "pid": pid, "module_base": module, "board_base": match + BOARD_OFFSET,
        "inventory_base": save + INVENTORY_OFFSET, "board": board,
        "opponent_parameters": opponent,
        "inventory": [
            {"card_id": i, "name": CARD_NAMES[i], "raw": value,
             "quantity": value & 127 if i < 77 else int(value == 0xF0)}
            for i, value in enumerate(cards)
        ],
        "rules": {name: bool(mask & (1 << i)) for i, name in enumerate(RULE_NAMES)},
        "rules_mask": mask, "trade_rule": TRADE_NAMES.get(trade), "trade_id": trade,
        "player_hand": [
            {"slot": slot, "card_id": card, "played": slot in played,
             "name": CARD_NAMES[card] if card < len(CARD_NAMES) else None}
            for slot, card in enumerate(hand[-5:], 5)
        ],
    }
    if state["rules"]["open"]:
        state["open_slots"] = list(hand)
        state["opponent_hand"] = visible_opponent_cards(state, hand)
    return state


def decode_message(data):
    """English field font. Keep line breaks and skip formatting arguments."""
    chars = []
    stream = iter(data)
    for byte in stream:
        if byte == 0:
            break
        if byte in (1, 2):
            chars.append("\n")
        elif 0x45 <= byte <= 0x5e:
            chars.append(chr(byte - 4))
        elif 0x5f <= byte <= 0x78:
            chars.append(chr(byte + 2))
        elif 0x21 <= byte <= 0x2a:
            chars.append(chr(byte + 15))
        elif byte in (3, 4, 5, 6, 9, 14):
            next(stream, None)
            chars.append(" ")
        else:
            chars.append({0x3a: "-", 0x40: "/", 0x2f: "?", 0x2d: ":"}.get(byte, " "))
    return "".join(chars).lower().split("\n")


def read_dialogues(pid):
    """Read active FFVIII windows through the game's 4 KiB page table."""
    mem = WindowsMemory()
    base, _ = mem.find_module(pid)
    with mem.open(pid) as handle:
        def read(address, length):
            return mem.read(handle, address, length)

        def pointer(rva):
            return int.from_bytes(read(base + rva, 4), "little")

        address = pointer(0x189627C) + 0x320
        result = []
        for index in range(8):
            offset = address + 60 * index
            record = read(offset, 60)
            if record[38] != 1 or record[40] != index or record[52] not in (7, 13):
                continue
            pos = int.from_bytes(record[24:28], "little")
            if not 0 < pos < 0x10000000:
                continue
            data = b""
            while len(data) < 512:
                page, start = divmod(pos, 4096)
                physical = pointer(0x188EDD0 + 4 * page)
                if not physical:
                    break
                block = read(physical + start, min(512 - len(data), 4096 - start))
                data += block
                if 0 in block:
                    break
                pos += len(block)
            if 0 not in data or record != read(offset, 60):
                continue
            rows = decode_message(data)
            first, last, selected = record[57:60]
            choice = None
            if record[52] == 13 and first <= selected <= last < len(rows):
                choice = selected - first
            if record[52] == 13 and (choice is None or last != first + 1):
                continue
            result.append((index, rows, choice))
        return result


def read_deck_cursor(pid, owned):
    """Return (page, row) for the original ordered list, including grey cards."""
    mem = WindowsMemory()
    module, size = mem.find_module(pid)
    if size < 0x1897040 + 4:
        return None
    with mem.open(pid) as handle:
        def snapshot():
            pointer = int.from_bytes(mem.read(handle, module + 0x1897040, 4), "little")
            if not pointer:
                return None
            data = mem.read(handle, pointer + 0xFD8, 0x99)
            if data[0x98] != len(owned) or data[:len(owned)] != bytes(owned):
                return None
            page, row = divmod(data[0x8E], 11)
            if page != data[0x86] or page * 11 >= len(owned):
                return None
            return page, row

        position = snapshot()
        return position if position is not None and snapshot() == position else None


def read_revealed_trade_cards(pid=None):
    """Read the opponent's five displayed cards on the post-match trade screen.

    Call only once the UI has revealed the cards for trading.
    """
    mem = WindowsMemory()
    pid = mem.find_pid() if pid is None else pid
    module, _ = mem.find_module(pid)
    with mem.open(pid) as handle:
        read = lambda address, size: mem.read(handle, address, size)
        width = pointer_size(read, module)
        match = int.from_bytes(read(module + POINTER_RVA, width), "little")
        if not match:
            raise RuntimeError("Trade pointer unavailable")
        cards = read(match + PLAYER_OFFSET - 5 * HAND_STRIDE, 4 * HAND_STRIDE + 1)[::HAND_STRIDE]
    if any(card >= len(CARD_NAMES) for card in cards):
        raise RuntimeError("Invalid revealed trade cards")
    return list(cards)


def read_rematch_hand(pid=None):
    """Read only cards currently in the player's hand during Sudden Death."""
    mem = WindowsMemory()
    pid = mem.find_pid() if pid is None else pid
    module, _ = mem.find_module(pid)
    with mem.open(pid) as handle:
        read = lambda address, size: mem.read(handle, address, size)
        width = pointer_size(read, module)
        match = int.from_bytes(read(module + POINTER_RVA, width), "little")
        if not match:
            raise RuntimeError("Match pointer unavailable")
        entries = []
        for slot in range(10):
            address = match + PLAYER_OFFSET - 5 * HAND_STRIDE + slot * HAND_STRIDE
            owner = read(address + 8, 1)[0]
            status = read(address + 12, 1)[0]
            if owner == 0x13 and status == 1:
                card = read(address, 1)[0]
                row = read(address + 14, 1)[0]
                if card >= len(CARD_NAMES) or row >= 5:
                    raise RuntimeError("Invalid rematch hand")
                entries.append({"slot": slot, "card_id": card, "name": CARD_NAMES[card],
                                "played": False, "row": row})
    return sorted(entries, key=lambda entry: entry["row"])


def format_board(data):
    lines = [f"PID: {data['pid']}  Board base: 0x{data['board_base']:08X}"]
    for row in data["board"]:
        labels = []
        for c in row:
            if c["occupied"]:
                label = f"{c['card']} ({c['owner']})"
            elif c["occupied"] is None:
                label = f"Unknown status {c['status']}"
            else:
                label = "Empty"
            labels.append(f"{label:25}")
        lines.append(" | ".join(labels))
    for row in data["board"]:
        for c in row:
            lines.append(f"[{c['row']},{c['column']}] Element={c['board_element']} "
                         f"Modifier={c['modifier']} Slot={c['hand_slot']} "
                         f"Raw={c['raw']}")
    lines += ["WARNING: "+w for w in data["warnings"]]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, help="Override automatic process discovery")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    parser.add_argument("--state", action="store_true", help="Full game state as JSON")
    args = parser.parse_args()
    try:
        if args.state:
            print(json.dumps(read_game_state(args.pid), indent=2))
            return 0
        data = read_board(args.pid)
        print(json.dumps(data, indent=2) if args.json else format_board(data))
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
