import unittest
from unittest.mock import patch

from simulate_strats import simulate_strats
from strategy import choose_move, diff_prize, objective_for
from board_reader import visible_opponent_cards


class SimulationTests(unittest.TestCase):
    def test_visible_slots_after_redistribution_and_capture(self):
        slots = [1, 2, 2, 4, 5, 105, 108, 103, 91, 89]
        state = dict(rules={"open": True},
                     board=[[dict(occupied=True, hand_slot=0, card_id=1, owner_id=1)]],
                     player_hand=[dict(slot=i, played=False, card_id=slots[i])
                                  for i in (3, 5, 6, 7, 8)])
        self.assertEqual(visible_opponent_cards(state, slots), [2, 2, 5, 89])
        slots[0] = 9
        self.assertIsNone(visible_opponent_cards(state, slots))
        slots[0] = 1
        state["rules"]["open"] = False
        self.assertIsNone(visible_opponent_cards(state, slots))

    def test_open_dispatch_and_closed_fallback(self):
        decisions = []
        def inspect(state, distribution):
            def log(event, **data):
                if event == "candidate_scores":
                    decisions.append(data)
            enemy = state["opponent_hand"]
            self.assertEqual(len(enemy), 10 - sum(c["occupied"] for row in state["board"] for c in row)
                             - sum(not c["played"] for c in state["player_hand"]))
            move = choose_move(state, log, distribution)
            self.assertEqual(decisions[-1]["model"], "open")
            self.assertEqual(decisions[-1]["objective"], "win")
            self.assertEqual(decisions[-1]["opponent_hand"], enemy)
            if len(decisions) == 1:
                for other in (dict(state, opponent_hand=[255]*len(enemy)),
                              dict(state, rules=dict(state["rules"], open=False))):
                    choose_move(other, log, distribution)
                    self.assertEqual(decisions[-1]["model"], "distribution")
            return move

        simulate_strats(inspect, [108, 105, 103, 91, 89], "Test", trade="One",
                        pdf={i: 1 for i in range(6)}, games=1, open_rule=True)
        self.assertGreaterEqual(len(decisions), 6)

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
