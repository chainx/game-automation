import unittest

from opponents import opponent_catalogue, opponent_key, opponent_names


class OpponentCatalogueTests(unittest.TestCase):
    def test_deck_names_round_trip(self):
        names = opponent_names()
        for deck, name in names.items():
            self.assertEqual(opponent_key(name, names), deck)

    def test_field_profiles_cover_recorded_matches(self):
        profiles = {key: entry["configurations"]
                    for key, entry in opponent_catalogue().items()}
        self.assertFalse(profiles.keys() - opponent_names().keys())
        for deck, strategy, search, mask, chance in (
                (1, 2, 4, 3, 10), (50, 4, 1, 29, 20), (54, 2, 5, 7, 50),
                (138, 3, 2, 51, 50), (160, 0, 0, 3, 60),
                (205, 0, 23, 59, 20), (229, 1, 1, 1, 0)):
            variants = {(p["strategy"], p["search"], p["level_mask"], p["rare_chance"])
                        for p in profiles[str(deck)]}
            self.assertIn((strategy, search, mask, chance), variants, deck)
        self.assertEqual({p["level_mask"] for p in profiles["138"]}, {23, 51})
