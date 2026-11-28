"""Delete art not in use as a list (owner, 2026-11-28: "Clips too"; scrapehelper/tidy.py + ui_extra.TidyPage). Nothing is
ever really deleted or sent to the real Recycle Bin here: both are mocked, and every file lives in a temp folder."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_helper_choose import HAVE_TK, NoNetwork, png  # noqa: E402
from scrapehelper import covers, tidy, trailers  # noqa: E402
from scrapehelper.clips import Clips  # noqa: E402
from scrapehelper.picks import HANDHELD_DATA, LEDGER  # noqa: E402


class Base(NoNetwork):
    def setUp(self):
        super().setUp()
        self.rom("gba", "Tin Parade.gba")
        self.rom("gba", "Moss Keeper.gba")
        self.d = self.card.data
        self.no_bin = mock.patch.object(tidy, "to_recycle_bin", side_effect=AssertionError("the real Recycle Bin"))
        self.no_bin.start()
        self.addCleanup(self.no_bin.stop)

    def put(self, rel, data=None, record=True):
        p = self.d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if data is not None else png())
        if record:
            m = tidy.Manifest(self.card)
            m.add(p, rel.split("/")[0])
            m.save()
        return p

    def clip(self, rel, made=True, n=3000):
        p = self.d / "videos" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"\0" * n)
        if made:
            c = Clips(self.d / "videos")
            c.add(rel)
            c.save()
        return p

    def games(self):
        return covers.games_for(self.card, ["gba", "ports"])

    def items(self):
        return tidy.unused_items(self.card, tidy.load_theme(self.card), self.games())


class KeepTests(Base):
    def test_a_current_pick_stays_also_one_waiting_for_theme_json(self):
        self.put("boxart/gba/Tin Parade.png", record=False)       # what its cart draws (else an alt art would be)
        pick = self.put("altart/gba/Tin Parade/helper-sgdb-1.png")
        old = self.put("altart/gba/Tin Parade/helper-sgdb-0.png")                   # undone earlier, left behind
        (self.d / LEDGER).write_text(json.dumps({"gba:Tin Parade.gba": {"file": "altart/gba/Tin Parade/helper-sgdb-1.png",
                                                                         "pending": True}}), encoding="utf-8")
        got = {i.path for i in self.items()}
        self.assertNotIn(pick, got)
        self.assertIn(old, got)
        self.assertEqual(next(i for i in self.items() if i.path == old).what, "Your pick")

    def test_a_card_choice_named_by_the_handhelds_path_stays(self):
        alt = self.put("altart/gba/Moss Keeper/helper-x.png")
        (self.d / "theme.json").write_text(json.dumps({"cart_games": {"gba:Moss Keeper.gba": {
            "label": f"{HANDHELD_DATA}/altart/gba/Moss Keeper/helper-x.png"}}}), encoding="utf-8")
        self.assertNotIn(alt, {i.path for i in self.items()})

    def test_files_the_helper_didnt_list_are_never_offered(self):
        mine = self.put("boxart/gba/Old Game.png", record=False)
        self.clip("gba/Old Game.mp4", made=False)
        self.assertEqual(self.items(), [])
        self.assertTrue(mine.exists())


class ClipTests(Base):
    def test_only_the_helpers_clips_of_games_that_are_gone(self):
        gone = self.clip("gba/Old Game.mp4")
        here = self.clip("gba/Tin Parade.mp4")
        changed = self.clip("gba/Gone Too.mp4")
        changed.write_bytes(b"\1" * 5000)                                          # the user's clip over ours now
        got = [i for i in self.items() if i.clip]
        self.assertEqual([i.path for i in got], [gone])
        self.assertNotIn(here, [i.path for i in got])
        self.assertEqual(got[0].what, "Clip")

    def test_a_shelf_without_games_here_keeps_its_clips(self):
        self.clip("snes/Quiet Comet.mp4")                                         # no snes folder found: says nothing
        self.assertEqual([i for i in self.items() if i.clip], [])

    def test_deleting_a_trailer_drops_its_records(self):
        gone = self.clip("gba/Old Game.mp4")
        trailers._save(self.d / "videos" / trailers.RECORD, {"gba/Old Game.mp4": {"steam_app": 1}})
        covers.save_record(self.d / "videos", {"gba/Old Game.mp4": {"grid": 2}})
        item = next(i for i in self.items() if i.clip)
        self.assertEqual(item.what, "Steam trailer")
        with mock.patch.object(tidy, "recycle_bin_here", return_value=False):
            self.assertEqual(tidy.delete(self.card, [item], for_good=True)[2], "deleted")
        self.assertFalse(gone.exists())
        self.assertNotIn("gba/Old Game.mp4", Clips(self.d / "videos").made)
        self.assertEqual(json.loads((self.d / "videos" / trailers.RECORD).read_text(encoding="utf-8")), {})
        self.assertNotIn("gba/Old Game.mp4", covers.load_record(self.d / "videos"))


class DeleteTests(Base):
    def setUp(self):
        super().setUp()
        self.old = self.put("boxart/gba/Old Game.png")

    def test_the_recycle_bin_when_windows_has_one(self):
        items = self.items()
        with mock.patch.object(tidy, "recycle_bin_here", return_value=True), \
                mock.patch.object(tidy, "to_recycle_bin", side_effect=lambda ps: [p.unlink() for p in ps] or True) as rb:
            n, b, where = tidy.delete(self.card, items)
        self.assertEqual((n, where), (1, "recycle bin"))
        rb.assert_called_once()
        self.assertNotIn("boxart/gba/Old Game.png", tidy.Manifest(self.card).entries)

    def test_a_failed_recycle_bin_never_deletes_for_good(self):
        with mock.patch.object(tidy, "recycle_bin_here", return_value=True), \
                mock.patch.object(tidy, "to_recycle_bin", return_value=False):
            self.assertEqual(tidy.delete(self.card, self.items(), for_good=True), (0, 0, "failed"))
        self.assertTrue(self.old.exists())

    def test_no_recycle_bin_needs_the_users_yes(self):
        with mock.patch.object(tidy, "recycle_bin_here", return_value=False):
            self.assertEqual(tidy.delete(self.card, self.items()), (0, 0, "ask"))
            self.assertTrue(self.old.exists())
            self.assertEqual(tidy.delete(self.card, self.items(), for_good=True)[:1], (1,))
        self.assertFalse(self.old.exists())

    def test_a_file_not_offered_is_never_touched_whatever_is_passed(self):
        mine = self.put("boxart/gba/Mine.png", record=False)
        rom = self.card.roms / "gba" / "Tin Parade.gba"
        with mock.patch.object(tidy, "recycle_bin_here", return_value=False):
            n, _, _ = tidy.delete(self.card, [(mine, 1), (rom, 1), tidy.Item(mine, 1, "gba", "Mine", "Box art")],
                                  for_good=True)
        self.assertEqual(n, 0)
        self.assertTrue(mine.exists() and rom.exists())

    def test_no_recycle_bin_on_a_card_or_a_share(self):
        if sys.platform != "win32":
            self.skipTest("Windows only")
        self.assertTrue(tidy.recycle_bin_here(os.environ.get("SystemRoot", "C:\\Windows")))
        self.assertFalse(tidy.recycle_bin_here(r"\\localhost\c$\Windows"))


@unittest.skipUnless(HAVE_TK, "no display")
class PageTests(Base):
    def window(self):
        import tkinter as tk
        from scrapehelper import cards, store, ui
        for p in (mock.patch.object(cards, "pc_place", return_value=None),
                  mock.patch.object(cards, "find_cards", return_value=[])):
            p.start()
            self.addCleanup(p.stop)
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(lambda: (root.update(), root.destroy()))
        w = ui.Window(root, store.Settings())
        w.set_cards([self.card], str(self.card.root))
        root.update()
        return root, w

    def open(self):
        import time
        root, w = self.window()
        w.show(4)
        w.tidy_up()
        for _ in range(300):
            root.update()
            w.poll()
            if w.tidy_page.items or "Nothing" in str(w.tidy_page.list.item(w.tidy_page.list.get_children()[0])["values"]):
                break
            time.sleep(0.01)
        return root, w, w.tidy_page

    def test_the_list_ticks_and_moves_to_the_recycle_bin(self):
        self.put("boxart/gba/Old Game.png")
        self.put("boxart/gba/Older Game.png")
        self.clip("gba/Old Game.mp4")
        with mock.patch.object(tidy, "recycle_bin_here", return_value=True):
            root, w, page = self.open()
            self.assertEqual((w.extra, len(page.items)), ("tidy", 3))
            self.assertEqual(page.total_l.cget("text"), "2 pictures and 1 clip, " + page.total_l.cget("text").split(", ")[1])
            self.assertIn("Move 3 to the Recycle Bin", page.go_b.cget("text"))
            keep = next(n for n, i in enumerate(page.items) if i.path.name == "Older Game.png")
            page._toggle(f"i:{keep}")                                                # untick: kept
            self.assertIn("Move 2", page.go_b.cget("text"))
            page._toggle("s:gba")                                                    # the shelf: all on again
            self.assertIn("Move 3", page.go_b.cget("text"))
            page._toggle(f"i:{keep}")
            with mock.patch.object(tidy, "to_recycle_bin", side_effect=lambda ps: [p.unlink() for p in ps] or True):
                page.go()
        self.assertTrue((self.d / "boxart/gba/Older Game.png").exists())
        self.assertFalse((self.d / "boxart/gba/Old Game.png").exists())
        self.assertIn("Moved 2", page.said_l.cget("text"))
        self.assertEqual(page.bin_b.winfo_manager(), "pack")
        self.assertEqual([i.path.name for i in page.items], ["Older Game.png"])
        self.assertEqual(page.on, set())                                           # what's left was kept on purpose

    def test_an_sd_card_asks_and_no_means_nothing(self):
        self.put("boxart/gba/Old Game.png")
        from tkinter import messagebox
        with mock.patch.object(tidy, "recycle_bin_here", return_value=False):
            root, w, page = self.open()
            self.assertIn("can't be put back", page.where_l.cget("text"))
            self.assertIn("for good", page.go_b.cget("text"))
            with mock.patch.object(messagebox, "askyesno", return_value=False) as asked:
                page.go()
            self.assertIn("can't be undone", asked.call_args.args[1])
            self.assertTrue((self.d / "boxart/gba/Old Game.png").exists())
            with mock.patch.object(messagebox, "askyesno", return_value=True):
                page.go()
        self.assertFalse((self.d / "boxart/gba/Old Game.png").exists())
        self.assertIn("Deleted 1", page.said_l.cget("text"))

    def test_nothing_to_delete_says_so(self):
        root, w, page = self.open()
        self.assertIn("Nothing to delete", str(page.list.item(page.list.get_children()[0])["values"]))
        self.assertEqual(str(page.go_b.cget("state")), "disabled")


if __name__ == "__main__":
    unittest.main()
