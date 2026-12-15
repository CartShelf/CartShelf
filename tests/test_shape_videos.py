"""Video snaps on any cart shape (owner, 2026-11-22: "will the cart-shape picker make preview videos harder?"):
with every shape a Ports / PC game can take, the playing video sits inside that shape's label area exactly like
its art (carts: the label slot; the Deck shell: its window; discs: the ring between hub and
rim, the hub left showing; the UMD: its round window) and never spills outside the shell."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import anim, art, shapes, shelf_fx  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402

MAGENTA = (255, 0, 255)
BACK = (0, 40, 0)


class FakePlayer:
    behind = False

    def __init__(self, key, size=(320, 180)):
        self.key = key
        self._frame = pygame.Surface(size)
        self._frame.fill(MAGENTA)

    def frame(self):
        return self._frame

    def alpha(self, now):
        return 255


class ShapeVideoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "ports").mkdir(parents=True)
        (roms / "ports" / "Free Doom.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        self.app = App(load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True),
                       headless=True)
        self.game = self.app.library["ports"][0]

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def draw(self, media):
        """The game as `media` with a solid magenta video on it: (canvas, cart surface, its top-left)."""
        self.app.theme.cart_games[self.game.key] = {"shape": media}
        self.app.apply_shapes(everything=True)
        self.assertEqual(self.game.system.media, media)
        r = self.app.renderer
        c = pygame.Surface((720, 480))
        c.fill(BACK)
        st = {"x": 360.0, "h": 220.0, "zoom": 1.0, "lift": 0.0, "dim": False, "angle": 0.0, "squash": 1.0}
        floor = 400
        surf = r.art.get(self.game, st["h"] * st["zoom"])
        x, y = round(360 - surf.get_width() / 2), round(floor - st["h"] / 2 - surf.get_height() / 2)
        c.blit(surf, (x, y))
        shelf_fx._label_video(r, c, self.game, st, floor, FakePlayer(self.game.key), anim.kind_of(media))
        return c, surf, (x, y)

    def test_every_shape_plays_the_video_inside_its_shell(self):
        kinds = set()
        for media, _ in shapes.choices():
            with self.subTest(media=media):
                c, surf, (x, y) = self.draw(media)
                w, h = surf.get_size()
                inside = outside = 0
                xs, ys = [], []
                for py in range(c.get_height()):
                    for px in range(0, c.get_width(), 2):
                        if tuple(c.get_at((px, py)))[:3] != MAGENTA:
                            continue
                        xs.append(px)
                        ys.append(py)
                        sx, sy = px - x, py - y
                        if 0 <= sx < w and 0 <= sy < h and surf.get_at((sx, sy)).a > 0:
                            inside += 1
                        else:
                            outside += 1
                self.assertEqual(outside, 0, f"{media}: video outside the shell")
                self.assertGreater(inside, 50, f"{media}: no video drawn")
                kind = anim.kind_of(media)
                if kind != "disc":   # inside the shape's own label area: where its art is printed
                    fx, fy, fw, fh = art.template(media)[1]
                    area = pygame.Rect(round(x + fx * w), round(y + fy * h), round(fw * w), round(fh * h))
                    area = area.inflate(4, 4)       # the label's edge rounding (a pixel or two)
                    box = pygame.Rect(min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)
                    self.assertTrue(area.contains(box), f"{media}: video {box} outside the label area {area}")
                kinds.add(kind)
        self.assertEqual(kinds, {"cart", "disc"})       # the Deck is a cart since owner 2026-12-11 (only a plain icon is a "box")

    def test_a_disc_keeps_its_hub_and_rim(self):
        for media in [m for m, _ in shapes.choices() if anim.kind_of(m) == "disc"]:
            with self.subTest(media=media):
                c, surf, (x, y) = self.draw(media)
                w, h = surf.get_size()
                self.assertNotEqual(tuple(c.get_at((x + w // 2, y + h // 2)))[:3], MAGENTA)   # the hub
                inner, outer = art.RINGS.get(media, art.RINGS["disc"])
                ring = (inner + outer) / 2 * w
                self.assertEqual(tuple(c.get_at((round(x + w / 2 + ring), y + h // 2)))[:3], MAGENTA)

    def test_the_umd_plays_in_its_round_window(self):
        c, surf, (x, y) = self.draw("umd")
        w, h = surf.get_size()
        corners = [(x + w * 0.2, y + h * 0.2), (x + w * 0.8, y + h * 0.2)]
        rect_hits = [tuple(c.get_at((round(px), round(py))))[:3] == MAGENTA for px, py in corners]
        self.assertFalse(all(rect_hits))     # a round video, not a rectangle filling the window's box


if __name__ == "__main__":
    unittest.main()
