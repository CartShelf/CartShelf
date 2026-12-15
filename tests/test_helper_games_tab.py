"""CartShelf Helper's Games tab window (scrapehelper/ui_games.py, 2026-12-02): MADE-UP folders only."""
import os
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

from scrapehelper import romsync


def put(path: Path, data: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class GamesTab(unittest.TestCase):
    def setUp(self):
        from scrapehelper import cards, store, ui
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        env = mock.patch.dict(os.environ, {k: str(base / "home") for k in
                                           ("CARTSHELF_HELPER_HOME", "APPDATA", "LOCALAPPDATA", "ROMTOOLS_HOME")})
        for p in (env, mock.patch.object(cards, "pc_place", return_value=None),
                  mock.patch.object(cards, "find_cards", return_value=[])):
            p.start()
            self.addCleanup(p.stop)
        self.pc = base / "PC" / "roms"
        self.card = base / "Card"
        (self.card / "system").mkdir(parents=True)
        self.long = "A Very Long Made Up Adventure Title That Will Never Fit In Half A Window (Deluxe Edition).gba"
        put(self.pc / "gba" / "Comet Courier.gba", b"A" * 100)
        put(self.pc / "gba" / self.long, b"B" * 10)
        put(self.pc / "gba" / "Shared Game.gba", b"S" * 50)
        put(self.pc / "gba" / "Same Name.gba", b"N" * 30)
        put(self.pc / "gba" / "gba_bios.bin", b"Z" * 16)
        put(self.card / "roms" / "gba" / "Shared Game.gba", b"S" * 50)
        put(self.card / "roms" / "gba" / "Same Name.gba", b"M" * 31)
        put(self.card / "roms" / "snes" / "Lantern Lane.sfc", b"L" * 40)
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(str(e))
        self.addCleanup(self.root.destroy)
        self.root.overrideredirect(True)
        self.root.attributes("-alpha", 0.0)
        self.w = ui.Window(self.root, store.Settings())
        self.root.update()
        self.page = self.w.games_page
        self.w.place = lambda: cards.Card(self.card, "Made-up card", kind="card")

    def fill(self):
        self.page.card_root = self.card
        self.page._fill(romsync.compare([self.pc], self.card), "")
        self.root.update()

    def texts(self, side, parent=""):
        t = self.page.side[side]["tree"]
        return [t.item(i, "text") for i in t.get_children(parent)]

    def test_tab_switch_and_no_card(self):
        self.w.place = lambda: None
        self.w.show_tab("games")
        self.root.update()
        self.assertTrue(self.page.frame.winfo_manager())
        self.assertEqual((self.w.steps_f.winfo_manager(), self.w.saves_page.frame.winfo_manager()), ("", ""))
        self.assertIn("SD card", self.page.done_l.cget("text"))
        self.w.show_tab("saves")
        self.root.update()
        self.assertEqual(self.page.frame.winfo_manager(), "")
        self.w.show_tab("art")
        self.root.update()
        self.assertTrue(self.w.steps_f.winfo_manager())

    def test_two_columns_rows(self):
        self.fill()
        self.assertEqual(self.texts("pc"), ["Game Boy Advance  ·  2 new"])
        self.assertEqual(self.texts("sd"), ["Game Boy Advance  ·  nothing to copy",           # its "on both" row only
                                            "Super Nintendo  ·  1 only on the SD"])
        t = self.page.side["pc"]["tree"]
        gba = t.get_children("")[0]
        kids = self.texts("pc", gba)
        self.assertIn("Comet Courier.gba", kids)
        self.assertIn("✓  1 already on both", kids)
        self.assertIn("Same Name.gba", kids)
        self.assertIn("gba_bios.bin", kids)
        cut = next(k for k in kids if k.endswith("…"))                 # the long name, cut to fit
        row = next(i for i in t.get_children(gba) if t.item(i, "text") == cut)
        self.assertEqual(self.page.full[row], self.long)               # ...and whole on hover
        bios = next(i for i in t.get_children(gba) if t.item(i, "text") == "gba_bios.bin")
        self.assertEqual(t.item(bios, "values")[1], "never copied")
        self.assertIn("fits", self.page.side["pc"]["sub"].cget("text"))

    def test_copy_runs_and_says_what_happened(self):
        self.fill()                 # (not show_tab: its own first look would land after the copy and clear the done line)
        con = romsync.compare([self.pc], self.card).consoles
        gba = next(c for c in con if c.system == "gba")
        self.page.start(gba.only_pc, "sd")
        end = time.monotonic() + 20
        while self.page.runner is not None and time.monotonic() < end:
            self.root.update()
            time.sleep(0.05)
        # after a copy the tab looks at both sides again in the background: wait for it, so no file is still open
        # when the made-up folders are removed (Windows refuses to delete an open file)
        while self.page.side["pc"]["sub"].cget("text") == "Looking again..." and time.monotonic() < end:
            self.root.update()
            time.sleep(0.05)
        self.assertTrue((self.card / "roms" / "gba" / "Comet Courier.gba").is_file())
        self.assertTrue((self.card / "roms" / "gba" / self.long).is_file())
        self.assertTrue((self.pc / "gba" / "Comet Courier.gba").is_file())              # copy only
        self.assertEqual((self.card / "roms" / "gba" / "Same Name.gba").read_bytes(), b"M" * 31)   # not written over
        self.assertIn("copied 2 files", self.page.done_l.cget("text"))
        self.assertIn("nothing written over, nothing deleted", self.page.done_l.cget("text"))

    def test_a_game_rows_button_copies_just_that_game(self):
        self.fill()
        t = self.page.side["pc"]["tree"]
        gba = t.get_children("")[0]
        row = next(i for i in t.get_children(gba) if t.item(i, "text") == "Comet Courier.gba")
        started = []
        self.page.start = lambda games, to: started.append(([g.name for g in games], to))
        with mock.patch.object(t, "identify_column", return_value="#2"), \
                mock.patch.object(t, "identify_row", return_value=row):
            self.page.click("pc", mock.Mock(x=1, y=1))
        self.assertEqual(started, [(["Comet Courier.gba"], "sd")])


if __name__ == "__main__":
    unittest.main()
