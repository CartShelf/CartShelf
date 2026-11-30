"""First-start ROM folder setup on the PC build (owner-approved, 2026-11-22; rom_setup.py). The handheld
never shows it, existing configs are never touched, and any answer is remembered."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import menus, rom_setup  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


def rom_folder(root: Path, games: dict) -> Path:
    for sid, names in games.items():
        (root / sid).mkdir(parents=True, exist_ok=True)
        for n in names:
            (root / sid / n).write_bytes(b"x")
    return root


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_counts_games_in_known_system_folders_one_level_deep(self):
        roms = rom_folder(self.base / "ROMs", {"nes": ["A.nes", "B.zip", "notes.txt"], "gba": ["C.gba"],
                                                 "photos": ["x.nes"]})
        (roms / "nes" / "deep").mkdir()
        (roms / "nes" / "deep" / "D.nes").write_bytes(b"x")
        self.assertEqual(rom_setup.count_games(roms), 3)
        self.assertEqual(rom_setup.count_games(self.base), 0)               # not a ROM folder
        self.assertEqual(rom_setup.count_games(self.base / "missing"), 0)

    def test_the_page_counts_like_a_scan(self):
        roms = rom_folder(self.base / "ROMs", {"nes": ["A.nes", "notes.txt"], "psx": ["D1.cue", "D2.cue", "D.m3u"], "ports": ["P.sh"],
                                               "pico8": ["x.p8.png", "x.png"]})
        (roms / "psx" / "D.m3u").write_text("D1.cue\nD2.cue\n", encoding="utf-8")
        (roms / "nes" / "deep").mkdir()
        (roms / "nes" / "deep" / "B.nes").write_bytes(b"x")
        from cartshelf import library
        from cartshelf.systems import for_build
        found = library.scan(roms, self.base / "labels", systems=for_build("pc"))
        self.assertEqual(sum(len(g) for g in found.values()), 4)            # A, B, the discs' one game, the cart
        self.assertEqual(rom_setup.games_in(roms), "4")
        app = mock.Mock(library={**found, "steam": [1, 2, 3]})
        app.cfg.roms_dir = roms
        with mock.patch.object(library, "scan_system", side_effect=AssertionError("scanned again")):
            self.assertEqual(rom_setup.games_in(roms, app), "4")            # the folder in use: what its scan found, no store games
        late = iter([0.0, 0.5, 9.0])
        self.assertTrue(rom_setup.games_in(roms, clock=lambda: next(late)).endswith(" or more"))
        self.assertEqual(rom_setup.games_in(self.base / "missing"), "0")

    def test_search_keeps_folders_with_games_most_first(self):
        small = rom_folder(self.base / "a", {"nes": ["A.nes"]})
        big = rom_folder(self.base / "b", {"snes": ["A.sfc", "B.sfc"], "n64": ["C.z64"]})
        empty = self.base / "c"
        empty.mkdir()
        found = rom_setup.search([small, empty, self.base / "nope", big])
        self.assertEqual(found, [(big, 3), (small, 1)])

    def test_candidates_es_de_retroarch_and_common_folders(self):
        appdata = self.base / "AppData"
        (appdata / "RetroArch").mkdir(parents=True)
        (appdata / "RetroArch" / "retroarch.cfg").write_text(
            'cheevos_password = "secret"\nrgui_browser_directory = "D:\\\\Games\\\\RA"\n', encoding="utf-8")
        inst = mock.Mock()
        with mock.patch.dict(os.environ, {"APPDATA": str(appdata)}), \
                mock.patch("cartshelf.pc.esde_install", return_value=inst), \
                mock.patch("cartshelf.pc.esde.folders", return_value=(Path("E:/ES-DE/ROMs"), Path("x"))), \
                mock.patch.object(rom_setup, "_drives", return_value=["F:/"]):
            got = [str(p).replace("\\", "/") for p in rom_setup.candidates()]
        self.assertEqual(got[0], "E:/ES-DE/ROMs")                            # ES-DE / EmuDeck first
        self.assertIn("D:/Games/RA", got)                                    # RetroArch's content folder
        for p in ("C:/Emulation/roms", "D:/ROMs", "E:/ROMs", "F:/ROMs"):
            self.assertIn(p, got)
        if os.name == "nt":                     # Windows ignores case: F:/roms is the same folder, listed once
            self.assertNotIn("F:/roms", got)
        else:
            self.assertIn("F:/roms", got)
        self.assertEqual(len(got), len(set(got)))
        self.assertFalse(any("secret" in p for p in got))


class FirstStartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.data = base / "data"
        self.found = rom_folder(base / "MyROMs", {"nes": ["Alpha.nes", "Beta.nes"], "gba": ["Gamma.gba"]})
        p = mock.patch("cartshelf.pc.rom_places.known", return_value=[])          # (the emulators' folders: given per test, never this PC's)
        self.known = p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def app(self, profile="pc", found=None):
        found = [(self.found, 3)] if found is None else found
        cfg = load_config(None, str(self.data), dry_run=True, windowed=True, profile=profile)
        with mock.patch.object(rom_setup, "search", return_value=found),                 mock.patch("cartshelf.pc.esde_install", return_value=None),                 mock.patch("cartshelf.pc.sources", return_value=[]),                 mock.patch("cartshelf.app.on_device", return_value=False):   # nothing from this PC's own setup
            app = App(cfg, headless=False)           # the real app asks; headless runs never do
            if profile == "pc" and app.menu is not None and app.menu.title == "Show demo games?":      # asked before it (pc/demo_games.py)
                self.press(app, "No")
            return app

    def saved(self):
        return json.loads((self.data / "config.json").read_text(encoding="utf-8"))

    def press(self, app, label):
        app.menu.sel = [i.label for i in app.menu.items].index(label)
        app.menu_action("a")

    def wait_scan(self, app):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            app.update(1 / 60, time.monotonic())
            if app.scanning is None:
                return
            time.sleep(0.02)
        self.fail("the rescan never finished")

    def test_found_use_this_saves_rescans_and_never_asks_again(self):
        app = self.app()
        self.assertEqual(app.menu.title, "Your games")
        self.assertEqual([i.label for i in app.menu.items], [f"{self.found}   3 games", "Add a folder ...", "Continue", "Skip"])
        self.assertEqual(app.menu.items[app.menu.sel].label, "Continue")
        app.render()
        self.press(app, "Continue")
        self.assertIsNone(app.menu)
        self.assertEqual((self.saved()["roms_dir"], self.saved()["rom_setup"]), (str(self.found), "done"))
        self.wait_scan(app)
        self.assertEqual(sorted(g.title for gs in app.library.values() for g in gs
                                if g.system.id in ("nes", "gba")), ["Alpha", "Beta", "Gamma"])
        pygame.quit()
        self.assertIsNone(self.app().menu)

    def test_skip_is_remembered(self):
        app = self.app()
        self.press(app, "Skip")
        self.assertEqual(self.saved()["rom_setup"], "skipped")
        self.assertNotIn("roms_dir", self.saved())
        pygame.quit()
        self.assertIsNone(self.app().menu)

    def test_nothing_found_offers_the_picker_and_typing(self):
        app = self.app(found=[])
        labels = [i.label for i in app.menu.items]
        self.assertIn("Choose your ROM folder", labels)
        self.assertIn("Type the folder", labels)
        self.assertIn("Skip", labels)
        with mock.patch.object(rom_setup, "pick_folder", return_value=None):
            self.press(app, "Choose your ROM folder")                  # cancelled: still asking
        self.assertIsNotNone(app.menu)
        self.assertNotIn("roms_dir", self.saved() if (self.data / "config.json").exists() else {})
        with mock.patch.object(rom_setup, "pick_folder", return_value=str(self.found)):
            self.press(app, "Choose your ROM folder")
        self.assertEqual(self.saved()["roms_dir"], str(self.found))

    def test_typed_folder(self):
        app = self.app(found=[])
        with mock.patch.object(app, "open_keyboard", side_effect=lambda title, value, done, secret=False:
                               done(f'"{self.found}"')):
            self.press(app, "Type the folder")
        self.assertEqual(self.saved()["roms_dir"], str(self.found))
        app.menu = rom_setup.page(app, found=[])
        with mock.patch.object(app, "open_keyboard", side_effect=lambda title, value, done, secret=False:
                               done("Z:/no/such/folder")):
            self.press(app, "Type the folder")
        self.assertIn("Folder not found", app.toast[0])

    def test_an_existing_config_is_never_asked(self):
        self.data.mkdir(parents=True)
        (self.data / "config.json").write_text(json.dumps({"roms_dir": str(self.found)}), encoding="utf-8")
        before = (self.data / "config.json").read_bytes()
        self.assertIsNone(self.app().menu)
        self.assertEqual((self.data / "config.json").read_bytes(), before)

    def test_headless_runs_never_ask(self):
        cfg = load_config(None, str(self.data), dry_run=True, windowed=True, profile="pc")
        with mock.patch.object(rom_setup, "page", side_effect=AssertionError("shown")):
            app = App(cfg, headless=True)
        self.assertIsNone(app.menu)

    def test_the_handheld_never_shows_it(self):
        with mock.patch.object(rom_setup, "page", side_effect=AssertionError("shown")):
            app = self.app(profile="rg34xx-sp")
        self.assertIsNone(app.menu)
        page = menus.library_page(app)
        labels = [i.label for i in page.items]
        self.assertNotIn("ROM folder", labels)
        art = next(i for i in page.items if i.label == "Download art").action()   # its own page (tidy-up 3A)
        self.assertIn("Download art: all systems", [i.label for i in art.items])

    def test_games_and_library_rom_folder_on_pc(self):
        app = self.app()
        app.menu = None
        page = menus.library_page(app)
        labels = [i.label for i in page.items]
        self.assertEqual(labels[:5], ["Random game", "Rescan games", "ROM folder", "Emulators", "Art & trailers"])   # tidy-up 3A
        self.assertLessEqual(len(labels), 7)
        with mock.patch.object(rom_setup, "search", return_value=[(self.found, 3)]):
            sub = next(i for i in page.items if i.label == "ROM folder").action()
        self.assertEqual(sub.title, "ROM folder")
        self.assertNotIn("Skip", [i.label for i in sub.items])
        self.assertEqual(sub.items[0].label, str(app.cfg.roms_dir))           # the folder itself is the row (owner's pick A, 2026-11-30)
        art = next(i for i in page.items if i.label == "Art & trailers").action()
        self.assertIn("Download art: all systems", [i.label for i in art.items])
        self.assertIn("Stream Steam trailers", [i.label for i in art.items])



class NowPageTests(FirstStartTests):
    """Games & Library > ROM folder (owner's pick A, 2026-11-30, from inner-menus-2-rom-folder-before-after.png): the folder in use is the
    row (A = Windows' picker, Y = type it), the games in it a sentence above, "Use the one found" only when that is another folder."""

    def page(self, app, found):
        return rom_setup.page(app, found=found, first=False).load()

    def ready(self):
        app = self.app()
        rom_setup.use_folder(app, self.found)                                # (the first start's answer)
        app.menu = None
        return app

    def test_the_folder_is_the_row_and_the_count_a_sentence(self):
        app = self.ready()
        with mock.patch.object(rom_setup, "games_in", lambda folder, app=None: "42"):
            m = self.page(app, [(self.found, 3)])                            # found = the one in use: nothing to offer
        self.assertEqual([i.label for i in m.items], [str(self.found), "More folders"])
        self.assertEqual(m.paragraph, ("CartShelf finds 42 games in this folder.",))
        self.assertEqual((m.sel, m.items[0].right, m.items[0].alt_words), (0, "Change", "Type it"))
        self.assertFalse(any(i.kind == "info" for i in m.items))             # no lines to pass over (paragraph rule)

    def test_a_with_the_picker_y_types_it(self):
        app = self.ready()
        other = rom_folder(Path(self.tmp.name) / "Other", {"snes": ["Delta.sfc"]})
        app.menu = self.page(app, [])
        with mock.patch.object(rom_setup, "pick_folder", return_value=None):
            app.menu_action("a")                                             # cancelled: nothing changes, it says how to type one
        self.assertEqual(app.cfg.roms_dir, self.found)
        self.assertIn("Y on the folder types its path", app.toast[0])
        app.menu = self.page(app, [])
        with mock.patch.object(rom_setup, "pick_folder", return_value=str(other)):
            app.menu_action("a")
        self.assertEqual(self.saved()["roms_dir"], str(other))
        app.menu = self.page(app, [])
        with mock.patch.object(app, "open_keyboard", side_effect=lambda title, value, done, secret=False: done(str(self.found))):
            app.menu_action("y")
        self.assertEqual(self.saved()["roms_dir"], str(self.found))

    def test_another_folder_found_is_offered(self):
        app = self.ready()
        other = rom_folder(Path(self.tmp.name) / "Other", {"snes": ["Delta.sfc"]})
        m = self.page(app, [(self.found, 3), (other, 1)])
        self.assertEqual([i.label for i in m.items], [str(self.found), f"Use the one found: {other}", "More folders"])
        self.press_on(app, m, f"Use the one found: {other}")
        self.assertEqual(self.saved()["roms_dir"], str(other))

    def press_on(self, app, m, label):
        app.menu = m
        self.press(app, label)

    def test_it_draws(self):
        app = self.ready()
        app.menu = self.page(app, [])
        app.render()


if __name__ == "__main__":
    unittest.main()
