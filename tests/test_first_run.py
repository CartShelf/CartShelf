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

from cartshelf import desk, first_run  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.theme import PRESETS, Theme  # noqa: E402

# the owner's theme.json from the RG SP (manager's notes sp-theme/, 2026-11-21), its look values
OWNER_LOOK = {"bg_mode": "system", "bg_hue": 230, "bg_sat": 35, "bg_val": 45, "bg_light": 50, "bg_glow": True,
              "shelf_wood": "oak", "shelf_hue": 27, "shelf_sat": 58, "shelf_val": 62, "accent_mode": "custom",
              "accent_hue": 38, "accent_sat": 70, "accent_val": 85, "scene": "desk", "desk_wood": "walnut",
              "desk_hue": 24, "desk_sat": 58, "desk_val": 40, "bar_mode": "carts", "bar_style": "system",
              "bar_hue": 220, "bar_sat": 8, "bar_val": 16}


class FirstRunTests(unittest.TestCase):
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

    def test_a_new_install_gets_the_owners_look(self):
        cfg = self.cfg()
        self.data.mkdir(parents=True)
        (self.data / "retroshelf.log").write_text("started", encoding="utf-8")   # logs don't count  # RENAME-STEP2
        self.assertTrue(first_run.apply(cfg))
        theme = Theme.load(self.data / "theme.json")
        for key, value in OWNER_LOOK.items():
            self.assertEqual(getattr(theme, key), value, key)
        self.assertEqual(theme.preset, "desk")                     # the Desk preset IS the owner's look
        for key, value in PRESETS["desk"].items():
            self.assertEqual(getattr(theme, key), value, key)
        self.assertEqual(theme.cart_systems, {})                   # Ports as drawn: the Deck's black (owner 2026-12-02: was blue)
        self.assertEqual(theme.cart_games, {})                     # never the owner's per-game colours
        stickers = desk.load(desk.path_for(self.data))
        self.assertEqual([(p.sticker, p.x, p.y) for p in stickers], [("alien", 432, 144), ("star5", 88, 120)])
        again = load_config(str(self.roms), str(self.data), dry_run=True)
        self.assertEqual((again.start_on, again.games_zoom), ("home", "large"))
        self.assertEqual((cfg.start_on, cfg.games_zoom), ("home", "large"))       # this run too
        self.assertEqual(again.console_art, "cartshelf")           # not the owner's "own pictures"
        self.assertTrue(again.clock_24h)                           # the locale default stays
        self.assertFalse(first_run.apply(cfg))                     # once only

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
        self.assertEqual(b.theme.scene, "desk")
        self.assertEqual(b.cfg.start_on, "home")
        self.assertEqual(len(b.desk), 2)

    def test_a_folder_it_cant_write_still_starts(self):
        with mock.patch.object(Theme, "save", side_effect=OSError("read-only")):
            self.assertFalse(first_run.apply(self.cfg()))

    def test_presets_and_defaults_are_unchanged(self):
        t = Theme()
        self.assertEqual((t.preset, t.scene, t.bar_mode), ("classic", "shelf", "off"))   # Classic as before
        self.assertEqual(json.loads(json.dumps(first_run.THEME))["preset"], "desk")


if __name__ == "__main__":
    unittest.main()
