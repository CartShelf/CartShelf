"""#28, step 1: Matte (the saved "solid"), Glossy, Clear with a board, Glitter; the parts of a cart that aren't shell stay as drawn."""
import os
import re
import subprocess
import sys
import unittest
import zlib
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import art, shell_finish as sf, shells, studio  # noqa: E402

BLUE = (47, 111, 216)
H = 120


def blank(media):
    img, (x, y, w, h), _ = art.template(media)
    size = (round(H * img.get_width() / img.get_height()), H)
    return pygame.transform.smoothscale(img, size), pygame.Rect(int(x * size[0]), int(y * H), int(w * size[0]), int(h * H))


def raw(s):
    return pygame.image.tobytes(s, "RGBA")


SPECKS = """
import hashlib, os
os.environ["SDL_VIDEODRIVER"] = os.environ["SDL_AUDIODRIVER"] = "dummy"
import pygame
pygame.init(); pygame.display.set_mode((10, 10))
from cartshelf import art
out = []
for media in sorted(art.MEDIA):
    for height in (120, 260):
        s = art.render_media(media, None, "A title", "X", height, ((40, 90, 200), "glitter"))
        out.append(hashlib.md5(pygame.image.tostring(s, "RGBA")).hexdigest())
print(len(out), hashlib.md5("".join(out).encode()).hexdigest())
"""


class SameSpecks(unittest.TestCase):
    def test_every_start_draws_the_same_glitter(self):
        """Owner's carts, 2026-11-23: the specks lay elsewhere after each start."""
        said = []
        for seed in ("1", "2", "random"):
            p = subprocess.run([sys.executable, "-c", SPECKS], cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True,
                               env={**os.environ, "PYTHONHASHSEED": seed}, timeout=120)
            self.assertEqual(p.returncode, 0, p.stderr[-1500:])
            said.append(p.stdout.strip().splitlines()[-1])
        self.assertGreater(int(said[0].split()[0]), 30)
        self.assertEqual(len(set(said)), 1, said)

    def test_the_seed_itself(self):
        self.assertEqual((shells.seed_of("gba"), shells.seed_of("nes")), (zlib.crc32(b"gba") & 0xFFFF, zlib.crc32(b"nes") & 0xFFFF))
        seeds = {shells.seed_of(m) for m in art.MEDIA}
        self.assertEqual(len(seeds), len(art.MEDIA))             # each shape its own

    def test_nothing_is_drawn_by_pythons_hash(self):
        root = Path(__file__).resolve().parent.parent / "cartshelf"
        found = [f"{p.name}:{n}" for p in root.rglob("*.py") for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
                 if re.search(r"seed\s*=\s*hash\(|Random\(hash\(", line)]
        self.assertEqual(found, [])


class FinishTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        art.reset_fonts()                      # (an earlier test may have quit pygame: dead fonts)
        for d in (sf._boards, sf._plain, shells.SHELLS.items):
            d.clear()

    def tint(self, media, finish, colour=BLUE):
        img, rect = blank(media)
        return img, shells.tint(img, colour, finish, rect, 3, media)

    def test_matte_is_the_old_solid(self):
        for media in ("n64", "gba", "nes", "snes", "cd", "port"):
            img, out = self.tint(media, "solid")
            self.assertEqual(raw(out), raw(shells._coloured(img, BLUE, blank(media)[1])), media)

    def test_the_names(self):
        self.assertEqual(dict(shells.FINISHES)["solid"], "Matte")
        self.assertEqual(studio.FINISH_ORDER, [k for k, _ in shells.FINISHES[1:]])

    def test_kept_parts_stay_as_drawn(self):
        for media, parts in sf.KEEP_PARTS.items():
            for finish in studio.FINISH_ORDER:
                img, out = self.tint(media, finish)
                w, h = img.get_size()
                for x, y, pw, ph, rad in parts:
                    for fx in (.2, .5, .8):
                        for fy in (.2, .5, .8):
                            at = (round((x + pw * fx) * w), round((y + ph * fy) * h))
                            if img.get_at(at).a >= 253:
                                a, b = img.get_at(at), out.get_at(at)
                                self.assertLessEqual(max(abs(a[k] - b[k]) for k in range(3)), 3, (media, finish, at))
                                self.assertGreaterEqual(b.a, 253)

    def test_a_kept_part_doesnt_darken_the_shell(self):
        img, rect = blank("md")
        with mock.patch.dict(sf.KEEP_PARTS, clear=True):
            before = shells.tint(img, BLUE, "solid", rect, 3, "md")
        sf._plain.clear()
        after = shells.tint(img, BLUE, "solid", rect, 3, "md")
        self.assertNotEqual(raw(before), raw(after))

    def test_only_clear_is_see_through(self):
        for media in art.MEDIA:
            if not art.template(media):
                continue
            for finish in ("solid", "glossy", "glitter", "clear"):
                img, out = self.tint(media, finish)
                w, h = img.get_size()
                whole = [(x, y) for x in range(0, w, 3) for y in range(0, h, 3) if img.get_at((x, y)).a >= 250]
                low = min(out.get_at(p).a for p in whole)
                if finish == "clear":
                    self.assertLess(low, 235, media)
                else:
                    self.assertGreaterEqual(low, 250, (media, finish))
                out_of = [(x, y) for x in range(0, w, 3) for y in range(0, h, 3) if img.get_at((x, y)).a == 0]
                self.assertFalse([p for p in out_of if out.get_at(p).a > 0], (media, finish))

    def test_glossy_is_light_above_and_deep_below(self):
        img, rect = blank("gba")
        matte, gloss = (shells.tint(img, BLUE, f, rect, 3, "gba") for f in ("solid", "glossy"))
        x = img.get_width() // 2
        self.assertGreater(sum(gloss.get_at((x, 8))[:3]), sum(matte.get_at((x, 8))[:3]))
        y = int(H * .72)
        self.assertLess(sum(gloss.get_at((x, y))[:3]), sum(matte.get_at((x, y))[:3]))

    def test_boards(self):
        self.assertIs(sf.cart_board(90, 60), sf.cart_board(90, 60))
        for size in ((1, 1), (4, 3), (12, 200), (300, 5)):
            self.assertEqual(sf.cart_board(*size).get_size(), size)
        with mock.patch.object(sf, "clear", side_effect=AssertionError):
            for media in sf.NO_BOARD:
                if art.template(media):
                    self.tint(media, "clear")
        for k in range(20):
            sf.cart_board(20 + k, 30)
        self.assertLessEqual(len(sf._boards), 6)

    def test_every_cart_is_drawn_in_every_finish(self):
        for media in art.MEDIA:
            for finish in studio.FINISH_ORDER:
                s = art.render_media(media, None, "Amber Coast", "x", 80, (BLUE, finish))
                self.assertEqual(s.get_height(), 80)

    def test_where_the_alpha_is_spoiled(self):
        good = {f: self.tint("gba", f)[1] for f in studio.FINISH_ORDER}
        real = shells._grey

        def bad(img):
            out = real(img)
            for y in range(out.get_height()):
                for x in range(1, out.get_width(), 2):
                    r, g, b, a = out.get_at((x, y))
                    out.set_at((x, y), (r, g, b, min(a, r)))
            return out
        was = shells._alpha_kept[0]
        try:
            shells._alpha_kept[0] = None
            with mock.patch.object(shells, "_grey", bad):
                for f, want in good.items():
                    a, b = raw(want), raw(self.tint("gba", f)[1])
                    self.assertLessEqual(max(abs(x - y) for x, y in zip(a, b)), 3, f)
        finally:
            shells._alpha_kept[0] = was


if __name__ == "__main__":
    unittest.main()
