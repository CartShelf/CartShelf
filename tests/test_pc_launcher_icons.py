"""PC build: store shelves only when the launcher has games here, and the launchers' own icons read at
runtime into the data folder (owner, 2026-11-22: "DON'T ship any logos"). Made-up files only."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import config, consoles, pc  # noqa: E402
from cartshelf.pc import icons  # noqa: E402


def icon_png(path: Path, colour=(200, 30, 30, 255), size=(32, 32), margin=4) -> Path:
    img = pygame.Surface(size, pygame.SRCALPHA)
    img.fill(colour, (margin, margin, size[0] - 2 * margin, size[1] - 2 * margin))
    path.parent.mkdir(parents=True, exist_ok=True)
    pygame.image.save(img, str(path))
    return path


class IconTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.data = self.base / "data"

    def test_premultiplied_bgra_becomes_rgba(self):
        raw = bytearray([10, 20, 40, 128,   0, 0, 0, 0,   1, 2, 3, 255])   # BGRA, half-transparent first
        out = icons.bgra_premultiplied_to_rgba(raw)
        self.assertEqual(out[0:4], bytes([79, 39, 19, 128]))   # 40*255//128, 20*255//128, 10*255//128
        self.assertEqual(out[4:8], bytes(4))
        self.assertEqual(out[8:12], bytes([3, 2, 1, 255]))
        self.assertEqual(icons.bgra_premultiplied_to_rgba(bytearray(8)), b"")   # no alpha: can't cut out

    def test_refresh_saves_trims_and_skips_unchanged(self):
        logo = icon_png(self.base / "Launcher" / "logo.png")
        calls = []

        def reader(path):
            calls.append(path)
            return icons.exe_icon_rgba(path)
        exes = {"steam": lambda: logo, "epic": lambda: None, "minecraft": lambda: None}
        got = icons.refresh(self.data, exes=exes, reader=reader)
        self.assertEqual(got["steam"], icons.folder(self.data) / "steam.png")
        self.assertEqual(pygame.image.load(str(got["steam"])).get_size(), (24, 24))   # margin trimmed
        self.assertIsNone(got["epic"])
        icons.refresh(self.data, exes=exes, reader=reader)
        self.assertEqual(len(calls), 1)   # unchanged program: not read again

    def test_uninstalled_launcher_loses_its_icon(self):
        logo = icon_png(self.base / "logo.png")
        icons.refresh(self.data, ids=("epic",), exes={"epic": lambda: logo})
        self.assertTrue((icons.folder(self.data) / "epic.png").is_file())
        icons.refresh(self.data, ids=("epic",), exes={"epic": lambda: None})
        self.assertFalse((icons.folder(self.data) / "epic.png").exists())

    def test_broken_finder_is_no_icon_and_unreadable_icon_is_our_deck(self):
        def boom():
            raise ValueError("odd install")
        self.assertEqual(icons.refresh(self.data, ids=("steam",), exes={"steam": boom}), {"steam": None})
        logo = self.base / "x.exe"
        logo.write_bytes(b"MZ")
        got = icons.refresh(self.data, ids=("steam",), exes={"steam": lambda: logo}, reader=lambda p: None)
        from cartshelf.pc import custom
        deck = custom.deck_drawing()
        self.assertIsNotNone(deck)
        self.assertEqual(deck.parent.name, "consoles_drawn")    # the one icon set, "CartShelf" wording
        self.assertEqual(got["steam"].read_bytes(), deck.read_bytes())

    def test_minecraft_prefers_the_package_logo(self):
        content = self.base / "XboxGames" / "Minecraft Launcher" / "Content"
        (content / "Minecraft.exe").parent.mkdir(parents=True)
        (content / "Minecraft.exe").write_bytes(b"MZ")
        icon_png(content / "SmallLogo.png")
        with mock.patch("cartshelf.pc.minecraft.exe_candidates", lambda: [content / "Minecraft.exe"]):
            self.assertEqual(icons.minecraft_exe(), content / "SmallLogo.png")

    def test_fallback_is_the_deck_drawing(self):
        drawn = self.base / "drawn"
        icon_png(drawn / "ports.png", colour=(0, 200, 0, 255))
        icon_png(drawn / "steam.png", colour=(0, 0, 200, 255))
        cache = consoles.ConsoleCache([], [], drawn=[drawn], aliases={"steam": "ports", "epic": "ports"})
        mid = lambda sid: cache._base(sid).get_at((cache._base(sid).get_width() // 2,   # noqa: E731
                                                     cache._base(sid).get_height() // 2))[:3]
        self.assertEqual(tuple(mid("steam")), (0, 0, 200))   # its own icon when there is one
        self.assertEqual(tuple(mid("epic")), (0, 200, 0))    # else the Deck-style drawing


class StoreShelfTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "roms" / "gba").mkdir(parents=True)
        (self.base / "roms" / "gba" / "A.gba").write_bytes(b"")
        data = self.base / "data"
        data.mkdir()
        (data / "config.json").write_text(json.dumps({"show_empty_systems": True,
                                                      "roms_dir": str(self.base / "roms")}), encoding="utf-8")
        with mock.patch.object(config, "on_device", lambda: False):
            self.cfg = config.load_config(data=str(data), dry_run=True, windowed=True, scale=1, profile="pc")

    def shelves(self, store_games, installed=frozenset(), show_empty=True):
        from cartshelf.app import App
        self.cfg.show_empty_systems = show_empty
        with mock.patch.object(pc, "setup", lambda cfg: None), \
                mock.patch.object(pc, "sources", lambda: [lambda: store_games]), \
                mock.patch.object(pc, "installed_launchers", lambda: set(installed)), \
                mock.patch.object(pc, "start_notices", lambda cfg: []):
            app = App(self.cfg, headless=True)
        return [s.id for s in app.shelves if s.system]

    def test_launchers_not_installed_never_show(self):
        ids = self.shelves({})   # "Show empty systems" on
        self.assertFalse({"steam", "epic", "minecraft"} & set(ids))
        self.assertIn("gc", ids)          # an empty console still shows with the setting on
        self.assertIn("gba", ids)

    def test_installed_launcher_with_no_games_is_just_empty(self):
        self.assertIn("epic", self.shelves({}, installed={"epic"}))                       # setting on
        self.assertNotIn("epic", self.shelves({}, installed={"epic"}, show_empty=False))  # default

    def test_a_launcher_with_games_shows(self):
        from cartshelf.library import LinkGame
        from cartshelf.systems import PC_SYSTEMS
        mc = next(s for s in PC_SYSTEMS if s.id == "minecraft")
        ids = self.shelves({"minecraft": [LinkGame(mc, Path("x"), "Minecraft", None, "minecraft:launcher",
                                                   uri="shell:AppsFolder\\x!Minecraft")]},
                           installed={"minecraft"}, show_empty=False)
        self.assertIn("minecraft", ids)
        self.assertNotIn("steam", ids)


class VisibleSystemsTests(unittest.TestCase):
    def test_only_installed_launchers_stay(self):
        from cartshelf import systems
        ids = [s.id for s in pc.visible_systems(systems.for_build("pc"), installed={"steam"})]
        self.assertIn("steam", ids)
        self.assertFalse({"epic", "minecraft"} & set(ids))
        self.assertIn("gc", ids)


if __name__ == "__main__":
    unittest.main()
