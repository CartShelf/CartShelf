"""The built-in look for a new install (owner, 2026-11-22: "my SP theme as CartShelf's default, for all
builds"; first_run.py). Existing installs never change."""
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

from cartshelf import desk, desk_look, first_run, own_stickers  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.theme import Theme  # noqa: E402

# the owner's theme.json from the RG SP (2026-12-15), its look values
OWNER_LOOK = {"bg_mode": "system", "bg_hue": 230, "bg_sat": 35, "bg_val": 45, "bg_light": 50, "bg_glow": True,
              "shelf_wood": "oak", "shelf_hue": 27, "shelf_sat": 58, "shelf_val": 62, "accent_mode": "custom",
              "accent_hue": 38, "accent_sat": 70, "accent_val": 85, "scene": "wall", "wall_paint": "blue",
              "wall_shelf": "off", "desk_style": "metal", "desk_wood": "walnut",
              "desk_hue": 24, "desk_sat": 58, "desk_val": 40, "bar_mode": "carts", "bar_style": "system",
              "bar_hue": 220, "bar_sat": 8, "bar_val": 16}


ASSETS = Path(__file__).resolve().parent.parent / "assets" / "stickers"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.roms = Path(self.tmp.name) / "roms"
        (self.roms / "nes").mkdir(parents=True)
        (self.roms / "nes" / "A.nes").write_bytes(b"x")

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def cfg(self):
        return load_config(str(self.roms), str(self.data), dry_run=True, windowed=True)


class FirstRunTests(Base):
    def test_a_new_install_gets_the_owners_look(self):
        cfg = self.cfg()
        self.data.mkdir(parents=True)
        (self.data / "retroshelf.log").write_text("started", encoding="utf-8")   # logs don't count  # RENAME-STEP2
        self.assertTrue(first_run.apply(cfg))
        theme = Theme.load(self.data / "theme.json")
        for key, value in OWNER_LOOK.items():
            self.assertEqual(getattr(theme, key), value, key)
        self.assertEqual(theme.preset, "custom")
        self.assertEqual(theme.console_systems["n64"], {"colour": "#2f9e5c", "finish": "clear"})   # the owner's console colours
        self.assertEqual(theme.cart_systems, {})                   # Ports as drawn: the Deck's black (owner 2026-12-02: was blue)
        self.assertEqual((theme.cart_games, theme.cart_shuffle), ({}, {}))   # never the owner's per-game carts
        self.assertNotIn("/userdata", (self.data / "theme.json").read_text(encoding="utf-8"))      # nor any picture of theirs
        stickers = desk.load(desk.path_for(self.data))
        self.assertEqual([(p.sticker, p.x, p.y) for p in stickers], [("own:gumbo.png", 104, 120), ("rocket", 600, 120)])
        self.assertEqual((self.data / "stickers" / "gumbo.png").read_bytes(), (ASSETS / "gumbo.png").read_bytes())
        again = load_config(str(self.roms), str(self.data), dry_run=True)
        self.assertEqual((again.start_on, again.games_zoom), ("home", "large"))
        self.assertEqual((cfg.start_on, cfg.games_zoom), ("home", "large"))       # this run too
        self.assertEqual(again.console_art, "cartshelf")           # not the owner's "own pictures"
        self.assertTrue(again.clock_24h)                           # the locale default stays
        self.assertFalse(first_run.apply(cfg))                     # once only

    def test_gumbo_shows(self):
        pygame.init()
        first_run.apply(self.cfg())
        old = list(own_stickers._root)
        self.addCleanup(lambda: own_stickers._root.__setitem__(slice(None), old))
        self.addCleanup(desk_look.clear)
        own_stickers.use(self.data)
        self.assertEqual(own_stickers.names(), ["own:gumbo.png"])
        desk_look.clear()
        self.assertIsNotNone(desk_look.sticker("own:gumbo.png"))

    def test_a_sticker_picture_already_there_stays(self):
        mine = self.data / "stickers" / "gumbo.png"
        mine.parent.mkdir(parents=True)
        mine.write_bytes(b"mine")
        self.assertTrue(first_run.apply(self.cfg()))
        self.assertEqual(mine.read_bytes(), b"mine")

    def test_without_the_picture_the_rest_of_the_look_is_written(self):
        with mock.patch.object(first_run, "PICTURES", ("gone.png",)), self.assertLogs("cartshelf.first_run", "WARNING"):
            self.assertTrue(first_run.apply(self.cfg()))
        self.assertEqual(Theme.load(self.data / "theme.json").scene, "wall")
        self.assertTrue((self.data / "config.json").exists())

    def test_an_existing_install_never_changes(self):
        for name, content in (("state.json", "{}"), ("config.json", '{"start_on": "last"}'),
                              ("theme.json", '{"preset": "midnight"}'), ("desk.json", '{"stickers": []}')):
            with self.subTest(name=name):
                for f in first_run.SETTINGS_FILES:
                    (self.data / f).unlink(missing_ok=True)
                self.data.mkdir(parents=True, exist_ok=True)
                (self.data / name).write_text(content, encoding="utf-8")
                before = {p.name: p.read_bytes() for p in self.data.iterdir()}
                self.assertFalse(first_run.apply(self.cfg()))
                self.assertEqual({p.name: p.read_bytes() for p in self.data.iterdir()}, before)

    def test_the_real_app_applies_it_headless_runs_do_not(self):
        from cartshelf.app import App
        a = App(self.cfg(), headless=True)
        self.assertEqual(a.theme.scene, "shelf")                   # tests / previews / self-test: plain
        self.assertFalse((self.data / "theme.json").exists())
        pygame.quit()
        with mock.patch("cartshelf.app.on_device", return_value=False):
            b = App(self.cfg(), headless=False)
        self.assertEqual((b.theme.scene, b.theme.wall_paint), ("wall", "blue"))
        self.assertEqual(b.cfg.start_on, "home")
        self.assertEqual(len(b.desk), 2)

    def test_a_new_handheld_gets_it_too(self):
        """2026-12-15: the welcome page saves config.json before anything else (welcome.first_start), and the folder
        then looked used: no fresh handheld got the built-in look."""
        from cartshelf import welcome
        from cartshelf.app import App
        with mock.patch("cartshelf.app.on_device", return_value=False), mock.patch.object(welcome, "applies", return_value=True):
            a = App(self.cfg(), headless=False)
        self.assertEqual((a.theme.scene, a.theme.wall_paint, len(a.desk)), ("wall", "blue", 2))
        saved = json.loads((self.data / "config.json").read_text(encoding="utf-8"))
        self.assertEqual((saved["welcome"], saved["sleep_control"], saved["ingame_menu"]), ("pending", False, False))   # ... kept
        self.assertEqual((saved["start_on"], saved["games_zoom"]), ("home", "large"))

    def test_a_folder_it_cant_write_still_starts(self):
        with mock.patch.object(Theme, "save", side_effect=OSError("read-only")):
            self.assertFalse(first_run.apply(self.cfg()))

    def test_presets_and_defaults_are_unchanged(self):
        t = Theme()
        self.assertEqual((t.preset, t.scene, t.bar_mode), ("classic", "shelf", "off"))   # Classic as before
        self.assertEqual(json.loads(json.dumps(first_run.THEME))["scene"], "wall")


WELCOME = '{"sleep_control": false, "ingame_menu": false, "welcome": "%s"}'          # what a handheld's first start saves (welcome.py)


class NeverOverATheme(Base):
    """Owner, 2026-12-15: "make sure the theme doesn't overwrite users' themes ... I really want the theme to just be there on fresh
    install". Whole starts of the app as on a handheld, its welcome page included."""

    def start(self):
        from cartshelf import welcome
        from cartshelf.app import App
        with mock.patch("cartshelf.app.on_device", return_value=False), \
                mock.patch.object(welcome, "applies", lambda cfg, headless: not headless):
            a = App(self.cfg(), headless=False)
        self.addCleanup(pygame.quit)
        return a

    def put(self, **files):
        self.data.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (self.data / f"{name}.json").write_bytes(text.encode("utf-8"))

    def look(self):
        """The look's files as they are: theme, stickers and their pictures."""
        return {p.relative_to(self.data).as_posix(): p.read_bytes() for p in
                (self.data / "theme.json", self.data / "desk.json", *(self.data / "stickers").glob("*")) if p.is_file()}

    def test_a_empty_folder_gets_it_in_the_welcome_pages_start(self):
        a = self.start()
        self.assertEqual((a.theme.scene, a.theme.wall_paint, a.cfg.welcome), ("wall", "blue", "pending"))
        self.assertEqual(set(self.look()), {"theme.json", "desk.json", "stickers/gumbo.png"})

    def test_b_a_welcome_config_from_an_earlier_start_does_not(self):
        for answered in ("pending", "done"):
            with self.subTest(welcome=answered):
                self.put(config=WELCOME % answered)
                a = self.start()
                self.assertEqual((a.theme.scene, a.theme.preset, len(a.desk)), ("shelf", "classic", 0))        # as it looked before
                self.assertEqual(self.look(), {})                                                                # nothing written

    def test_c_a_theme_or_stickers_there_stay_byte_for_byte(self):
        own = '{"preset": "custom",  "scene": "shelf", "bg_mode": "custom", "bg_hue": 120}'
        old_desk = '{"preset": "desk", "scene": "desk", "desk_wood": "walnut", "bar_mode": "carts"}'
        stickers = '{"version": 1,  "stickers": [{"sticker": "alien", "x": 432, "y": 144}]}'
        for files in ({"theme": own}, {"theme": old_desk, "desk": stickers}, {"desk": stickers}, {"theme": own, "config": WELCOME % "done"}):
            with self.subTest(files=sorted(files)):
                for name in first_run.SETTINGS_FILES:
                    (self.data / name).unlink(missing_ok=True)
                self.put(**files)
                before = self.look()
                self.start()
                self.assertEqual(self.look(), before)

    def test_d_a_folder_moved_from_the_old_name_does_not(self):
        self.data.mkdir(parents=True)
        (self.data / first_run.MOVED).write_text("", encoding="utf-8")
        self.assertEqual(self.start().theme.scene, "shelf")
        self.assertEqual(self.look(), {})

    def test_e_a_second_start_writes_nothing_again(self):
        self.start()
        before = self.look()
        self.start()
        self.assertEqual(self.look(), before)
        theme = Theme.load(self.data / "theme.json")                  # the user makes it theirs, and takes Gumbo away
        theme.wall_paint = "sage"
        theme.save()
        self.put(desk='{"version": 1, "stickers": []}')
        (self.data / "stickers" / "gumbo.png").unlink()
        before = self.look()
        a = self.start()
        self.assertEqual((a.theme.wall_paint, len(a.desk)), ("sage", 0))
        self.assertEqual(self.look(), before)

    def test_f_a_folder_it_cant_look_into_is_not_new(self):
        with mock.patch.object(Path, "exists", side_effect=PermissionError("no")), self.assertLogs("cartshelf.first_run", "WARNING"):
            self.assertFalse(first_run.is_new(self.data))


if __name__ == "__main__":
    unittest.main()
