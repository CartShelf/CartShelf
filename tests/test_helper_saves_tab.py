"""CartShelf Helper's "Saves & achievements" tab (2026-12-01): gamedata.py on a made-up SD card and made-up Steam files,
and the window's tab switch. Never the owner's real saves or Steam files."""
import datetime
import json
import os
import struct
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import port_achievements as pa
from scrapehelper import gamedata, saves

from test_helper_achievements import ACCOUNT, APP, PCT, fake_get, jpeg, kv, make_steam


class TabData(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.steam = base / "Steam"
        stats = make_steam(self.steam)                                   # Buckshot-like app APP: 3 achievements, 2 earned
        (stats / "UserGameStatsSchema_2868840.bin").write_bytes(kv({"2868840": {
            "stats": {"1": {"type": "INT", "name": "x"}}, "gamename": "Slay the Spire 2"}}))
        (stats / "UserGameStatsSchema_42.bin").write_bytes(kv({"42": {"stats": {}, "gamename": "Cave"}}))
        (stats / "UserGameStatsSchema_43.bin").write_bytes(kv({"43": {"stats": {}, "gamename": "The Cave"}}))
        self.card = base / "Card"
        ports = self.card / "roms" / "ports"
        for folder in ("buckshot", "sts2"):
            (ports / folder).mkdir(parents=True)
        for folder, attr in (("unknown", {"title": "Not Mine", "store": [{"gameurl": "https://store.steampowered.com/app/999/x/"}]}),
                             ("cave", {"title": "Cave (PC)"})):
            (ports / folder).mkdir()
            (ports / folder / "port.json").write_text(json.dumps({"items": [folder + ".sh", folder + "/"], "attr": attr}),
                                                      encoding="utf-8")
        self.appdata = base / "AppData"
        pc = self.appdata / "SlayTheSpire2" / "steam" / ACCOUNT
        pc.mkdir(parents=True)
        (pc / "profile.save").write_text("pc", encoding="utf-8")
        self.get = fake_get({"GetGlobalAchievementPercentagesForApp": (200, PCT), "/" + "a" * 40: (200, jpeg()),
                             "/" + "c" * 40: (200, jpeg())})

    def rows(self):
        with mock.patch.object(gamedata, "steam_games", wraps=gamedata.steam_games):
            return {r.script: r for r in gamedata.collect(self.card, self.steam, self.appdata,
                                                            now=datetime.date(2026, 12, 1))}

    def test_rows_only_for_this_pcs_steam_games(self):
        rows = self.rows()
        self.assertEqual(sorted(rows), ["Buckshot Roulette.sh", "Slay the Spire 2.sh", "cave.sh"])   # 999 isn't the user's
        b = rows["Buckshot Roulette.sh"]
        self.assertEqual((b.appid, b.how, b.total, b.steam_earned, b.can_save), (APP, "known", 3, 2, False))
        self.assertEqual(gamedata.save_words(b), ("Saves: not supported for this game yet", False))
        self.assertIn("2 of 3 earned on Steam", gamedata.achievement_words(b))
        s = rows["Slay the Spire 2.sh"]
        self.assertTrue(s.can_save and s.pc_save > 0)
        self.assertIn("keeps its own list", gamedata.achievement_words(s))
        c = rows["cave.sh"]
        self.assertEqual((c.appid, c.how, sorted(a for a, _ in c.candidates)), (None, "likely", [42, 43]))

    def test_pick_saves_the_choice_in_the_ports_file(self):
        c = self.rows()["cave.sh"]
        gamedata.pick(c, 43, self.card, self.steam, self.appdata)
        self.assertEqual(pa.load(c.folder / pa.FILE)["steam_appid"], 43)
        self.assertEqual(self.rows()["cave.sh"].how, "saved")

    def test_copy_achievements_then_undo_removes_the_new_file(self):
        b = self.rows()["Buckshot Roulette.sh"]
        res = gamedata.copy(b, self.card, self.steam, True, True, get=self.get, appdata=self.appdata,
                            now=datetime.datetime(2026, 12, 1, 14, 2))
        self.assertEqual((res["when"], res["saved"], res["import"]["steam_earned"]), ("14:02", False, 2))
        self.assertTrue((b.folder / pa.FILE).is_file())
        gamedata.undo(b, self.card, res)
        self.assertFalse((b.folder / pa.FILE).exists())

    def test_undo_puts_an_older_file_back_exactly(self):
        b = self.rows()["Buckshot Roulette.sh"]
        old = dict(pa.empty(), earned={"ach9": {"t": 5, "where": "sp"}})
        pa.save(b.folder / pa.FILE, old)
        before = (b.folder / pa.FILE).read_bytes()
        res = gamedata.copy(b, self.card, self.steam, False, True, get=self.get)
        self.assertNotEqual((b.folder / pa.FILE).read_bytes(), before)
        gamedata.undo(b, self.card, res)
        self.assertEqual((b.folder / pa.FILE).read_bytes(), before)

    def test_copy_save_backs_up_and_undo_restores(self):
        s = self.rows()["Slay the Spire 2.sh"]
        dst = saves.card_save(2868840, self.card)
        dst.mkdir(parents=True)
        (dst / "profile.save").write_text("sp", encoding="utf-8")
        res = gamedata.copy(s, self.card, self.steam, True, True, appdata=self.appdata)
        self.assertTrue(res["saved"])
        self.assertIsNone(res["import"])                       # StS2: nothing on Steam to import
        self.assertEqual((dst / "profile.save").read_text(encoding="utf-8"), "pc")
        gamedata.undo(s, self.card, res)
        self.assertEqual((dst / "profile.save").read_text(encoding="utf-8"), "sp")

    def test_newer_card_save_is_amber(self):
        r = gamedata.Row("x.sh", Path("."), "X", 1, "known", can_save=True, pc_save=1_700_000_000,
                         card_save=1_700_100_000, card_newer=True)
        words, amber = gamedata.save_words(r)
        self.assertTrue(amber)
        self.assertIn("SP save is newer", words)

    def test_rarity_refresh_offered_after_90_days(self):
        b = self.rows()["Buckshot Roulette.sh"]
        pa.save(b.folder / pa.FILE, dict(pa.empty(), pct={"ach1": 5.0}, pct_date="2026-08-01"))
        self.assertTrue(self.rows()["Buckshot Roulette.sh"].rarity_old)
        pa.save(b.folder / pa.FILE, dict(pa.empty(), pct={"ach1": 5.0}, pct_date="2026-11-20"))
        self.assertFalse(self.rows()["Buckshot Roulette.sh"].rarity_old)

    def test_nothing_is_written_by_looking(self):
        before = sorted(p for p in self.card.rglob("*"))
        self.rows()
        self.assertEqual(sorted(p for p in self.card.rglob("*")), before)


class TabWindow(unittest.TestCase):
    def test_switching_tabs_hides_and_brings_back_the_art_steps(self):
        from scrapehelper import cards, store, ui
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {k: tmp.name for k in ("CARTSHELF_HELPER_HOME", "APPDATA", "LOCALAPPDATA")})
        for p in (env, mock.patch.object(cards, "pc_place", return_value=None),
                  mock.patch.object(cards, "find_cards", return_value=[])):
            p.start()
            self.addCleanup(p.stop)
        try:
            root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(str(e))
        self.addCleanup(root.destroy)
        root.overrideredirect(True)
        root.attributes("-alpha", 0.0)
        w = ui.Window(root, store.Settings())
        root.update()
        self.assertEqual(root.title(), "CartShelf Helper")
        self.assertTrue(w.steps_f.winfo_manager() and w.body.winfo_manager())
        w.show_tab("saves")
        root.update()
        self.assertEqual((w.steps_f.winfo_manager(), w.body.winfo_manager()), ("", ""))
        self.assertTrue(w.saves_page.frame.winfo_manager())
        self.assertIn("SD card", w.saves_page.status_l.cget("text"))        # no card: it says what to do
        w.show(3)                                                            # a background step change...
        root.update()
        self.assertEqual(w.tab, "saves")                                     # ...never pulls the user away
        w.show_tab("art")
        root.update()
        self.assertTrue(w.steps_f.winfo_manager() and w.body.winfo_manager() and w.foot_f.winfo_manager())
        self.assertEqual(w.saves_page.frame.winfo_manager(), "")
        names = [c for c in root.pack_slaves()]
        self.assertLess(names.index(w.tabs_f), names.index(w.steps_f))


if __name__ == "__main__":
    unittest.main()
