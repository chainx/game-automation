import json
import unittest
from zipfile import ZipFile
from xml.etree import ElementTree
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from observations import update_profile
from prob_excel import read_profile
from strategy import profile_path


class ProfileTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        directory = patch("opponents.DIRECTORY", self.root)
        directory.start()
        self.addCleanup(directory.stop)
        self.mapping = self.root / "opponents.json"
        self.log = self.root / "session.jsonl"
        events = [dict(event="rules", opponent="40", parameters=dict(
                      level_mask=43, deck_id=40, strategy=2, search=2, rare_chance=0)),
                  dict(event="rewards", offered=["Bomb", "Grat", "Imp", "Blitz", "Gayla"]),
                  dict(event="complete", gained=["Bomb"], lost=[], outcome="Won")]
        self.log.write_text("".join(json.dumps(dict(e, match=123, time="today")) + "\n"
                                    for e in events))

    def test_parameters_and_custom_error_bars_survive_save(self):
        update_profile(self.log, "40")
        self.log.write_text("")
        update_profile(self.log, "40")
        path = profile_path("40")
        params = {}
        self.assertEqual(read_profile(path, params)[3], 43)
        self.assertEqual(params, dict(deck_id=40, strategy=2, search=2, rare_chance=0))
        with ZipFile(path) as book:
            for i in range(1, 12):
                chart = ElementTree.fromstring(book.read(f"xl/charts/chart{i}.xml"))
                bars = chart.find(".//{*}errBars")
                self.assertEqual(bars[0].get("val"), "y" if i == 1 else "x")
                self.assertEqual(bars[2].get("val"), "cust")
                self.assertTrue(bars[4].tag.endswith("}plus"))
                self.assertIn("$G$", bars[4].find(".//{*}f").text)
                self.assertIn("$F$", bars[5].find(".//{*}f").text)

    def test_name_changes_only_on_save(self):
        self.assertEqual(update_profile(self.log, "40"), 1)
        old = profile_path("40")
        history = read_profile(old)
        self.assertEqual(len(history[0]), 5)
        for name in ("Zell", "Zell Dincht", "Zell Dincht"):
            self.mapping.write_text(json.dumps({"40": name}))
            self.assertEqual(profile_path(name), old)
            self.assertEqual(update_profile(self.log, "40"), 0)
            new = profile_path("40")
            self.assertEqual(new.name, name.lower().replace(" ", "_") + "_distribution.xlsx")
            self.assertEqual(read_profile(new), history)
            self.assertEqual(list(self.root.glob("*.xlsx")), [new])
            old = new

    def test_pending_and_conflicting_names(self):
        self.mapping.write_text('{"40":"Zell","50":"Library Entrance"}')
        update_profile(self.log, "40")
        old = profile_path("40")
        old.rename(old.with_suffix(".pending.xlsx"))
        self.mapping.write_text('{"40":"New Name","50":"Library Entrance"}')
        update_profile(self.log, "40")
        self.assertEqual(len(read_profile(profile_path("40"))[0]), 5)
        self.mapping.write_text('{"40":"New Name","50":"new_name"}')
        with self.assertRaises(ValueError):
            update_profile(self.log, "50")
