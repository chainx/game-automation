"""Run beside an NPC. F10 starts or stops. English UI, default keyboard controls."""
import argparse
from collections import Counter, deque
import ctypes
import json
import logging
import os
from ctypes import wintypes
from difflib import SequenceMatcher
from pathlib import Path
import re
import sys
import time
import traceback

import cv2
import numpy as np
import dxcam
from functools import lru_cache
import pytesseract
from pynput.keyboard import Key, Listener

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from game_automation import game_automation
from board_reader import (CARD_NAMES, WindowsMemory, read_game_state,
                          read_rematch_hand, read_revealed_trade_cards, read_stock,
                          visible_opponent_cards, read_deck_cursor)
from strategy import choose_move, load_distribution, simulate
from opponents import opponent_names, opponent_key
from refinement import available_stock, reward_value

CHALLENGE = "b"
CONFIRM = "x"
KEY_HOLD = 0.05
KEY_GAP = 0.07
LAST_CARD_GAP = 0.5
MATCH_START_GAP = 1.8
GAME_RESTART_DELAY = 1.0
LOG = logging.getLogger("triad")
LOG.propagate = False
LOG.addHandler(logging.NullHandler())


def configure_logging(enabled):
    LOG.handlers.clear()
    LOG.addHandler(logging.NullHandler())
    LOG.setLevel(logging.INFO)
    if enabled:
        LOG.addHandler(logging.StreamHandler(sys.stdout))


def reward_notice(text):
    return re.search(r"(.+)card\W+(acquired|lost)", text, re.I)


user32 = ctypes.windll.user32
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]


def check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


@lru_cache(maxsize=1)
def camera():
    return dxcam.create(output_color="RGB")


def cursor(frame):
    # Coordinates in the 960x720 game area, excluding black side bars.
    mask = cv2.inRange(frame, (180, 180, 180), (255, 255, 255))
    candidates = []
    for contour in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(contour)
        if 42 <= w <= 64 and 22 <= h <= 42 and 1.35 < w / h < 2.35:
            if 0.4 < cv2.contourArea(contour) / (w * h) < 0.83:
                candidates.append((x + w, y + h // 3))
    return candidates[0] if len(candidates) == 1 else None


def anchored_cursor(frame, anchors):
    """Locate the glove at one of the calibrated cursor positions."""
    candidates = set()
    mask = cv2.inRange(frame, (180, 180, 180), (255, 255, 255))
    for contour in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(contour)
        if not (49 <= w <= 58 and 27 <= h <= 34 and
                0.48 <= cv2.contourArea(contour) / (w * h) <= 0.61):
            continue
        for index, (ax, ay) in enumerate(anchors):
            if abs(x + w - ax) <= 10 and abs(y + h // 3 - ay) <= 12:
                candidates.add(index)
    return next(iter(candidates)) if len(candidates) == 1 else None


LIST_ANCHORS = [(158, 168 + 39 * row) for row in range(11)]
HAND_ANCHORS = [(736, 183 + 96 * row) for row in range(5)]
GRID_ANCHORS = [(316 + 160 * col, 183 + 192 * row)
                for row in range(3) for col in range(3)]


def text_lines(frame):
    data = pytesseract.image_to_data(frame, config="--psm 11", output_type=pytesseract.Output.DICT)
    lines = {}
    for i, word in enumerate(data["text"]):
        if word.strip():
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            x = data["left"][i]
            y = data["top"][i] + data["height"][i] // 2
            lines.setdefault(key, (x, y, []))[2].append(word)
    return [(x, y, " ".join(words).lower()) for x, y, words in lines.values()]


def mixing_offer(text):
    return bool(re.search(r"\b(mix\w*|spread\w*)\b", text) or
                "unfamiliar to this region" in text or "rules and ours" in text)


def deck_page_matches(frame, page_cards):
    if anchored_cursor(frame, LIST_ANCHORS) is None:
        return False
    # Selected cards turn grey. Another distinct card on the same page
    # can still identify it while the first label is unreadable.
    for row, card in enumerate(page_cards[:2]):
        top = 145 + 39 * row
        label = clean(pytesseract.image_to_string(frame[top:top+35, 200:490], config="--psm 7"))
        expected = clean(CARD_NAMES[card])
        if label == expected:
            return True
        if label and any(clean(name) == label for name in CARD_NAMES):
            return False
        if SequenceMatcher(None, label, expected).ratio() >= 0.85:
            return True
        if len(page_cards) == 1:
            grey = cv2.cvtColor(frame[top:top+35, 200:490], cv2.COLOR_RGB2GRAY)
            enhanced = cv2.threshold(grey, 105, 255, cv2.THRESH_BINARY_INV)[1]
            enhanced = cv2.resize(enhanced, None, fx=2, fy=2)
            label = clean(pytesseract.image_to_string(enhanced, config="--psm 7"))
            return label == expected
    return False


def displayed_rules(lines):
    # FFVIII combines active rules on one line, e.g. "Same/Plus".
    return {part.strip().replace(" ", "_")
            for _, _, line in lines
            for part in line.lower().strip("- ").split("/")}


def challenge_choice(point, lines):
    """Identify the selected row from the glove and aligned choice positions."""
    if point is None:
        return None
    x, y = point
    rows = sorted({ly for lx, ly, _ in lines
                   if x - 12 <= lx <= x + 65 or
                   (x - 80 <= lx <= x + 65 and abs(ly - y) < 18)})
    selected = [row for row in rows if abs(row - y) < 18]
    if len(selected) != 1:
        return None
    row = selected[0]
    above = any(28 <= row - other <= 60 for other in rows)
    below = any(28 <= other - row <= 60 for other in rows)
    if above == below:
        return None
    return 1 if above else 0


def dialogue_panels(frame):
    hsv = cv2.cvtColor(frame, cv2.COLOR_RGB2HSV)
    mask = cv2.inRange(hsv, (0, 0, 45), (180, 5, 120))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    for contour in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(contour)
        if w >= 110 and h >= 40 and cv2.contourArea(contour) / (w * h) > 0.65:
            yield x, y, w, h


def panel_lines(frame):
    """OCR only the game's grey dialogue panels to avoid background artwork."""
    lines = []
    for x, y, w, h in dialogue_panels(frame):
        crop = frame[y:y+h, x:x+w]
        lines.extend((x + lx, y + ly, line) for lx, ly, line in text_lines(crop))
    return lines


def trade_layout(frame):
    """The revealed hands have long horizontal borders at these heights."""
    edges = cv2.Canny(frame, 60, 130)
    borders = [np.any(edges[y-4:y+5, 80:878], axis=0).sum()
               for y in (132, 331, 388, 587)]
    return bool(sum(length > 620 for length in borders) >= 2)


def reward_cursor(frame):
    """The reward glove points into one of five horizontal card columns."""
    candidates = set()
    mask = cv2.inRange(frame, (180, 180, 180), (255, 255, 255))
    for contour in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(contour)
        if not (49 <= w <= 58 and 27 <= h <= 34 and
                0.48 <= cv2.contourArea(contour) / (w * h) <= 0.61):
            continue
        tip = x + w
        if 55 <= tip < 855 and 100 <= y + h // 3 <= 350:
            candidates.add((tip - 55) // 160)
    return next(iter(candidates)) if len(candidates) == 1 else None


def selected_rewards(frame, confirmed=None):
    """Read the red/blue ownership background at the bottom-left of each card."""
    selected = set()
    for slot in range(5):
        # Artwork can cover any single sample (e.g. Vysage's hand).
        # Count pixels matching the ownership gradient across the exposed card.
        bottom = 266 if confirmed is not None else 323
        patch = frame[141:bottom, 89 + 160 * slot:232 + 160 * slot].astype(int)
        red, green, blue = patch.transpose(2, 0, 1)
        # Blue and red backgrounds use the same RGB components, permuted.
        red_pixels = ((red - blue > 25) & (blue - green >= 8) &
                      (blue - green <= 24) & (red - blue <= 85)).sum()
        blue_pixels = ((blue - green > 25) & (green - red >= 8) &
                       (green - red <= 24) & (blue - green <= 85)).sum()
        if max(red_pixels, blue_pixels) < 100 or abs(red_pixels - blue_pixels) < 100:
            check(confirmed is not None, f"Reward card color is unclear at slot {slot}"
                  f" (red={red_pixels}, blue={blue_pixels})")
            if slot in confirmed:
                selected.add(slot)
        elif blue_pixels > red_pixels:
            selected.add(slot)
    return selected


def clean(name):
    return re.sub("[^a-z]", "", name.lower())


def verified_hand_row(live, entry, row):
    occupants = [card for card in live if card["row"] == row]
    return (len(occupants) == 1 and occupants[0]["slot"] == entry["slot"]
            and occupants[0]["card_id"] == entry["card_id"])


def cells_of(state):
    return [cell for row in state["board"] for cell in row]


def layout(state):
    return [(c["card_id"], c["owner_id"], c["modifier"]) if c["occupied"] else None
            for c in cells_of(state)]


def signature(state):
    return (state["rules_mask"], state["trade_id"],
            tuple((c["occupied"], c["hand_slot"], c["card_id"], c["owner_id"],
                   c["modifier"], c["board_element_id"]) for c in cells_of(state)))


def late_flip_score(final, current, score):
    """Accept ownership changes only on the same completed board and outcome."""
    if signature(final)[:2] != signature(current)[:2]:
        return None
    delta = 0
    for old, new in zip(cells_of(final), cells_of(current)):
        if (not old["occupied"] or not new["occupied"] or new["owner_id"] not in (0, 1)
                or any(old[k] != new[k] for k in ("card_id", "hand_slot", "modifier", "board_element_id"))):
            return None
        delta += new["owner_id"] - old["owner_id"]
    adjusted = score + delta
    return adjusted if (score - 5) * (adjusted - 5) > 0 else None


def after_reply(predicted, state):
    """Rebuild the NPC's last move from its newly occupied square, including combos."""
    cells = cells_of(state)
    added = [i for i, c in enumerate(cells) if c["occupied"] and predicted[i] is None]
    if not added:
        return predicted
    check(len(added) == 1, "Multiple unexpected placements")
    pos = added[0]
    return simulate(predicted, pos, cells[pos]["card_id"], 0, state["rules"],
                    [c["board_element_id"] for c in cells])


def sure_prompt(frame):
    if anchored_cursor(frame, [(448, 366)]) != 0:
        return False
    text = pytesseract.image_to_string(frame[280:445, 375:588], config="--psm 6")
    return "sure" in text.lower()


def validate_board(state, rematch=False):
    check(state["trade_rule"] and not state["rules"]["unknown"], "Unsupported rules")
    used = set()
    for row in state["board"]:
        for cell in row:
            check(cell["occupied"] is not None, "Board in transition")
            if not cell["occupied"]:
                continue
            slot = cell["hand_slot"]
            check(slot in range(10) and slot not in used and cell["owner_id"] in (0, 1)
                  and cell["card_id"] < 110, "Invalid board record")
            used.add(slot)
            if slot >= 5 and not rematch:
                check(state["player_hand"][slot - 5]["card_id"] == cell["card_id"],
                      "Player hand disagrees with board")
    check(all(c["name"] for c in state["player_hand"]), "Incomplete hand")


class TripleTriad(game_automation):
    def __init__(self, opponent=None):
        super().__init__()
        self.opponent = opponent
        self.override = opponent
        self.distribution = None
        self.hand_template = None
        self.unrecovered = Counter()
        self.f10_down = False
        self.stage = "idle"
        self.match_id = None
        self.report_cycles = False
        self.gained = self.lost = 0
        self.session_active = False
        self.session_log = None
        self.reset_diagnostics()

    def reset_diagnostics(self):
        self.board_history = deque(maxlen=12)
        self.last_frame = None
        self.last_input = None
        self.saved_frames = 0
        self.last_menu = None

    def trace_board(self, cells, cursor_row):
        raw = [c.get("raw") for c in cells]
        if self.board_history and self.board_history[-1]["raw_cells"] == raw:
            return
        self.board_history.append(dict(
            timestamp_ms=time.time_ns() // 1_000_000, cursor=cursor_row,
            count=sum(bool(c["occupied"]) for c in cells), raw_cells=raw,
            unknown_status={i: f"0x{c['status']:02X}" for i, c in enumerate(cells)
                            if c["occupied"] is None}))

    def diagnostics(self, event):
        details = dict(last_input=self.last_input, board_history=list(self.board_history))
        if self.stage == "challenge":
            details["menu"] = self.last_menu
        # Use only the last focus-checked game crop, even after alt-tab.
        if self.last_frame is None:
            return details
        captured, frame = self.last_frame
        details["frame_age_ms"] = round((time.monotonic() - captured) * 1000)
        if not self.session_log or (event != "desync" and self.saved_frames >= 3):
            return details
        path = self.session_log.with_name(
            f"{self.session_log.stem}_{self.match_id}_{self.stage}_{event}_{self.saved_frames}.png")
        try:
            ok, png = cv2.imencode(".png", cv2.cvtColor(frame, cv2.COLOR_RGB2BGR))
            if not ok:
                raise OSError("PNG encoding failed")
            path.write_bytes(png.tobytes())
            details["screenshot"] = path.name
            self.saved_frames += 1
        except (cv2.error, OSError) as exc:
            details["screenshot_error"] = str(exc)
        return details

    def event(self, event, **data):
        if LOG.isEnabledFor(logging.INFO):
            if event == "input":
                self.last_input = dict(timestamp_ms=time.time_ns() // 1_000_000, **data)
            elif event in ("resync", "desync"):
                data.update(self.diagnostics(event))
            line = json.dumps(dict(time=time.strftime("%Y-%m-%d %H:%M:%S"),
                                     timestamp_ms=time.time_ns() // 1_000_000,
                                     match=self.match_id, stage=self.stage, event=event,
                                     **data), default=str)
            LOG.info(line)
            if self.session_log:
                with self.session_log.open("a", encoding="utf8") as stream:
                    print(line, file=stream)

    def read(self):
        for attempt in range(4):
            self.guard()
            try:
                return read_game_state(self.pid)
            except RuntimeError as exc:
                if str(exc) != "Game state changed during read" or attempt == 3:
                    raise
                self.event("retry", reason=str(exc))
                time.sleep(0.05)

    def on_press(self, key):
        if key == self.execution_key and not self.f10_down:
            self.f10_down = True
            if not self.execute_script:
                if LOG.isEnabledFor(logging.INFO):
                    directory = Path(__file__).with_name("debug_logs")
                    directory.mkdir(exist_ok=True)
                    self.session_log = directory / f"triple_triad_{time.strftime('%Y-%m-%d_%H-%M-%S')}_{time.time_ns() % 1000000000:09d}.jsonl"
                self.gained = self.lost = 0
                self.unrecovered.clear()
                self.session_active = True
                print("Starting", flush=True)
                self.execute_script = True
            else:
                self.execute_script = False
                self.report_stop()

    def report_stop(self):
        if self.session_active:
            self.session_active = False
            self.event("stop", gained=self.gained, lost=self.lost)
            print(f"Stopped | Cards gained {self.gained} | Cards lost {self.lost}", flush=True)
            log, self.session_log = self.session_log, None
            if log:
                print(f"Debug log saved to {os.path.relpath(log, Path(__file__).resolve().parent.parent)}", flush=True)

    def on_release(self, key):
        if key == self.execution_key:
            self.f10_down = False

    def guard(self):
        check(self.execute_script, "F10 stop")
        window = user32.GetForegroundWindow()
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
        check(pid.value == self.pid, "FFVIII lost focus")
        return window

    def tap(self, key, wait=KEY_GAP):
        self.guard()
        self.event("input", key=str(key))
        self.key_press(key, hold=KEY_HOLD, wait=wait)

    def screen(self):
        window = self.guard()
        rect = wintypes.RECT()
        origin = wintypes.POINT()
        check(user32.GetClientRect(window, ctypes.byref(rect)) and
              user32.ClientToScreen(window, ctypes.byref(origin)), "Missing game window")
        height = min(rect.bottom, rect.right * 3 // 4)
        width = height * 4 // 3
        check(height >= 400, "Game window too small")
        left = origin.x + (rect.right - width) // 2
        top = origin.y + (rect.bottom - height) // 2
        region = (left, top, left + width, top + height)
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            self.guard()
            frame = camera().grab(region=region)
            self.guard()
            if frame is not None and frame[::16, ::16].max() > 30:
                crop = cv2.resize(frame, (960, 720), interpolation=cv2.INTER_AREA)
                self.last_frame = time.monotonic(), crop
                return crop
            time.sleep(0.04)
        raise RuntimeError("No fresh FFVIII frame from DirectX")

    def poll(self, probe, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.guard()
            result = probe()
            if result is not None and result is not False:
                return result
            time.sleep(0.04)
        return None

    def wait_for(self, probe, label, seconds=15):
        self.event("waiting", condition=label, timeout=seconds)
        result = self.poll(probe, seconds)
        if result is None:
            raise RuntimeError("Timed out waiting for " + label)
        self.event("verified", condition=label, result=result)
        return result

    def menu(self):
        frame = self.screen()
        lines = panel_lines(frame)
        point = cursor(frame)
        self.last_menu = dict(cursor=point, lines=lines)
        return point, lines, " ".join(line for _, _, line in lines)

    def challenge(self):
        field = self.screen()
        initial_panel = panel_lines(field)
        initial = " ".join(line for _, _, line in initial_panel)
        check("some cards together" not in initial, "Cannot verify previous rule offer on resume")
        if ((initial_panel and challenge_choice(cursor(field), initial_panel) is not None) or mixing_offer(initial) or
                ("trade" in initial and "quit" in initial) or "wanna play" in initial
                or "challenge me at cards" in initial or "caraway" in initial):
            field = None
        else:
            self.tap(CHALLENGE)
        deadline = time.monotonic() + 25
        retries = 0
        dialogue_seen = field is None
        previous = last_sent = None
        pages = repeats = 0
        initial_lines = set(initial.split()) if field is not None else set()
        while time.monotonic() < deadline:
            time.sleep(0.04)
            point, lines, text = self.menu()
            current = (text, bool(point))
            stable = current == previous
            previous = current
            if text or point:
                dialogue_seen = True
            if not dialogue_seen and retries < 20:
                frame = self.screen()
                if next(dialogue_panels(frame), None) is not None or cursor(frame):
                    dialogue_seen = True
                elif cv2.absdiff(cv2.resize(field, (48, 36)), cv2.resize(frame, (48, 36))).mean() < 8:
                    self.event("retry", reason="challenge still on field")
                    self.tap(CHALLENGE)
                    retries += 1
                continue
            if "trade" in text and "play" in text and "quit" in text:
                if not point or not any("play" in line and abs(y - point[1]) < 18
                                        for _, y, line in lines):
                    continue
                state = self.read()
                trade = state["trade_rule"]
                check(trade and trade.lower() in text and not state["rules"]["unknown"],
                      "Trade prompt disagrees with memory")
                shown = displayed_rules(lines)
                if any(enabled != (rule in shown) for rule, enabled in state["rules"].items()):
                    if not stable:
                        self.event("rule_mismatch", expected=state["rules"], lines=lines)
                    continue

                self.tap(CONFIRM, wait=0.18)
                if not state["rules"].get("random") and anchored_cursor(self.screen(), LIST_ANCHORS) is None:
                    _, _, prompt = self.menu()
                    if all(word in prompt for word in ("trade", "play", "quit")):
                        self.event("retry", reason="Play prompt still open")
                        continue
                return state, field
            if mixing_offer(text):
                raise RuntimeError("Rule mixing prompt")
            if "trade" in text or "rules" in text or "quit" in text:
                continue
            if not set(text.split()) - initial_lines:
                continue
            # Introductory pages may contain no card-related words at all.
            # Challenge choices have two rows, with acceptance on top.
            if point:
                choice = challenge_choice(point, lines)
                if choice is None or not stable:
                    continue
                if choice == 1:
                    self.event("challenge_cursor", action="select top option")
                    self.tap(Key.up, wait=0.12)
                    previous = None
                    continue
            elif (not stable or len(re.findall(r"[a-z]{2,}", text)) < 2 or
                  any(re.fullmatch(r"\W*(yes|no|ok|play|sure|cancel)\W*", line)
                      for _, _, line in lines)):
                continue
            if current == last_sent:
                repeats += 1
                check(repeats <= 2, "Challenge dialogue did not advance")
                self.event("retry", reason="challenge dialogue unchanged", text=text)
            else:
                pages += 1
                check(pages <= 5, "Unexpected challenge dialogue sequence")
                repeats = 0
            self.event("challenge_dialogue", page=pages, text=text, cursor=point)
            self.tap(CONFIRM, wait=0.12)
            last_sent = current
            previous = None
        raise RuntimeError("Challenge prompt unavailable or rules mismatch")

    def deck(self, state):
        if state["rules"]["random"]:
            return
        owned = [item["card_id"] for item in state["inventory"] if item["quantity"]]
        check(len(owned) >= 5, "Need five distinct available cards")
        wanted = owned[-5:]
        quantities = [item["quantity"] for item in state["inventory"]]
        self.event("deck", cards=[CARD_NAMES[i] for i in wanted])

        memory_verified = False

        def deck_row(page):
            nonlocal memory_verified
            frame = self.screen()
            row = anchored_cursor(frame, LIST_ANCHORS)
            if row is None:
                return None
            try:
                position = read_deck_cursor(self.pid, owned)
            except OSError:
                position = None
            if position is not None:
                if position != (page, row):
                    return None
                if not memory_verified:
                    self.event("deck_memory_verified", page=page, row=row, count=len(owned))
                    memory_verified = True
                return row
            if deck_page_matches(frame, owned[11 * page:11 * page + 11]):
                return row
            return None

        def page_ready(index):
            return deck_row(index) is not None

        self.wait_for(lambda: page_ready(0), "deck list")
        current_page = 0
        for index in reversed(range(len(owned) - 5, len(owned))):
            target_page, row = divmod(index, 11)
            if target_page != current_page:
                for attempt in range(3):
                    self.wait_for(lambda: page_ready(current_page), "current deck page", 1.5)
                    self.tap(Key.left)
                    if self.poll(lambda: page_ready(target_page), 0.65):
                        current_page = target_page
                        break
                    self.event("retry", reason="page unchanged", page=current_page)
                else:
                    raise RuntimeError("Cannot reach deck page")
            for attempt in range(4):
                current = self.wait_for(lambda: deck_row(current_page),
                                        "deck cursor")
                if current == row:
                    break
                # The menu wraps across eleven rows even when the last rows are blank.
                down = (row - current) % 11
                keys = [Key.down] * down if down <= 5 else [Key.up] * (11 - down)
                for key in keys:
                    self.tap(key)
            else:
                check(deck_row(current_page) == row, "Target card unavailable")
            card = owned[index]
            quantities[card] -= 1

            def selected():
                actual = [item["quantity"] for item in self.read()["inventory"]]
                if actual == quantities:
                    return True
                previous = quantities.copy()
                previous[card] += 1
                check(actual == previous, "Unexpected card selected")
                return False

            for attempt in range(3):
                if attempt:
                    if selected():
                        break
                    self.wait_for(lambda: page_ready(current_page), "deck page after selection", 1.5)
                    check(deck_row(current_page) == row,
                          "Deck cursor changed after missed selection")
                    if selected():
                        break
                    self.event("retry", reason="card not selected", card=card)
                self.tap(CONFIRM, wait=LAST_CARD_GAP if index == len(owned) - 5 else KEY_GAP)
                if self.poll(selected, 0.65):
                    break
            else:
                raise RuntimeError("Deck quantity did not change")

        self.wait_for(lambda: sure_prompt(self.screen()), "deck confirmation")
        self.tap(CONFIRM, wait=MATCH_START_GAP)
        if sure_prompt(self.screen()):
            self.event("retry", reason="deck prompt still open")
            self.tap(CONFIRM, wait=MATCH_START_GAP)
        return wanted

    def locate_cursor(self, frame, anchors):
        row = anchored_cursor(frame, anchors)
        if anchors is not HAND_ANCHORS:
            return row
        # Learn the glove from a clean turn. Bright artwork touching its
        # outline can merge contours without changing the glove interior.
        if row is not None:
            if self.hand_template is None:
                x, y = anchors[row]
                patch = frame[y-10:y+20, x-54:x]
                mask = cv2.inRange(patch, (180,)*3, (255,)*3)
                if 0.25 < mask.mean() / 255 < 0.8:
                    self.hand_template = mask
            return row
        if self.hand_template is None:
            return None
        matches = []
        for index, (x, y) in enumerate(anchors):
            area = frame[y-22:y+32, x-66:x+12]
            mask = cv2.inRange(area, (180,)*3, (255,)*3)
            score = cv2.matchTemplate(mask, self.hand_template, cv2.TM_CCOEFF_NORMED).max()
            if score >= 0.85:
                matches.append(index)
        return matches[0] if len(matches) == 1 else None

    def move_cursor(self, anchors, target, columns):
        for _ in range(5):
            current = self.wait_for(lambda: self.locate_cursor(self.screen(), anchors), "cursor", 4)
            self.event("cursor", current=current, target=target)
            if current == target:
                return
            row, col = divmod(current, columns)
            target_row, target_col = divmod(target, columns)
            # Execute the complete route at the original input cadence.
            # Verify the destination before confirmation and correct any
            # movement ignored by a menu or card animation.
            for _ in range(abs(target_col - col)):
                self.tap(Key.right if col < target_col else Key.left)
            for _ in range(abs(target_row - row)):
                self.tap(Key.down if row < target_row else Key.up)
        check(self.locate_cursor(self.screen(), anchors) == target, "Cursor did not reach target")

    def play(self, state, rematch):
        start = time.monotonic()
        # Sudden Death redistributes both hands, including our own high-level cards.
        decision = dict(state, opponent_parameters=None) if rematch else state
        entry, pos = choose_move(decision, self.event if LOG.isEnabledFor(logging.INFO) else None,
                                 None if rematch else self.distribution)
        self.event("move", board=layout(state), hand=state["player_hand"],
                   card=entry["name"], position=pos, seconds=round(time.monotonic() - start, 3))
        remaining = [card["slot"] for card in state["player_hand"] if not card["played"]]
        row = entry["row"] if rematch else 5 - len(remaining) + remaining.index(entry["slot"])
        expected = clean(entry["name"])

        def unchanged():
            current = self.read()
            if rematch:
                current["player_hand"] = read_rematch_hand(self.pid)
            check(signature(current) == signature(state) and
                  current["player_hand"] == state["player_hand"] and
                  current.get("open_slots") == state.get("open_slots"),
                  "Board or hand changed before placement")

        for attempt in range(4):
            self.move_cursor(HAND_ANCHORS, row, 1)
            frame = self.screen()
            label = clean(pytesseract.image_to_string(frame[600:655, 265:695], config="--psm 7"))
            if (self.locate_cursor(frame, HAND_ANCHORS) != row or
                    not (SequenceMatcher(None, label, expected).ratio() >= 0.7 or expected in label)):
                self.event("retry", reason="hand OCR", expected=expected, label=label, row=row)
                live = read_rematch_hand(self.pid)
                known_other = label != expected and any(clean(name) == label for name in CARD_NAMES)
                if (known_other or attempt == 0 or self.locate_cursor(frame, HAND_ANCHORS) != row
                        or not verified_hand_row(live, entry, row)):
                    row = next((c["row"] for c in live if c["slot"] == entry["slot"]
                                and c["card_id"] == entry["card_id"]), row)
                    time.sleep(0.1)
                    continue
                self.event("verified", condition="unreadable label, live hand slot and cursor agree",
                           row=row, card=expected)
            unchanged()
            self.tap(CONFIRM)
            if self.poll(lambda: anchored_cursor(self.screen(), GRID_ANCHORS), 0.6) is not None:
                break
            self.event("retry", reason="grid did not open")
        else:
            raise RuntimeError("Cannot verify hand selection")

        def placed():
            cells = cells_of(self.read())
            for i, cell in enumerate(cells):
                if cell["occupied"] and cell["hand_slot"] == entry["slot"]:
                    check(cell["card_id"] == entry["card_id"], "Unexpected card placed")
                    return i
            return None

        for attempt in range(3):
            self.move_cursor(GRID_ANCHORS, pos, 3)
            unchanged()
            self.tap(CONFIRM)
            actual = self.poll(placed, 0.75)
            if actual is not None:
                self.event("placement_verified", card=entry["name"], position=actual)
                if actual != pos:
                    self.event("desync", reason="placement corrected", expected=pos, actual=actual)
                return simulate(layout(state), actual, entry["card_id"], 1, state["rules"],
                                [c["board_element_id"] for c in cells_of(state)])
            self.event("retry", reason="placement not registered")
        raise RuntimeError("Cannot verify placement")

    def match(self, initial, expected):
        self.hand_template = None
        rematch = False
        predicted = [None] * 9
        spare = None
        candidate = None
        mismatch = None
        last_issue = None
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            frame = self.screen()
            point = self.locate_cursor(frame, HAND_ANCHORS)
            state = self.read()
            cells = cells_of(state)
            self.trace_board(cells, point)
            count = sum(bool(c["occupied"]) for c in cells)
            played = 9 - predicted.count(None)
            next_turn = count == min(9, played + 1) or played == count == 0
            if not next_turn or (count != 9 and point is None):
                candidate = None
                mismatch = None
                if deadline - time.monotonic() < 40:
                    unknown = self.board_history[-1]["unknown_status"]
                    issue = (f"Unknown board status by square: {unknown}" if unknown else
                             "Waiting for hand cursor" if next_turn else "Waiting for board update")
                    if issue != last_issue:
                        last_issue = issue
                        self.event("resync", reason=issue, board=layout(state), played=played,
                                   hand=state["player_hand"], cursor=point,
                                   template_available=self.hand_template is not None,
                                   predicted=predicted, observed_count=count,
                                   missing_squares=[i for i, c in enumerate(cells)
                                                    if predicted[i] and not c["occupied"]])
                time.sleep(0.06)
                continue
            try:
                if rematch and count < 9:
                    state["player_hand"] = read_rematch_hand(self.pid)
                    if state["rules"]["open"]:
                        state["opponent_hand"] = visible_opponent_cards(state, state["open_slots"])
                validate_board(state, rematch)
                check((state["rules_mask"], state["trade_id"]) ==
                      (initial["rules_mask"], initial["trade_id"]), "Rules changed")
                if expected:
                    check(sorted(c["card_id"] for c in state["player_hand"]) == expected,
                          "Selected deck mismatch")
                hand_size = sum(not c["played"] for c in state["player_hand"])
                if count < 9:
                    check(hand_size == 5 - count // 2, "Unexpected player turn count")
                else:
                    check(spare in (0, 1) and (rematch or spare == hand_size),
                          "Final hand count mismatch")
                expected_board = after_reply(predicted, state)
                actual = layout(state)
                if actual != expected_board:
                    same_cards = all((a is None and b is None) or
                                     (a and b and a[0] == b[0] and a[2] == b[2])
                                     for a, b in zip(actual, expected_board))
                    check(count < 9 and same_cards, "Flips still changing")
                    key = signature(state), state["player_hand"], point
                    if mismatch is None or mismatch[0] != key:
                        mismatch = key, time.monotonic()
                    check(time.monotonic() - mismatch[1] >= 2, "Flips still changing")
                    if candidate is None:
                        self.event("ownership_correction", expected=expected_board, observed=actual)
                else:
                    mismatch = None
            except RuntimeError as exc:
                if str(exc) != "Flips still changing":
                    mismatch = None
                candidate = None
                if str(exc) != last_issue:
                    last_issue = str(exc)
                    self.event("resync", reason=last_issue, board=layout(state),
                               hand=state["player_hand"], expected=expected, predicted=predicted,
                               cursor=point)
                time.sleep(0.08)
                continue

            key = signature(state), state["player_hand"], state.get("opponent_hand")
            if key != candidate:
                candidate = key
                time.sleep(0.16 if count == 9 else 0.045)
                continue
            candidate = None
            mismatch = None
            if last_issue:
                self.event("recovered", reason=last_issue)
            last_issue = None
            for i, cell in enumerate(cells):
                if cell["occupied"] and predicted[i] is None:
                    self.event("opponent_move", card=CARD_NAMES[cell["card_id"]],
                               position=i, board=layout(state),
                               flips=[j for j, old in enumerate(predicted)
                                      if old and old[1] != cells[j]["owner_id"]])
            self.event("board_verified", board=layout(state), count=count)
            if count == 9:
                blue = sum(c["owner_id"] for c in cells) + spare
                self.event("win" if blue > 5 else "loss" if blue < 5 else "draw",
                           score=blue, board=layout(state), spare=spare)
                if blue != 5 or not state["rules"]["sudden_death"]:
                    return blue, state

                self.advance_result(state, rematch=True)
                expected = None
                rematch = True
                predicted = [None] * 9
                spare = None
            else:
                predicted = self.play(state, rematch)
                spare = hand_size - 1
            deadline = time.monotonic() + 45
            time.sleep(0.1)
        raise RuntimeError(last_issue or "Timed out waiting for a player turn or result")

    def advance_result(self, final, rematch=False, score=None):
        # The initial settle check takes 160ms. Start ~0.35s earlier than before.
        time.sleep(0.8)
        deadline = time.monotonic() + 9
        attempts = 0
        last = 0
        while time.monotonic() < deadline:
            frame = self.screen()
            if trade_layout(frame):
                check(not rematch, "Unexpected trade instead of Sudden Death")
                self.event("trade_screen_verified", attempts=attempts)
                return score
            current = self.read()
            if signature(current) != signature(final):
                if rematch and sum(c["occupied"] is False for c in cells_of(current)) >= 8:
                    return
                if score is not None and not attempts:
                    adjusted = late_flip_score(final, current, score)
                    if adjusted is not None:
                        time.sleep(0.2)
                        if signature(self.read()) == signature(current):
                            self.event("recovered", reason="late result flips", previous=score,
                                       score=adjusted, board=layout(current))
                            final, score = current, adjusted
                time.sleep(0.06)
                continue
            if (reward_cursor(frame) is not None or
                    anchored_cursor(frame, HAND_ANCHORS + GRID_ANCHORS) is not None):
                continue
            if time.monotonic() - last >= (0.18 if attempts < 3 else 1.0):
                last = time.monotonic()
                self.tap(CONFIRM)
                attempts += 1
                if rematch:
                    time.sleep(0.3)
            else:
                time.sleep(0.03)
        raise RuntimeError("Result did not advance")

    def finish(self, state, blue, field, final):
        trade = state["trade_rule"]
        before = [c["quantity"] for c in state["inventory"]]
        chosen = []
        if blue != 5:
            blue = self.advance_result(final, score=blue)
        else:
            time.sleep(0.8)
            check(signature(self.read()) == signature(final), "Draw board changed")
            self.tap(CONFIRM)
        amount = {"One": 1, "Diff": min(5, abs(2 * blue - 10)), "All": 5}.get(trade, 0)
        if blue > 5 and trade in ("One", "Diff") and (
                amount < 5 or self.poll(lambda: reward_cursor(self.screen()), 0.65) is not None):
            def prompt_count():
                frame = self.screen()
                if not trade_layout(frame):
                    return None
                text = pytesseract.image_to_string(frame[63:122, 292:670], config="--psm 7", timeout=2)
                match = re.search(r"select\s*([1-5])\s*card", text, re.I)
                self.event("reward_prompt", text=text.strip())
                return int(match[1]) if match else None

            shown = self.wait_for(prompt_count, "number of rewards", 5)
            check(trade != "One" or shown == 1, "One trade requires exactly one reward")
            if shown != amount:
                self.event("desync", reason="reward count corrected", expected=amount, actual=shown)
                amount = shown
            revealed = read_revealed_trade_cards(self.pid)
            check(all(revealed[c["hand_slot"]] == c["card_id"] for c in cells_of(final)
                      if c["hand_slot"] < 5), "Trade cards disagree with board")
            self.stage = "rewards"
            chosen = self.pick_rewards(revealed, amount, before)
        self.stage = "notices"
        deadline = time.monotonic() + 40
        last_notice = None
        while time.monotonic() < deadline:
            frame = self.screen()
            current = self.read()
            difference = 255 if field is None else cv2.absdiff(
                cv2.resize(field, (48, 36)), cv2.resize(frame, (48, 36))).mean()
            if difference < 12 or (field is None and state["rules_mask"] and not current["rules_mask"]):
                after = [c["quantity"] for c in current["inventory"]]
                time.sleep(0.12)
                if after != [c["quantity"] for c in self.read()["inventory"]]:
                    continue
                self.record_result(blue, trade, before, after, chosen, amount)
                return
            strip = frame[:132, 230:730]
            text = pytesseract.image_to_string(strip, config="--psm 11").lower()
            popup = reward_notice(text)
            if not popup and trade_layout(frame):
                text = pytesseract.image_to_string(frame[66:119, 295:670], config="--psm 7").lower()
                popup = reward_notice(text)
            if popup:
                notice = popup.group(0).strip()
                self.event("notice", text=notice)
                if last_notice == notice:
                    time.sleep(0.15)
                last_notice = notice
                # Only retry while the exact same notice is still visible.
                for _ in range(3):
                    fresh = self.screen()[:132, 230:730]
                    if cv2.absdiff(strip, fresh).mean() > 2:
                        break
                    self.tap(CONFIRM, wait=0.13)
            else:
                last_notice = None
                time.sleep(0.05)
        raise RuntimeError("Could not verify end of trade")

    def record_result(self, blue, trade, before, after, chosen, amount):
        gains = [CARD_NAMES[i] for i in range(len(before)) for _ in range(after[i] - before[i])]
        losses = [CARD_NAMES[i] for i in range(len(before)) for _ in range(before[i] - after[i])]
        self.unrecovered.update(losses)
        reclaimed = Counter(gains) & self.unrecovered
        self.unrecovered -= reclaimed
        new_cards = list((Counter(gains) - reclaimed).elements())
        self.gained += len(new_cards)
        self.lost = self.unrecovered.total()
        outcome = "Won" if blue > 5 else "Lost" if blue < 5 else "Draw"
        self.event("complete", outcome=outcome, score=blue, gained=new_cards, lost=losses,
                   reclaimed=list(reclaimed.elements()), outstanding=dict(self.unrecovered))
        print(f"{outcome} | Gained {', '.join(new_cards) or 'none'}", flush=True)
        delta = len(gains) - len(losses)
        expected_delta = (blue - 5) if trade == "Direct" else (
            amount if blue > 5 else -amount if blue < 5 else 0)
        check(delta == expected_delta or (blue > 5 and 0 <= delta <= expected_delta),
              "Unexpected inventory change after trade")
        check(all(after[i] >= min(100, before[i] + chosen.count(i)) for i in chosen),
              "Reward differs from inventory")

    def pick_rewards(self, revealed, amount, before):
        try:
            stock = read_stock(self.pid)
            self.event("reward_inventory", items=stock[0], magic=stock[1])
        except (OSError, ValueError, RuntimeError) as error:
            self.event("reward_inventory_unavailable", error=str(error))
            stock = None
        counts = list(before)
        available = set(range(5))
        targets = []
        rounds = []
        while len(targets) < amount:
            projected = available_stock(*stock, counts) if stock is not None else None
            values = [reward_value(i, counts[i], projected) for i in revealed]
            # When every useful refinement is already stocked, prefer the
            # best reserve yield, then the card with fewer copies.
            reserve = [reward_value(i, counts[i]) for i in revealed]
            target = max(available, key=lambda i: (values[i], reserve[i], -counts[revealed[i]], -i))
            rounds.append(dict(values=values, reserve=reserve, quantities=[counts[i] for i in revealed],
                               target=target))
            counts[revealed[target]] += 1
            targets.append(target)
            available.remove(target)
        self.event("rewards", offered=[CARD_NAMES[i] for i in revealed], targets=sorted(targets),
                   values=rounds[0]["values"] if rounds else [], rounds=rounds)
        self.select_reward_subset(targets, amount)
        return [revealed[slot] for slot in targets]

    def select_reward_subset(self, targets, amount):
        """Replan from the visible toggles after every input, including missed ones."""
        wanted = set(targets)
        check(len(wanted) == amount and wanted <= set(range(5)), "Invalid reward subset")
        deadline = time.monotonic() + 25
        last_toggle = None
        missing_since = None
        recovery_moves = 0
        last_issue = None
        last_observation = None
        while time.monotonic() < deadline:
            frame = self.screen()
            if not trade_layout(frame):
                time.sleep(0.05)
                continue
            if sure_prompt(frame):
                check(last_toggle is not None, "Unexpected reward prompt")
                slot, previous = last_toggle
                selected = selected_rewards(frame, previous ^ {slot})
                check(selected == wanted, f"Reward prompt mismatch: {selected} vs {wanted}")
                self.tap(CONFIRM, wait=0.35)
                if sure_prompt(self.screen()):
                    self.event("retry", reason="reward prompt still open")
                    self.tap(CONFIRM)
                return
            current = reward_cursor(frame)
            if current is None:
                if missing_since is None:
                    missing_since = time.monotonic()
                elif time.monotonic() - missing_since > 1.5 and recovery_moves < 3:
                    # Only navigate when the reward instruction is visible.
                    text = pytesseract.image_to_string(frame[63:122, 292:670],
                                                       config="--psm 7", timeout=2)
                    if re.search(r"select\s*[1-5]\s*card", text, re.I):
                        self.event("retry", reason="reward cursor missing")
                        self.tap(Key.left)
                        recovery_moves += 1
                        missing_since = time.monotonic()
                time.sleep(0.04)
                continue
            missing_since = None
            try:
                selected = selected_rewards(frame)
            except RuntimeError as exc:
                if str(exc) != last_issue:
                    last_issue = str(exc)
                    self.event("retry", reason=last_issue)
                time.sleep(0.05)
                continue
            last_issue = None
            observation = (current, tuple(sorted(selected)))
            if observation != last_observation:
                self.event("reward_selection", cursor=current, selected=sorted(selected),
                           wanted=sorted(wanted))
                last_observation = observation
            if selected == wanted:
                time.sleep(0.05)
                continue
            extra = selected - wanted
            target = min(extra) if extra else min(wanted - selected)
            if current != target:
                self.tap(Key.right if current < target else Key.left)
                continue
            if last_toggle == (current, selected):
                self.event("retry", reason="reward toggle missed", slot=current)
            last_toggle = current, selected
            self.tap(CONFIRM, wait=0.26)
        raise RuntimeError("Cannot verify reward selection" +
                           (f": {last_issue}" if last_issue else ""))

    def main(self):
        self.reset_diagnostics()
        self.match_id = time.time_ns()
        self.stage = "challenge"
        try:
            self.pid = WindowsMemory().find_pid()
            state, field = self.challenge()
            params = state["opponent_parameters"]
            names = opponent_names()
            self.opponent = (opponent_key(self.override, names) if self.override else
                             str(params["deck_id"]) if params else None)
            mask = (params["level_mask"] & 127 or 1) if params else None
            self.distribution = load_distribution(self.opponent, mask=mask)
            self.event("distribution", mode="game", mask=self.distribution["mask"])
            self.event("rules", rules=state["rules"], trade=state["trade_rule"],
                       opponent=self.opponent, opponent_name=names.get(self.opponent), parameters=params)
            self.stage = "deck"
            expected = self.deck(state)
            self.stage = "match"
            blue, final = self.match(state, expected)
            self.stage = "result"
            self.finish(state, blue, field, final)
            self.stage = "field"
            time.sleep(GAME_RESTART_DELAY)
        except Exception as exc:
            self.execute_script = False
            self.stop_reason = str(exc)
            if self.stop_reason != "F10 stop":
                self.event("desync", reason=str(exc), traceback=traceback.format_exc())
                print("Paused:", exc, flush=True)
            self.report_stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", action=argparse.BooleanOptionalAction, default=True,
                        help="Print detailed diagnostics. Both modes save session logs.")
    parser.add_argument("--opponent", help="Opponent name or deck ID")
    args = parser.parse_args()
    try:
        bot = TripleTriad(args.opponent)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        parser.error(str(exc))
    configure_logging(args.log)
    print("Ready. F10 beside an NPC to start or stop.", flush=True)
    with Listener(on_press=bot.on_press, on_release=bot.on_release):
        bot.run_script(listen=False)
