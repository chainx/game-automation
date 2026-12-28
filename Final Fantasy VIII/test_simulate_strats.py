import unittest
from unittest.mock import patch

from simulate_strats import simulate_strats
from strategy import diff_prize, objective_for


class SimulationTests(unittest.TestCase):
    def test_default_and_capped_payout(self):
        self.assertEqual(objective_for("Diff"), "diff")
        for trade in ("Direct", "All", "One"):
            self.assertEqual(objective_for(trade), "win")
        self.assertEqual([diff_prize(i) for i in range(4, 11)], [0, 0, 2, 4, 5, 5, 5])

    def test_custom_deals_are_reproducible(self):
        args = dict(hand=["Seifer", "Zell", "Quistis", "Odin", "Diablos"],
                    opponent="Test", pdf={i: i+1 for i in range(6)}, games=2, seed=17)
        result = simulate_strats("auto", **args)
        self.assertEqual(result, simulate_strats("diff", **args))
        self.assertEqual(set(result), set(range(11)))
        self.assertAlmostEqual(sum(result.values()), 1)

    def test_final_score_includes_spare(self):
        def first_free(state, distribution):
            self.assertNotIn("opponent_hand", state)
            hand = state["player_hand"]
            cells = [c for row in state["board"] for c in row]
            return next(c for c in hand if not c["played"]), next(
                i for i, c in enumerate(cells) if not c["occupied"])

        # Equal ranks and no special rules mean no flips. Both starters must draw.
        with patch("strategy.CARDS", [(1, 1, 1, 1, 0)] * 110):
            result = simulate_strats(first_free, [108, 105, 103, 91, 89], "Test",
                                     pdf={i: 1 for i in range(5)}, games=10, plus=False)
        self.assertEqual(result[5], 1)
