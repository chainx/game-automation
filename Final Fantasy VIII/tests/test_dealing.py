import unittest
from itertools import permutations

from prob_model import PUPU, deal, game_model, hand_probability, expected_worst
from simulate_strats import simulate_strats
from strategy import choose_move, load_distribution


class DealingTests(unittest.TestCase):
    def test_auto_never_needs_samples_for_known_levels(self):
        self.assertEqual(load_distribution("Zell")["mask"], 43)
        self.assertEqual(load_distribution("Nida")["mask"], 51)
        self.assertEqual(load_distribution("40", mask=31)["mask"], 31)
        self.assertEqual(load_distribution("unknown", mask=16)["mask"], 16)

    def test_level_five_and_duplicate_retries(self):
        pool = game_model(16)["weights"]
        self.assertEqual(set(pool), set(range(44, 55)) - {PUPU})
        for seed in range(100):
            cards, _ = deal(seed, 16)
            self.assertEqual(len(set(cards)), 5)
            self.assertTrue(set(cards) <= pool.keys())
        self.assertEqual(deal(42, 43), ([40, 39, 15, 9, 2], 0))

    def test_rare_rolls_and_five_card_cap(self):
        self.assertEqual(deal(42, 16, [78, 77], 100)[0], [77, 78, 50, 48, 53])
        probability = hand_probability(game_model(1)["weights"], range(77, 85), 100)
        self.assertAlmostEqual(probability(1 << 77), 1)
        self.assertEqual(probability(sum(1 << i for i in range(77, 83))), 0)
        self.assertAlmostEqual(sum(probability(1 << i) for i in range(110)), 5)

    def test_joint_rare_and_ordinary_against_exhaustive_deals(self):
        weights = {0: 1, 1: 2, 2: 1, 3: 2, 4: 3, 5: 3}
        probability = hand_probability(weights, [77, 78], 50)
        full = 16400 / 32768
        half = 8200 / 32768
        required = 1 << 2
        scores = {**weights, 77: -2, 78: -3}
        mass = value = 0
        for rares, p in [((), (1-full)**2), ((77,), full*(1-half)),
                         ((78,), (1-full)*full), ((77, 78), full*half)]:
            for cards in permutations(weights, 5-len(rares)):
                if 2 not in cards:
                    continue
                left = sum(weights.values())
                chance = p
                for card in cards:
                    chance *= weights[card] / left
                    left -= weights[card]
                mass += chance
                value += chance * min(scores[i] for i in cards + rares if i != 2)
        self.assertAlmostEqual(probability(required), mass)
        groups = [(v, 1 << i) for i, v in scores.items() if i != 2]
        self.assertAlmostEqual(expected_worst(probability, required, groups), value / mass)

    def test_captured_opponent_cards_stay_out_of_hidden_pool(self):
        sizes = []

        def inspect(state, distribution):
            def record(event, **data):
                if event == "candidate_scores":
                    sizes.append(data["enemy_cards_considered"])
            return choose_move(state, record, distribution)

        simulate_strats(inspect, [108, 105, 103, 91, 89], "unknown", mask=16, games=1)
        self.assertGreaterEqual(len(sizes), 4)
        self.assertEqual(sizes, list(range(sizes[0], sizes[0] - len(sizes), -1)))
