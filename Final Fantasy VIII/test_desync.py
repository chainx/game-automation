import unittest
from unittest.mock import Mock, patch
import numpy as np
import automation as bot
from observations import opening_hands

from automation import verified_hand_row
from strategy import simulate


class NoticeTests(unittest.TestCase):
    def test_extra_ocr_punctuation(self):
        self.assertTrue(bot.reward_notice("Death Claw card) acquired |"))
        self.assertTrue(bot.reward_notice("Ifrit card lost"))
        self.assertIsNone(bot.reward_notice("Select 2 card(s) you want"))


class PlusRegressionTests(unittest.TestCase):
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

    def test_reclaimed_copy_excluded_from_offered_hand(self):
        events = [dict(event="rules"), dict(event="complete", lost=["Bomb"], gained=[]),
                  dict(event="rules"), dict(event="rewards", offered=["Bomb","Bomb","Grat","Imp","Blitz"]),
                  dict(event="complete", reclaimed=["Bomb"], gained=[], lost=[])]
        self.assertEqual(list(opening_hands(events)), [dict(Bomb=1, Grat=1, Imp=1, Blitz=1)])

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
