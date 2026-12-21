"""SNES / Super Famicom / NES 3D carts (0.9.17): lit shells, sticker light, turn thickness, and the SNES region shell."""
import os
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import art, shapes, tilt3d  # noqa: E402
from cartshelf.library import Game  # noqa: E402
from cartshelf.systems import BY_ID  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


def game(name, folder="snes"):
    return Game(BY_ID["snes"], Path("/userdata/roms") / folder / name, name, None, "snes:" + name)


class RegionShellTests(unittest.TestCase):
    def test_europe_and_japan_get_the_super_famicom_shell(self):
        for name in ("Super Metroid (Europe).sfc", "Super Mario World (Japan).sfc", "Zelda (E) [!].smc",
                     "Gradius III (J).smc", "Mario Kart (Germany).sfc", "Stunt Race FX (Australia).sfc"):
            self.assertEqual(shapes.region_shape(game(name)), "sfc", name)

    def test_usa_stays_the_us_cart(self):
        for name in ("Super Metroid (USA).sfc", "Chrono Trigger (U) [!].smc", "Tetris (USA, Europe).sfc",
                     "Homebrew.sfc", "Something (World) (En,Fr,De).sfc", "Game (Rev A).sfc", "Game (JU).sfc"):
            self.assertIsNone(shapes.region_shape(game(name)), name)

    def test_the_sfc_folder_is_super_famicom(self):
        self.assertEqual(shapes.region_shape(game("Rockman X.sfc", "sfc")), "sfc")

    def test_apply_gives_the_shell_and_keeps_the_system(self):
        eu, us = game("A (Europe).sfc"), game("B (USA).sfc")
        lib = {"snes": [eu, us]}
        self.assertEqual(shapes.apply(None, lib), 1)
        self.assertEqual(eu.system.media, "sfc")
        self.assertEqual(eu.system.id, "snes")
        self.assertIs(us.system, BY_ID["snes"])
        self.assertEqual(shapes.apply(None, lib), 0)          # a rescan changes nothing more


class LitShellTests(unittest.TestCase):
    def test_lit_pictures_and_thickness(self):
        for media in ("snes", "sfc", "nes"):
            self.assertIn(media, art.MEDIA)
            self.assertTrue(tilt3d.wanted(media))
            for name in (f"{media}.png", f"{media}.over.png"):
                self.assertTrue((REPO / "assets" / "carts" / name).is_file(), name)
        self.assertTrue((REPO / "assets" / "shells" / "sfc.json").is_file())

    def test_the_nes_label_shows_through_its_sticker_light(self):
        pygame.init()
        over = pygame.image.load(str(REPO / "assets" / "carts" / "nes.over.png"))
        w, h = over.get_size()
        self.assertLess(over.get_at((int(w * 0.62), int(h * 0.3))).a, 128)   # mid-label: light only, the label shows


class MetalTests(unittest.TestCase):
    def test_big_carts_get_the_studio_reflection_and_gba_keeps_its_look(self):
        from cartshelf import shell_finish
        self.assertEqual(set(shell_finish.ENVIRONMENT), {"snes", "sfc", "nes"})
        pygame.init()
        img = pygame.Surface((60, 40), pygame.SRCALPHA)
        img.fill((150, 150, 150, 255))
        plain = shell_finish.metal(img.copy(), img, (200, 40, 40), "gba")
        self.assertEqual(pygame.image.tobytes(plain, "RGBA"), pygame.image.tobytes(shell_finish.metal(img.copy(), img, (200, 40, 40)), "RGBA"))
        sfc = shell_finish.metal(img.copy(), img, (200, 40, 40), "sfc")
        rows = [sfc.get_at((30, y))[0] for y in range(40)]
        self.assertGreater(max(rows) - min(rows), 80)        # bright sky, dark horizon band: reads as metal, not as Glossy


if __name__ == "__main__":
    unittest.main()
