"""PC first start (owner, 2026-11-28): how many games and where, every place found (the emulators' folders too), Remove at each row's end,
Add a folder (A: Windows' picker, Y: type it), Continue, Skip; then the files CartShelf can't tell, Skip first. Made-up folders in a temporary
folder; the emulators' folders are given to rom_places.known (this PC's own are never read)."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from cartshelf import menu_look, rom_setup  # noqa: E402
from cartshelf.menus import Item  # noqa: E402
from cartshelf.pc import rom_places as rp  # noqa: E402
from tests.test_pc_rom_places import GC_DISC  # noqa: E402
from tests.test_rom_setup import FirstStartTests  # noqa: E402

REAL_KNOWN = rp.known                      # (the tests' setUp gives rom_places.known its answer; this one is the real one, on made-up folders)


class Places(FirstStartTests):
    def setUp(self):
        super().setUp()
        base = Path(self.tmp.name)
        self.gc = base / "Dolphin games"
        self.gc.mkdir()
        (self.gc / "Amber.iso").write_bytes(GC_DISC)
        (self.gc / "disc1.iso").write_bytes(b"\0" * 50000)                                  # one it can't tell
        self.known.return_value = [("Dolphin", self.gc)]
        self.addCleanup(rp.SEEN.update, {"unsure": [], "not_games": 0})

    def labels(self, app):
        return [i.label for i in app.menu.items]

    def row(self, app, start):
        return next(i for i in app.menu.items if i.label.startswith(start))

    def test_every_place_with_its_count(self):
        app = self.app()
        self.assertEqual(self.labels(app), [f"{self.found}   3 games", f"{self.gc}   1 game", "Add a folder ...", "Continue", "Skip"])
        self.assertEqual(app.menu.paragraph, ("CartShelf found 4 games in 2 places. Select a place to take it off the list.",))
        dolphin = self.row(app, str(self.gc))
        self.assertEqual((dolphin.kind, dolphin.right), ("action", "Remove"))
        self.assertEqual(dolphin.help, "Dolphin's games. CartShelf won't look there. Nothing in the folder changes.")
        self.assertEqual(menu_look._value_words(dolphin), "Remove")
        self.assertEqual(app.menu.items[app.menu.sel].label, "Continue")
        self.assertNotEqual(app.cfg.roms_dir, self.found)                                     # (counted with it, saved only on Continue)

    def test_continue_uses_them_all_then_asks_about_the_unknown_ones(self):
        app = self.app()
        with mock.patch.object(app, "rescan_now") as rescan:
            self.press(app, "Continue")
        self.assertEqual((self.saved()["roms_dir"], self.saved()["rom_setup"]), (str(self.found), "done"))
        self.assertEqual(rp.extra_folders(app.cfg.data_dir), [self.gc])
        rescan.assert_called_once()
        self.assertEqual(app.menu.title, rp.FIRST)
        self.assertEqual(self.labels(app)[:2], ["Skip for now", "The chosen ones are ..."])
        self.assertEqual(app.menu.items[app.menu.sel].label, "Skip for now")
        self.assertIn("1 files could be games", app.menu.paragraph[0])
        self.press(app, "Skip for now")
        self.assertIsNone(app.menu)

    def test_answering_goes_on_with_the_rest_then_ends(self):
        (self.gc / "disc2.iso").write_bytes(b"\0" * 60000)
        app = self.app()
        with mock.patch.object(app, "rescan_now"):
            self.press(app, "Continue")
            self.assertEqual(len(rp.SEEN["unsure"]), 2)
            self.press(app, "Answer a whole folder ...")
            self.press(app, "Dolphin games   2 files")
            self.press(app, "The chosen ones are ...")
            self.press(app, "PlayStation 2")
        said = json.loads((app.cfg.data_dir / rp.ANSWERS).read_text(encoding="utf-8"))["answers"]
        self.assertEqual(sorted(Path(k).name for k in said), ["disc1.iso", "disc2.iso"])
        self.assertIsNone(app.menu)                                                          # (none left: the first start is over)

    def test_answering_some_comes_back_for_the_rest(self):
        (self.gc / "disc2.iso").write_bytes(b"\0" * 60000)
        app = self.app()
        with mock.patch.object(app, "rescan_now"):
            self.press(app, "Continue")
            row = next(i for i in app.menu.items if i.label.startswith("disc1.iso"))
            row.change(True)
            self.press(app, "The chosen ones are ...")
            self.press(app, "Not a game")
        self.assertEqual((app.menu.title, [e[0].name for e in rp.SEEN["unsure"]]), (rp.FIRST, ["disc2.iso"]))

    def test_remove_takes_it_off_at_once_and_it_isn_t_offered_again(self):
        app = self.app()
        self.press(app, f"{self.gc}   1 game")
        self.assertEqual(self.labels(app), [f"{self.found}   3 games", "Add a folder ...", "Continue", "Skip"])
        self.assertEqual(app.menu.paragraph, ("CartShelf found 3 games in 1 place. Select a place to take it off the list.",))
        with mock.patch.object(app, "rescan_now"):
            self.press(app, "Continue")
        self.assertIsNone(app.menu)                                                          # (its unknown file went with it)
        self.assertEqual(rp.extra_folders(app.cfg.data_dir), [])
        self.assertEqual(rp.not_wanted(app.cfg.data_dir), [self.gc])
        readers = [mock.patch.object(rp, name, lambda exe: []) for name in ("pcsx2_folders", "duckstation_folders", "cemu_folders", "ryujinx_folders",
                                                                             "rpcs3_folders", "retroarch_folders")]
        for r in readers:                                                                     # (every reader made up: this PC's settings are never read)
            r.start()
            self.addCleanup(r.stop)
        with mock.patch("cartshelf.pc.emulator_places.allowed", return_value=True), mock.patch.object(rp, "dolphin_folders", lambda exe: [self.gc]):
            self.assertEqual(REAL_KNOWN(app.cfg), [])                                          # (More folders won't offer it again)
            rp.set_not_wanted(app.cfg, [])
            self.assertEqual(REAL_KNOWN(app.cfg), [("Dolphin", self.gc)])

    def test_removing_the_rom_folder_makes_the_next_one_it(self):
        app = self.app()
        self.press(app, f"{self.found}   3 games")
        with mock.patch.object(app, "rescan_now"):
            self.press(app, "Continue")
        self.assertEqual(self.saved()["roms_dir"], str(self.gc))
        self.assertEqual(rp.extra_folders(app.cfg.data_dir), [])
        self.assertEqual(rp.not_wanted(app.cfg.data_dir), [])                                 # (only an emulator's folder is remembered)

    def test_all_removed_is_skip(self):
        app = self.app()
        self.press(app, f"{self.found}   3 games")
        self.press(app, f"{self.gc}   1 game")
        self.assertEqual(app.menu.paragraph, ("No place left: add a folder, or skip.",))
        self.press(app, "Continue")
        self.assertIsNone(app.menu)
        self.assertEqual(self.saved()["rom_setup"], "skipped")
        self.assertNotIn("roms_dir", self.saved())

    def test_add_a_folder_picker_or_typed(self):
        more = rom_folder_with(Path(self.tmp.name) / "More", 2)
        typed = rom_folder_with(Path(self.tmp.name) / "Typed", 1)
        app = self.app()
        with mock.patch.object(rom_setup, "pick_folder", return_value=str(more)) as picker:
            self.press(app, "Add a folder ...")
        picker.assert_called_once()
        self.assertIn(f"{more}   2 games", self.labels(app))
        self.assertEqual(self.row(app, str(more)).help.split(".")[0], "Added by you")
        self.assertEqual(app.menu.items[app.menu.sel].label, "Continue")
        with mock.patch.object(rom_setup, "pick_folder", return_value=str(more)), mock.patch.object(app, "notify") as said:
            self.press(app, "Add a folder ...")
        said.assert_called_once_with("It is on the list already", 3)
        with mock.patch.object(rom_setup, "pick_folder", return_value=None), mock.patch.object(app, "notify") as said:
            self.press(app, "Add a folder ...")
        self.assertIn("types it", said.call_args[0][0])
        row = self.row(app, "Add a folder")
        self.assertEqual(row.alt_words, "Type it")
        with mock.patch.object(app, "open_keyboard", side_effect=lambda title, value, done, secret=False: done(f'"{typed}"')):
            row.alt()
        self.assertIn(f"{typed}   1 game", self.labels(app))
        with mock.patch.object(app, "open_keyboard", side_effect=lambda title, value, done, secret=False: done("Z:/no/such")), \
                mock.patch.object(app, "notify") as said:
            self.row(app, "Add a folder").alt()
        self.assertIn("Folder not found", said.call_args[0][0])
        with mock.patch.object(app, "rescan_now"):
            self.press(app, "Continue")
        self.assertEqual(rp.extra_folders(app.cfg.data_dir), [self.gc, more, typed])

    def test_nothing_found_anywhere_is_the_page_as_before(self):
        self.known.return_value = []
        app = self.app(found=[])
        self.assertIn("Choose your ROM folder", self.labels(app))


def rom_folder_with(root: Path, n: int) -> Path:
    (root / "nes").mkdir(parents=True)
    for k in range(n):
        (root / "nes" / f"g{k}.nes").write_bytes(b"x")
    return root


class Right(unittest.TestCase):
    def test_only_rows_that_set_it(self):
        self.assertEqual(menu_look._value_words(Item("x")), "")
        self.assertEqual(menu_look._value_words(Item("x", right="Remove")), "Remove")
        self.assertEqual(menu_look._value_words(Item("x", "toggle", get=lambda: True)), "Off")       # (unchanged: its value isn't loaded yet)


for _name in dir(FirstStartTests):                     # (only this file's own tests: the first start's others run in test_rom_setup)
    if _name.startswith("test_") and _name not in Places.__dict__:
        setattr(Places, _name, None)
del FirstStartTests


if __name__ == "__main__":
    unittest.main()
