"""3D-looking Game Boy and Game Boy Color carts (0.9.17, 2026-12-21): lit pictures made by Shell Studio's lit.py from
their specs, turned on the shelf (CPU tilt3d or GPU gpu_carts) like the GBA cart."""
import json
import os
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import tilt3d  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MEDIA = ("gb", "gbc")


class GameBoy3D(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1))

    def test_they_turn_with_their_real_thickness(self):
        for m in MEDIA:
            self.assertTrue(tilt3d.wanted(m), m)
        self.assertAlmostEqual(tilt3d.MEDIA["gb"] * 57.0, 7.8)
        self.assertAlmostEqual(tilt3d.MEDIA["gbc"] * 57.0, 9.0)

    def test_lit_pictures_redraw_from_their_specs(self):
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        from shellstudio import lit, render
        for m in MEDIA:
            spec = render.load(ROOT / "assets" / "shells" / f"{m}.json")
            for name, fresh in ((f"{m}.png", lit.Cart3D(spec, None).face()), (f"{m}.over.png", lit.over_layer(spec))):
                disk = pygame.image.load(str(ROOT / "assets" / "carts" / name))
                self.assertEqual(disk.get_size(), fresh.get_size(), name)
                self.assertEqual(pygame.image.tobytes(disk, "RGBA"), pygame.image.tobytes(fresh, "RGBA"),
                                 f"{name}: re-export with python -m tools.shellstudio.lit {m}")

    def test_sticker_matches_the_shelf_label_area(self):
        carts = json.loads((ROOT / "assets" / "carts" / "carts.json").read_text(encoding="utf-8"))
        for m in MEDIA:
            over = pygame.image.load(str(ROOT / "assets" / "carts" / f"{m}.over.png"))
            w, h = over.get_size()
            box = over.get_bounding_rect()
            fx, fy, fw, fh = carts[m]["label"]
            self.assertLessEqual(abs(box.x - fx * w), 2, m)
            self.assertLessEqual(abs(box.y - fy * h), 2, m)
            self.assertLessEqual(abs(box.w - fw * w), 3, m)
            self.assertLessEqual(abs(box.h - fh * h), 3, m)

    def test_logos_are_our_own_swappable_files(self):
        for m, text in (("gb", "GAME BOY"), ("gbc", "GAME BOY COLOR")):
            logo = json.loads((ROOT / "assets" / "shells" / f"{m}.logo.json").read_text(encoding="utf-8"))
            self.assertEqual([w["text"] for w in logo["wording"]], [text])
            self.assertIn("own type", logo["_note"])


if __name__ == "__main__":
    unittest.main()
