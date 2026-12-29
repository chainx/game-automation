import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
import numpy as np
import automation as bot
import board_reader as reader

from automation import verified_hand_row
from strategy import simulate


class DiagnosticTests(unittest.TestCase):
    def test_quiet_mode_records_unknown_status_and_last_game_frame(self):
        runner = bot.TripleTriad()
        runner.stage = "match"
        runner.match_id = 123
        cells = [dict(raw="FE 00", status=254, occupied=None)]
        runner.trace_board(cells, 3)
        runner.trace_board(cells, 3)
        runner.last_frame = bot.time.monotonic(), np.zeros((20, 20, 3), np.uint8)
        with TemporaryDirectory() as folder, patch.object(bot.LOG, "isEnabledFor", return_value=True):
            runner.session_log = Path(folder) / "test.jsonl"
            runner.event("input", key="x")
            runner.event("desync", reason="FFVIII lost focus")
            record = json.loads(runner.session_log.read_text().splitlines()[-1])
            self.assertEqual(record["last_input"]["key"], "x")
            self.assertEqual(len(record["board_history"]), 1)
            self.assertEqual(record["board_history"][0]["unknown_status"], {"0": "0xFE"})
            self.assertTrue((Path(folder) / record["screenshot"]).read_bytes().startswith(b"\x89PNG"))
        runner.reset_diagnostics()
        self.assertFalse(runner.board_history)
        self.assertIsNone(runner.last_frame)

    def test_history_bounded_and_image_failure_nonfatal(self):
        runner = bot.TripleTriad()
        for i in range(20):
            runner.trace_board([dict(raw=str(i), occupied=True)], None)
        self.assertEqual(len(runner.board_history), 12)
        runner.last_frame = bot.time.monotonic(), np.zeros((20, 20, 3), np.uint8)
        runner.session_log = Path("test.jsonl")
        with patch.object(Path, "write_bytes", side_effect=OSError("disk full")):
            self.assertEqual(runner.diagnostics("resync")["screenshot_error"], "disk full")


class BoardStatusTests(unittest.TestCase):
    def test_caraway_seventh_move_preserves_centre_card(self):
        raw = bytearray(reader.BOARD_SIZE)
        records = ("0200010000000000", "02000A0100000000", "0200590901000000",
                   "02006C0501000000", "8200070200000000", "0200020300000000",
                   "0000020300000000", "00005B0801000000", "0200670701000000")
        for offset, record in zip(reader.CELL_OFFSETS, records):
            raw[offset:offset+8] = bytes.fromhex(record)
        state = dict(board=reader.decode_board(raw), trade_rule="One",
                     rules=dict(unknown=False, same=True, plus=False, same_wall=False, elemental=False),
                     player_hand=[dict(card_id=i, name=bot.CARD_NAMES[i]) for i in (108,105,103,91,89)])
        predicted = [(1,0,0), (10,0,0), (89,1,0), (108,1,0), (7,0,0),
                     None, None, None, (103,1,0)]
        self.assertEqual(sum(bool(c["occupied"]) for c in bot.cells_of(state)), 7)
        bot.validate_board(state)
        self.assertEqual(bot.layout(state), bot.after_reply(predicted, state))


class RewardChoiceTests(unittest.TestCase):
    def test_one_trade_breaks_zero_tie_by_reserve_yield(self):
        runner = bot.TripleTriad()
        runner.pid = 1
        runner.select_reward_subset = Mock()
        runner.event = Mock()
        # Funguar, Cockatrice, Blood Soul, Gesper and Bite Bug.
        offered = [1, 10, 8, 6, 2]
        with patch.object(bot, "read_stock", return_value=({i: 100 for i in range(1, 199)}, {})):
            chosen = runner.pick_rewards(offered, 1, [2] * 110)
        self.assertEqual(runner.event.call_args.kwargs["values"], [0] * 5)
        self.assertEqual(chosen, [6])
        runner.select_reward_subset.assert_called_once_with([3], 1)

    def test_diff_prioritizes_actual_shortage_over_reserve(self):
        runner = bot.TripleTriad()
        runner.pid = 1
        runner.select_reward_subset = Mock()
        with patch.object(bot, "read_stock", return_value=({}, {49: 300})):
            chosen = runner.pick_rewards([5, 8, 10, 1, 2], 2, [1] * 110)
        self.assertEqual(chosen, [10, 8])


class DeckPageTests(unittest.TestCase):
    def test_memory_navigates_single_card_page_without_label_ocr(self):
        runner = bot.TripleTriad()
        runner.pid = 1
        runner.guard = Mock()
        runner.screen = Mock()
        owned = list(range(66)) + [108]
        inventory = [dict(card_id=i, quantity=int(i in owned)) for i in range(110)]
        state = dict(inventory=inventory, rules=dict(random=False))
        runner.read = Mock(return_value=state)
        page = row = 0
        picked = []

        def tap(key, **kwargs):
            nonlocal page, row
            if key == bot.Key.left:
                page = (page - 1) % 7
            elif key == bot.Key.up:
                row = (row - 1) % 11
            elif key == bot.CONFIRM and len(picked) < 5:
                card = owned[11 * page + row]
                picked.append(card)
                inventory[card]["quantity"] -= 1

        runner.tap = tap
        with patch.object(bot, "anchored_cursor", side_effect=lambda *_: row), \
             patch.object(bot, "read_deck_cursor", side_effect=lambda *_: (page, row)), \
             patch.object(bot, "deck_page_matches", side_effect=AssertionError("unexpected OCR")), \
             patch.object(bot, "sure_prompt", side_effect=[True, False]):
            self.assertEqual(runner.deck(state), owned[-5:])
        self.assertEqual(picked, owned[-5:][::-1])

    def test_single_greyed_seifer(self):
        frame = np.zeros((720, 960, 3), dtype=np.uint8)
        cards = [bot.CARD_NAMES.index("Seifer")]
        with patch.object(bot, "anchored_cursor", return_value=0), \
             patch.object(bot.pytesseract, "image_to_string", side_effect=["", "Seif er", "", "Odin"]):
            self.assertTrue(bot.deck_page_matches(frame, cards))
            self.assertFalse(bot.deck_page_matches(frame, cards))

    def test_greyed_ifrit_on_page_seven(self):
        frame = np.zeros((720, 960, 3), dtype=np.uint8)
        cards = [bot.CARD_NAMES.index(name) for name in ("Ifrit", "Sacred", "Diablos")]
        with patch.object(bot, "anchored_cursor", return_value=0), \
             patch.object(bot.pytesseract, "image_to_string",
                          side_effect=["", "sacred", "", "Zell", "Odin"]):
            self.assertTrue(bot.deck_page_matches(frame, cards))
            self.assertFalse(bot.deck_page_matches(frame, cards))
            self.assertFalse(bot.deck_page_matches(frame, cards))


class ChallengeTests(unittest.TestCase):
    def test_combined_same_plus_at_play_prompt(self):
        lines = [(363, 261, "- open"), (363, 309, "- same/plus"),
                 (363, 357, "- trade rule: one"), (366, 417, "(om play"), (443, 452, "quit")]
        runner = bot.TripleTriad()
        runner.screen = Mock(return_value=object())
        runner.tap = Mock()
        runner.menu = Mock(return_value=((423, 414), lines, " ".join(l[2] for l in lines)))
        state = dict(trade_rule="One", rules=dict(open=True, same=True, plus=True, unknown=False))
        runner.read = Mock(side_effect=[dict(state, rules=dict(state["rules"], plus=False)), state])
        with patch.object(bot, "panel_lines", return_value=[]), \
             patch.object(bot, "anchored_cursor", return_value=0), patch.object(bot.time, "sleep"):
            self.assertEqual(runner.challenge()[0], state)
        self.assertEqual(runner.read.call_count, 2)
        self.assertEqual([call.args[0] for call in runner.tap.call_args_list], [bot.CHALLENGE, bot.CONFIRM])

    def test_already_open_reluctant_npc_prompt(self):
        lines = [(54, 92, "i?m not really up for playing cards"),
                 (151, 140, "...| still want to play"), (150, 191, "forget it")]
        self.assertEqual(bot.challenge_choice((127, 150), lines), 0)
        self.assertEqual(bot.challenge_choice((127, 191), lines), 1)
        runner = bot.TripleTriad()
        frame = np.zeros((720, 960, 3), dtype=np.uint8)
        runner.screen = Mock(return_value=frame)
        runner.tap = Mock()
        runner.read = Mock(return_value=dict(trade_rule="One", rules={"unknown": False}))
        runner.menu = Mock(side_effect=[((127, 150), lines, "i still want to play cards"), ((127, 150), lines, "i still want to play cards"),
                                      ((50, 100), [(50, 100, "play")], "trade one play quit")])
        with patch.object(bot, "panel_lines", return_value=lines), \
             patch.object(bot, "cursor", return_value=(127, 150)), \
             patch.object(bot, "anchored_cursor", return_value=0), patch.object(bot.time, "sleep"):
            runner.challenge()
        self.assertEqual([c.args[0] for c in runner.tap.call_args_list], [bot.CONFIRM, bot.CONFIRM])

    def test_repeat_challenge_stops_at_opening_panel(self):
        runner = bot.TripleTriad()
        field = np.zeros((720, 960, 3), np.uint8)
        opening = field.copy()
        opening[10:90, 10:250] = 90
        runner.screen = Mock(side_effect=[field, field, opening, field])
        runner.tap = Mock()
        blank = (None, [], "")
        yes = ((50, 100), [(50, 100, "anything"), (50, 140, "another option")], "play cards yes no")
        rules = ((50, 100), [(50, 100, "play")], "trade one play quit")
        runner.menu = Mock(side_effect=[blank, blank, blank, yes, yes, rules])
        runner.read = Mock(return_value=dict(trade_rule="One", rules={"unknown": False}))
        with patch.object(bot, "anchored_cursor", return_value=0), patch.object(bot.time, "sleep"):
            runner.challenge()
        self.assertEqual([c.args[0] for c in runner.tap.call_args_list],
                         [bot.CHALLENGE, bot.CHALLENGE, bot.CONFIRM, bot.CONFIRM])

    def run_pages(self, pages):
        runner = bot.TripleTriad()
        runner.screen = Mock(return_value=object())
        runner.tap = Mock()
        runner.read = Mock(return_value=dict(trade_rule="Diff", rules={"unknown": False}))
        rules = ((50, 100), [(50, 100, "play")], "trade diff play quit")
        runner.menu = Mock(side_effect=[p for p in pages for _ in range(2)] + [rules])
        with patch.object(bot, "panel_lines", return_value=[]), \
             patch.object(bot, "anchored_cursor", return_value=0), patch.object(bot.time, "sleep"):
            runner.challenge()
        return [call.args[0] for call in runner.tap.call_args_list]

    def test_two_pages_and_missed_first_confirm(self):
        intro = (None, [], "general caraway welcome back")
        invite = ((50, 100), [(50, 100, "anything"), (50, 140, "another option")], "want to play cards yes no")
        for pages in ([invite], [intro, invite], [intro, intro, invite]):
            self.assertEqual(self.run_pages(pages), [bot.CHALLENGE] + [bot.CONFIRM] * (len(pages) + 1))

    def test_ignore_negative_and_missing_cursor(self):
        lines = [(50, 100, "yes"), (50, 140, "no")]
        pages = [(point, lines, "play cards yes no") for point in (None, (50, 140))]
        self.assertEqual(self.run_pages(pages), [bot.CHALLENGE, bot.Key.up, bot.CONFIRM])

    def test_refuse_rule_mixing(self):
        with self.assertRaisesRegex(RuntimeError, "Rule mixing"):
            self.run_pages([(None, [], "mix rules and play cards")])

    def test_caraway_live_ocr(self):
        intro = "you seen to reem rules unfamiliar to this region. letâ€™s play a game with balambâ€™s rules and ours."
        self.assertTrue(bot.mixing_offer(intro))
        lines = [(69, 144, "some cards together?"), (63, 201, "om yes"), (150, 236, "ne)")]
        self.assertEqual(bot.challenge_choice((127, 198), lines), 0)
        self.assertIsNone(bot.challenge_choice((127, 235), lines))


class NoticeTests(unittest.TestCase):
    def test_extra_ocr_punctuation(self):
        self.assertTrue(bot.reward_notice("Death Claw card) acquired |"))
        self.assertTrue(bot.reward_notice("Ifrit card lost"))
        self.assertIsNone(bot.reward_notice("Select 2 card(s) you want"))


class PlusRegressionTests(unittest.TestCase):
    def test_quistis_friendly_plus_does_not_flip_funguar(self):
        rules = dict(plus=True, same=True, same_wall=False, elemental=False)
        board = [(1,0,0), (2,1,0), (108,1,0), (10,0,0), None, (105,1,0), None, None, None]
        quistis = simulate(board, 4, 103, 1, rules, [0]*9)
        self.assertEqual(quistis[3], (10,1,0))
        self.assertEqual(quistis[0], (1,0,0))
        reply = simulate(quistis, 6, 7, 0, rules, [0]*9)
        self.assertEqual(reply, [(1,0,0), (2,1,0), (108,1,0), (10,0,0), (103,1,0),
                                 (105,1,0), (7,0,0), None, None])

    def test_caraway_odin_same_on_friendly_cards(self):
        board = [(0,0,0), (10,1,0), (108,1,0), (103,1,0), (89,1,0),
                 (1,0,0), (105,1,0), None, (4,0,0)]
        rules = dict(same=True, same_wall=False, plus=False, elemental=False)
        final = simulate(board, 7, 91, 1, rules, [0]*9)
        self.assertEqual(final[5], (1,1,0))
        self.assertEqual(sum(c[1] for c in final), 8)
        self.assertEqual(simulate(board, 7, 91, 1, dict(rules, same=False), [0]*9)[5], (1,0,0))

    def test_result_recovers_after_late_funguar_flip(self):
        def state(blue):
            cells = [dict(card_id=i, hand_slot=i, occupied=True, modifier=0,
                          board_element_id=0, owner_id=int(i > 0 and (i != 5 or blue))) for i in range(9)]
            return dict(rules_mask=19, trade_id=1, board=[cells[i:i+3] for i in (0,3,6)])
        old, new = state(False), state(True)
        runner = bot.TripleTriad()
        runner.screen = Mock()
        runner.read = Mock(return_value=new)
        runner.tap = Mock()
        with patch.object(bot, "trade_layout", side_effect=[False, False, True]), \
             patch.object(bot, "reward_cursor", return_value=None), \
             patch.object(bot, "anchored_cursor", return_value=None), patch.object(bot.time, "sleep"):
            self.assertEqual(runner.advance_result(old, score=7), 8)
        runner.tap.assert_called_once_with(bot.CONFIRM)
        new["board"][0][0]["card_id"] = 90
        self.assertIsNone(bot.late_flip_score(old, new, 7))

    def test_quistis_combo_reaches_zell_through_trauma(self):
        rules = dict(plus=True, same=False, same_wall=False, elemental=False)
        board = [(108, 0, 0), None, None, (2, 0, 0), (62, 0, 0),
                 (105, 0, 0), (91, 0, 0), None, (38, 1, 0)]
        quistis = simulate(board, 7, 103, 1, rules, [0]*9)
        actual = simulate(quistis, 1, 19, 0, rules, [0]*9)
        self.assertEqual(actual, [(108, 0, 0), (19, 0, 0), None,
                                  (2, 1, 0), (62, 0, 0), (105, 1, 0),
                                  (91, 1, 0), (103, 1, 0), (38, 1, 0)])


class HandVerificationTests(unittest.TestCase):
    def test_after_zell_visible_glove_merged_with_card(self):
        runner = bot.TripleTriad()
        frame = np.zeros((720, 960, 3), dtype=np.uint8)

        def glove(row, merged=False):
            x, y = bot.HAND_ANCHORS[row]
            frame[y-10:y+20, x-54:x-31] = 255
            frame[y-8:y+2, x-31:x] = 255
            if merged:
                frame[y-8:y+2, x:x+30] = 255

        glove(1)
        self.assertEqual(runner.locate_cursor(frame, bot.HAND_ANCHORS), 1)
        frame.fill(0)
        self.assertIsNone(runner.locate_cursor(frame, bot.HAND_ANCHORS))
        glove(3, merged=True)
        self.assertIsNone(bot.anchored_cursor(frame, bot.HAND_ANCHORS))
        self.assertEqual(runner.locate_cursor(frame, bot.HAND_ANCHORS), 3)
        runner.screen = Mock(return_value=frame)
        runner.guard = Mock()
        runner.tap = Mock()
        runner.move_cursor(bot.HAND_ANCHORS, 3, 1)
        runner.tap.assert_not_called()
        glove(4, merged=True)
        self.assertIsNone(runner.locate_cursor(frame, bot.HAND_ANCHORS))

    def exercise_ifrit(self, live, label="ici"):
        runner = bot.TripleTriad()
        runner.pid = 1
        runner.tap = Mock()
        runner.move_cursor = Mock()
        runner.screen = Mock(return_value=np.zeros((720, 960, 3), dtype=np.uint8))
        runner.poll = Mock(side_effect=[0, 0])
        entry = dict(slot=9, card_id=84, name="Ifrit", played=False, row=3)
        state = dict(player_hand=[entry], rules_mask=0, trade_id=2,
                     rules=dict(plus=True, same=False, elemental=False, same_wall=False),
                     board=[[dict(occupied=False, hand_slot=None, card_id=None, owner_id=None,
                                  modifier=0, board_element_id=0)]*3]*3)
        runner.read = Mock(return_value=state)
        with patch.object(bot, "choose_move", return_value=(entry, 0)), \
             patch.object(bot, "read_rematch_hand", return_value=live), \
             patch.object(bot, "anchored_cursor", return_value=3), \
             patch.object(bot.pytesseract, "image_to_string", return_value=label), \
             patch.object(bot.time, "sleep"):
            return runner.play(state, True)

    def test_ifrit_misread_recovers_only_with_matching_live_hand(self):
        hand = [dict(slot=9, card_id=84, name="Ifrit", played=False, row=3)]
        self.assertEqual(self.exercise_ifrit(hand)[0], (84, 1, 0))
        with self.assertRaisesRegex(RuntimeError, "Cannot verify hand selection"):
            self.exercise_ifrit([])
        with self.assertRaisesRegex(RuntimeError, "Cannot verify hand selection"):
            self.exercise_ifrit(hand, "Odin")

    def test_bomb_in_display_row_three(self):
        entry = dict(slot=2, card_id=36)
        self.assertTrue(verified_hand_row([dict(entry, row=3)], entry, 3))

    def test_ambiguous_stale_or_wrong_hand(self):
        entry = dict(slot=2, card_id=36)
        card = dict(entry, row=3)
        for live in ([], [dict(card, row=1)], [dict(card, slot=7)],
                     [dict(card, card_id=0)], [card, dict(card, slot=5)]):
            with self.subTest(live=live):
                self.assertFalse(verified_hand_row(live, entry, 3))
