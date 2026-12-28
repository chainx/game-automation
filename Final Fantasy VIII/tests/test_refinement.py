import unittest

from board_reader import decode_stock
from refinement import available_stock, reward_value


class RewardTests(unittest.TestCase):
    def setUp(self):
        self.cards = [0] * 110

    def test_live_layout_and_surplus_blades(self):
        raw = bytearray(0x879C - 0x80F8 + 396)
        raw[:2] = bytes([26, 100])
        raw[4 * 152:4 * 152 + 2] = bytes([26, 27])
        raw[-396:-394] = bytes([120, 53])
        self.assertEqual(decode_stock(raw), ({120: 53}, {26: 127}))
        stock = available_stock(*decode_stock(raw), self.cards)
        self.assertEqual(reward_value(13, 1, stock), 0)
        raw[1] = 101
        with self.assertRaises(ValueError):
            decode_stock(raw)

    def test_partial_shortage_and_next_pick(self):
        def score():
            stock = available_stock({}, {26: 295}, self.cards)
            return reward_value(13, self.cards[13], stock)
        self.assertEqual(score(), 5 * 5 + 8)
        self.cards[13] += 1
        self.assertEqual(score(), 0)

    def test_item_and_collection_priorities(self):
        stock = available_stock({5: 100}, {17: 300}, self.cards)
        self.assertEqual(reward_value(54, 1, stock), 0)
        self.assertGreater(reward_value(23, 1, stock), 0)
        self.assertGreater(reward_value(77, 0, stock), 1000)
        self.assertEqual(reward_value(77, 1, stock), -1)
        self.assertEqual(reward_value(13, 0), 108)

    def test_one_stone_has_one_use(self):
        _, spells = available_stock({110: 1}, {35: 300}, self.cards)
        self.assertEqual(spells.get("Cura", 0) + spells.get("Dispel", 0), 5)
