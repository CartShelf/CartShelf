"""Demo games (pc/demo_games.py): on the PC's empty systems only, off unless asked for, and nothing of them anywhere else."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import add_system, anim, hold_menu, launcher, library_cache, menus, pc, romdelete, rom_setup, trash_pages  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.pc import demo_games as dg  # noqa: E402
from cartshelf.systems import PC_EMU_SYSTEMS, SYSTEMS  # noqa: E402


class Base(unittest.TestCase):
    PROFILE = "pc"
    ON = True

    def setUp(self):
        from cartshelf import safe_fs                         # a save another test made fail on purpose would show "Couldn't save that change"
        safe_fs.TELL[0] = False                               # over these toasts at this App's first update (full suites, 2026-11-30)
        safe_fs._failing.clear()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        from cartshelf.pc import scan_report
        self.addCleanup(scan_report.settle)                  # (before the folder goes: the report and its zip are written on threads of their own)
        self.addCleanup(pygame.quit)
        from cartshelf.pc import report_zip
        self.addCleanup(lambda: self.assertTrue(report_zip.wait(10.0)))   # (before the folder goes: a rescan's report zip was still being written)
        self.base = Path(tmp.name)
        (self.base / "roms" / "gba").mkdir(parents=True)
        (self.base / "roms" / "gba" / "Amber.gba").write_bytes(b"x")
        self.data = self.base / "data"
        self.data.mkdir()
        if self.ON is not None:
            (self.data / "config.json").write_text(json.dumps({"demo_games": self.ON}), encoding="utf-8")
        for target, value in (("setup", lambda cfg: None), ("sources", lambda: []), ("start_notices", lambda cfg: [])):
            p = mock.patch.object(pc, target, value)
            p.start()
            self.addCleanup(p.stop)
        self.app = self.make()

    def make(self):
        with mock.patch.dict(os.environ, {"CARTSHELF_PROFILE": self.PROFILE}):
            cfg = load_config(str(self.base / "roms"), str(self.data), dry_run=False, windowed=True, scale=1)
        a = App(cfg, headless=True)
        self.addCleanup(lambda: self.assertTrue(a.renderer.art.stop(10.0)))   # (before the folder goes: a label file was still being written)
        a.cfg.animations = False
        return a

    def ids(self):
        return [s.id for s in self.app.shelves]

    def shelf(self, sid):
        return next(s for s in self.app.shelves if s.id == sid)

    def go(self, sid="snes"):
        self.app.mode, self.app.menu = "home", None
        self.app.enter_shelf(self.ids().index(sid))
        self.app.fx.items.clear()
        self.assertTrue(dg.is_demo(self.app.game))
        return self.app.game

    def files(self):
        return {str(p.relative_to(self.base)): p.read_bytes() for p in sorted(self.base.rglob("*")) if p.is_file()
                and p.suffix in (".json", ".gba") and "cache" not in p.parts}


class Names(unittest.TestCase):
    def test_every_rom_system_of_the_pc_one_to_three_each(self):
        self.assertEqual(sorted(dg.GAMES), sorted({s.id for s in (*SYSTEMS, *PC_EMU_SYSTEMS)} - {"ports"}))
        keys = []
        for sid, (_, titles) in dg.GAMES.items():
            self.assertTrue(1 <= len(titles) <= 3 and len(set(titles)) == len(titles), sid)
            keys += [dg.key_of(sid, t) for t in titles]
        self.assertEqual(len(set(keys)), len(keys))
        for k in keys:
            self.assertRegex(k, r"^demo:[a-z0-9]+:[a-z0-9-]+$")                 # no extension: key_migrate never moves it

    def test_no_system_is_called_demo(self):
        self.assertNotIn("demo", {s.id for s in (*SYSTEMS, *PC_EMU_SYSTEMS)})

    def test_its_path_is_nothing_and_can_t_be_made(self):
        from cartshelf import safe_fs, sorting
        self.assertEqual((dg.NOWHERE.exists(), dg.NOWHERE.is_file(), dg.NOWHERE.is_dir(), safe_fs.exists(dg.NOWHERE), safe_fs.is_file(dg.NOWHERE)), (False,) * 5)
        g = dg.DemoGame(SYSTEMS[0], dg.NOWHERE, "X Y", None, "demo:nes:x-y")
        for name in sorting.SORTS:
            self.assertEqual(sorting.sort_games([g, g], name), [g, g])
        if sys.platform == "win32":
            with self.assertRaises(OSError):
                dg.NOWHERE.write_bytes(b"x")

    def test_every_one_has_its_label_and_there_are_no_others(self):
        want = {dg.picture(sid, t).name for sid, (_, titles) in dg.GAMES.items() for t in titles}
        self.assertEqual({f.name for f in dg.FOLDER.iterdir()}, want)
        self.assertLess(sum(f.stat().st_size for f in dg.FOLDER.iterdir()), 2_250_000)   # 30 labels, 10 shapes (owner 2026-11-28: the 90s three; board: Neo Geo, 2026-11-30)

    def test_a_label_has_about_the_shape_of_its_place(self):
        from cartshelf import art
        for s in (*SYSTEMS, *PC_EMU_SYSTEMS):
            if s.id in dg.GAMES:
                w, h = art.label_size(s.media)
                for t in dg.GAMES[s.id][1]:
                    pw, ph = pygame.image.load(str(dg.picture(s.id, t))).get_size()
                    self.assertLess(abs((pw / ph) / (w / h) - 1), .06, (s.id, t))

    def test_printed_where_the_file_is_missing(self):
        app = mock.Mock(build="pc", library={}, kiosk=None)
        app.cfg.demo_games, app.cfg.demo = True, False
        gb = next(s for s in SYSTEMS if s.id == "gb")
        with mock.patch.object(dg, "FOLDER", Path("nowhere")), mock.patch.object(dg, "_made", {}):
            self.assertEqual([(g.label, g.choices) for g in dg.games(app, gb)], [(None, ())] * 3)


class Marker(unittest.TestCase):
    def app(self, value=None):
        app = mock.Mock(build="pc", back=None)
        app.cfg.demo_games, app.cfg.demo, app.kiosk.locked = value, False, False
        return app

    def test_asked_once_where_the_file_lies(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(sys, "executable", str(Path(tmp) / "RetroShelf.exe")):  # RENAME-STEP2
            app, f = self.app(), Path(tmp) / dg.MARKER
            self.assertIsNone(dg.ask_again(app))
            f.write_text("x")
            self.assertIsNone(dg.ask_again(app))                           # (not the built program)
            with mock.patch.object(sys, "frozen", True, create=True):
                for value in (True, False):                                # answered before
                    self.assertIsNone(dg.ask_again(self.app(value)))
                app.kiosk.locked = True
                self.assertIsNone(dg.ask_again(app))
                app.kiosk.locked, app.back = False, mock.Mock(on=True)
                self.assertIsNone(dg.ask_again(app))
                app.back = None
                page = dg.ask_again(app)
                self.assertTrue(f.is_file())                               # (closed with B: asked at the next start)
                with mock.patch.object(dg, "set_on") as put:
                    page.items[0].action()
                put.assert_called_once_with(app, True)
                self.assertIsNone(app.menu)
                self.assertEqual(f.read_text(), "x")                       # (nothing of the program's own folder is deleted)
                self.assertIsNone(dg.ask_again(self.app(True)))            # ... and it is not asked again


class Shelves(Base):
    def test_only_systems_without_games(self):
        for sid, (_, titles) in dg.GAMES.items():
            self.assertEqual(sorted(g.title for g in self.shelf(sid).games), ["Amber"] if sid == "gba" else sorted(titles), sid)

    def test_never_in_the_library_or_its_file(self):
        self.assertEqual(list(self.app.library), ["gba"])
        self.assertEqual([g.title for g in self.app.all_games()], ["Amber"])
        self.assertNotIn("demo:", library_cache.path_for(self.data).read_text(encoding="utf-8"))

    def test_a_real_game_found_hides_them_and_gone_they_are_back(self):
        snes = self.base / "roms" / "snes"
        snes.mkdir()
        (snes / "Birch.sfc").write_bytes(b"x")
        self.app.rescan()
        self.assertEqual([g.title for g in self.shelf("snes").games], ["Birch"])
        (snes / "Birch.sfc").unlink()
        self.app.rescan()
        self.assertTrue(dg.is_demo(self.shelf("snes").games[0]))

    def test_while_one_is_chosen_on_its_shelf(self):
        self.go("snes")
        self.app.on_action("right")
        self.app.on_action("right")
        (self.base / "roms" / "snes").mkdir()
        (self.base / "roms" / "snes" / "Birch.sfc").write_bytes(b"x")
        self.app.rescan()
        self.assertEqual((self.app.shelf.id, self.app.game.title), ("snes", "Birch"))
        self.app.render()

    def test_a_hidden_game_counts_as_found(self):
        self.app.set_hidden(self.app.library["gba"][0], True)
        self.assertNotIn("gba", self.ids())

    def test_the_same_ones_every_time(self):
        before = [g for g in self.shelf("nes").games]
        self.app.build_shelves()
        self.assertTrue(all(a is b for a, b in zip(before, self.shelf("nes").games)))

    def test_not_on_the_mixed_shelves(self):
        self.app.cfg.all_games_shelf = True
        self.app.state.favorites.append(self.shelf("nes").games[0].key)
        self.app.state.recents.append(self.shelf("nes").games[0].key)
        self.app.build_shelves()
        for sid in ("favorites", "recents"):
            self.assertNotIn(sid, self.ids())
        self.assertEqual([g.title for g in self.shelf("all").games], ["Amber"])

    def test_most_games_first_counts_the_real_ones(self):
        self.app.set_systems_sort("games")
        self.assertEqual(next(i for i in self.ids() if i in dg.GAMES), "gba")

    def test_kiosk_locked_hides_them(self):
        with mock.patch.object(type(self.app.kiosk), "locked", True):
            self.app.build_shelves()
            self.assertEqual([i for i in self.ids() if i in dg.GAMES], ["gba"])

    def test_the_words_and_the_pill(self):
        n = len(self.shelf("nes").games)
        self.assertEqual(add_system.subtitle(self.app, self.shelf("nes")), "1 demo game" if n == 1 else f"{n} demo games")
        self.shelf("nes").games = self.shelf("nes").games[:1] * 2
        self.assertEqual(add_system.subtitle(self.app, self.shelf("nes")), "2 demo games")
        self.shelf("nes").games = self.shelf("nes").games[:1]
        self.assertEqual(add_system.subtitle(self.app, self.shelf("nes")), "1 demo game")
        self.app.build_shelves()
        self.assertIsNone(add_system.subtitle(self.app, self.shelf("gba")))
        self.app.mode, self.app.home_i = "home", self.ids().index("nes")
        self.assertEqual(self.app.renderer._demo_words(self.app), dg.PILL)
        self.app.home_i = self.ids().index("gba")
        self.assertEqual(self.app.renderer._demo_words(self.app), "")
        for sid in ("nes", "gba"):
            self.app.home_i = self.ids().index(sid)
            self.app.render()
            self.app.enter_shelf(self.app.home_i)
            self.app.render()
            self.app.mode = "home"


class Playing(Base):
    def test_no_emulator_no_message_about_one_and_nothing_remembered(self):
        g = self.go()
        before = self.files()
        st = self.app.state
        was = list(st.recents), dict(st.plays), st.last_shelf
        with mock.patch.object(launcher, "plan", side_effect=AssertionError("planned")), mock.patch.object(launcher, "run", side_effect=AssertionError), \
                mock.patch.object(launcher, "open_uri", side_effect=AssertionError):
            self.app.on_action("a")
        self.assertEqual(self.app.toast[0], dg.LINE)
        self.assertEqual((list(st.recents), dict(st.plays), st.last_shelf), was)
        self.assertIsNone(self.app.loading)
        self.assertEqual(self.files(), before)
        self.assertIs(self.app.game, g)

    def test_the_cart_goes_in_the_line_shows_it_comes_out(self):
        self.app.cfg.animations = True
        g = self.go()
        self.app.on_action("a")
        self.assertEqual(self.app.pending[0], g)
        self.assertNotEqual((self.app.toast or ("",))[0], dg.LINE)
        self.app.t += anim.INSERT[anim.kind_of(g.system.media)] + .01
        self.app.update(0.01, 1.0)
        self.assertEqual(self.app.toast[0], dg.LINE)
        self.assertIsNotNone(self.app.fx.get("eject", self.app.t, g.key))

    def test_no_resume_question(self):
        from cartshelf import resume
        self.go()
        with mock.patch.object(resume, "check") as asked:
            self.app.on_action("a")
        asked.assert_not_called()
        self.assertIsNone(self.app.resume_prompt)


class Guards(Base):
    def test_no_favourite(self):
        g = self.go()
        self.app.toggle_favorite()
        self.assertEqual(self.app.toast[0], dg.ONLY_LOOKS)
        self.app.set_favorite(g, True)
        self.assertEqual(self.app.state.favorites, [])

    def test_not_hidden_no_info(self):
        g = self.go()
        self.app.set_hidden(g, True)
        self.assertEqual(self.app.state.hidden, [])
        self.app.open_info(g)
        self.assertIsNone(self.app.page)

    def test_the_game_menus(self):
        g = self.go()
        self.assertEqual([i.label for i in menus.this_game(self.app, g).items], [g.title, "Cart colour", "Demo games"])
        self.assertEqual([i.label for i in hold_menu.game_items(self.app, g)], ["Play", *(["Sort"] if len(self.app.shelf.games) > 1 else []), "Cart Editor"])
        self.assertEqual(menus.folder_items(self.app, g), [])

    def test_never_to_the_trash(self):
        g = self.go()
        self.assertFalse(romdelete.offered(g))
        self.assertEqual(trash_pages.row(self.app, g), [])

    def test_not_found_not_picked(self):
        self.app.open_search("")
        self.assertEqual([g.title for g in self.app.search.games], ["Amber"])
        self.app.search = None
        for _ in range(12):
            self.app.mode, self.app._spin = "home", None
            self.app.random_game()
            self.assertEqual(self.app.shelf.id, "gba")

    def test_new_games_and_the_count_of_a_scan(self):
        self.assertEqual(self.app.state.new_games, [])
        self.app._note_new_games()
        self.assertNotIn("demo:", (self.data / "known_games.json").read_text(encoding="utf-8"))

    def test_a_look_is_kept_under_its_own_key_and_only_there(self):
        g = self.go()
        before = self.files()
        self.app.theme.cart_games[g.key] = {"colour": "#c8352e", "finish": "clear"}
        self.app.theme.save()
        changed = {k for k, v in self.files().items() if before.get(k) != v}
        self.assertEqual(changed, {str(Path("data/theme.json"))})
        self.assertEqual(self.app.renderer.art._shell(g, None), ((0xc8, 0x35, 0x2e), "clear"))
        again = self.make()
        shelf = next(s for s in again.shelves if s.id == "snes")
        self.assertIn(g.key, [x.key for x in shelf.games])
        self.assertEqual(again.theme.cart_games[g.key]["finish"], "clear")

    def test_the_cart_editor_opens_on_one(self):
        g = self.go()
        self.app.on_action("y")
        st = self.app.studio
        self.assertEqual((st.game, {"printer", "shell", "finish"} - set(st.options())), (g, set()))        # its label, colour and finish
        self.app.render()
        st._set(colour="#c8352e", finish="glossy")
        self.app.close_studio()
        kept = json.loads((self.data / "theme.json").read_text(encoding="utf-8"))["cart_games"]
        self.assertEqual({k: v["colour"] for k, v in kept.items()}, {g.key: "#c8352e"})


class Switch(Base):
    ON = None

    def test_off_for_everyone_who_was_never_asked(self):
        self.assertIsNone(self.app.cfg.demo_games)
        self.assertEqual([i for i in self.ids() if i in dg.GAMES], ["gba"])

    def test_the_row_switches_and_is_kept(self):
        from cartshelf import add_system
        row = add_system.mode_row(self.app)                     # Shelves > Systems without games (owner's pick A, 2026-11-30)
        row.load()
        self.assertEqual(row.value, "hidden")
        row.change("demo")
        self.assertTrue(dg.is_demo(self.shelf("nes").games[0]))
        self.assertIs(json.loads((self.data / "config.json").read_text(encoding="utf-8"))["demo_games"], True)
        row.change("hidden")
        self.assertNotIn("nes", self.ids())
        self.assertIs(self.app.cfg.demo_games, False)

    def test_the_question_then_the_rom_folder(self):
        with mock.patch.object(rom_setup, "search", return_value=[]):
            for k, value in ((0, True), (1, False)):
                self.app.cfg.demo_games = None
                page = dg.ask(self.app, lambda: rom_setup.page(self.app))
                page.items[k].action()
                self.assertIs(self.app.cfg.demo_games, value)
                self.assertEqual(self.app.menu.title, "Your games")
                self.assertEqual("nes" in self.ids(), value)
                self.assertIsNone(dg.ask(self.app))

    def test_backing_out_still_asks_for_the_rom_folder(self):
        with mock.patch.object(rom_setup, "search", return_value=[]):
            self.app.menu = dg.ask(self.app, lambda: rom_setup.page(self.app)).load()
        self.app.on_action("b")
        self.assertEqual((self.app.menu.title, self.app.cfg.demo_games), ("Your games", None))
        self.app.menu = dg.ask(self.app).load()                              # (nothing after it)
        self.app.on_action("b")
        self.assertIsNone(self.app.menu)

    def test_not_asked_in_the_windows_demo(self):
        self.app.cfg.demo = True
        self.assertIsNone(dg.ask(self.app))

    def test_on_junk_in_the_file_is_off(self):
        for junk in ("yes", 1, [], {}):
            self.app.cfg.demo_games = junk
            self.app.build_shelves()
            self.assertNotIn("nes", self.ids(), junk)


class Handheld(Base):
    PROFILE = "rg34xx-sp"

    def test_never_there_even_with_the_setting(self):
        self.assertNotEqual(self.app.build, "pc")
        self.assertIs(self.app.cfg.demo_games, True)
        with mock.patch.dict(sys.modules, {"cartshelf.pc": None, "cartshelf.pc.demo_games": None}):        # (these builds have no cartshelf/pc)
            self.app.rescan()
            self.assertFalse([g for s in self.app.shelves for g in s.games if getattr(g, "demo", False)])
            from cartshelf import add_system
            self.assertEqual([k for k, _ in add_system.modes(self.app)], ["hidden", "added", "all"])    # no demo games choice
            self.assertEqual(self.app.renderer._demo_words(self.app), "")
            self.app.render()
        self.assertIsNone(dg.ask(self.app))
        self.assertEqual(dg.games(self.app, next(s for s in SYSTEMS if s.id == "nes")), [])


@unittest.skip("needs the Android files, not in this repository")
class Android(Handheld):
    PROFILE = "android"


if __name__ == "__main__":
    unittest.main()
