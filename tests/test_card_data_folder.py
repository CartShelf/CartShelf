"""Rename step 2 (2026-12-05): a handheld card's CartShelf folder, seen from the PC, is system/cartshelf once the handheld moved it
(its device scripts copy system/retroshelf in once, 83f185a, and keep the old one), else system/retroshelf. The Scrape Helper,
ROM Tools and the PC's card tools all go by profiles.card_data. Made-up cards only."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cartshelf.profiles import card_data  # noqa: E402
from romtools import checks  # noqa: E402
from scrapehelper import cards, picks, tidy  # noqa: E402


class CardDataTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.card = Path(tmp.name) / "card"
        (self.card / "roms").mkdir(parents=True)
        (self.card / "system").mkdir()
        self.new, self.old = self.card / "system" / "cartshelf", self.card / "system" / "retroshelf"

    def test_moved_card_new_folder(self):
        self.new.mkdir()
        self.old.mkdir()                                   # the handheld keeps the old one after copying
        self.assertEqual(card_data(self.card), self.new)

    def test_card_not_moved_yet_old_folder(self):
        self.old.mkdir()
        self.assertEqual(card_data(self.card), self.old)

    def test_new_card_new_folder(self):
        self.assertEqual(card_data(self.card), self.new)

    def test_the_helper_writes_where_the_card_reads(self):
        self.old.mkdir()
        card = cards.Card(self.card)
        self.assertEqual(card.data, self.old)
        pic = self.old / "altart" / "gba" / "Moss" / "a.png"
        self.assertEqual(picks.device_path(card, pic), "/userdata/system/retroshelf/altart/gba/Moss/a.png")
        self.new.mkdir()                                   # the handheld has moved it since
        card = cards.Card(self.card)
        self.assertEqual(card.data, self.new)
        pic = self.new / "altart" / "gba" / "Moss" / "a.png"
        self.assertEqual(picks.device_path(card, pic), "/userdata/system/cartshelf/altart/gba/Moss/a.png")

    def test_tidy_keeps_pictures_named_by_either_folder(self):
        self.new.mkdir()
        card = cards.Card(self.card)
        import json
        (self.new / "theme.json").write_text(json.dumps({"cart_games": {
            "gba:A.gba": {"label": "/userdata/system/retroshelf/altart/gba/A/old.png"},     # saved before the move
            "gba:B.gba": {"label": "/userdata/system/cartshelf/altart/gba/B/new.png"}}}), encoding="utf-8")
        keep = set()
        tidy._keep_more(card, keep)
        want = {os.path.normcase(os.path.abspath(self.new / "altart" / "gba" / "A" / "old.png")),
                os.path.normcase(os.path.abspath(self.new / "altart" / "gba" / "B" / "new.png"))}
        self.assertLessEqual(want, keep)

    def test_rom_tools_looks_in_the_cards_folder(self):
        scan = SimpleNamespace(base=str(self.card), roms=str(self.card / "roms"), games=lambda: [])
        res = checks.Result()
        checks._no_art(scan, res)
        self.assertTrue(any("system\\cartshelf" in n for n in res.notes))      # neither folder: says so
        self.old.mkdir()
        res = checks.Result()
        checks._no_art(scan, res)
        self.assertEqual(res.notes, [])                                       # a card not moved yet is fine too

    def test_pc_card_tools(self):
        text = (ROOT / "tools" / "scrape.py").read_text(encoding="utf-8")
        self.assertIn("card_data(args.card)", text)
        inst = (ROOT / "tools" / "install_to_card.py").read_text(encoding="utf-8")
        self.assertIn('data = card / "system" / "cartshelf"', inst)          # a CartShelf-named app's own folder


if __name__ == "__main__":
    unittest.main()
