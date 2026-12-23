"""Pictures that look the same are one in the poster picker (looks.py, 2026-12-22): another file, scan or size of a cover, not another cover."""
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as N

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import looks, poster_pick  # noqa: E402


def cover(n, w=300, h=300, fine=9):
    """A made-up box: soft shapes of its own."""
    rnd, small = random.Random(n), pygame.Surface((fine, fine), 0, 24)
    for x in range(fine):
        for y in range(fine):
            small.set_at((x, y), [rnd.randrange(30, 220) for _ in range(3)])
    return pygame.transform.smoothscale(small, (w, h))


def lighter(s, by=20):
    s = s.copy()
    s.fill((by, by, by), special_flags=pygame.BLEND_RGB_ADD)
    return s


def trimmed(s, k):
    w, h = s.get_size()
    return s.subsurface((round(w * k), round(h * k), w - 2 * round(w * k), h - 2 * round(h * k)))


def cut(s, left=0.0, top=0.0, right=0.0, bottom=0.0):
    w, h = s.get_size()
    return s.subsurface((round(w * left), round(h * top), round(w * (1 - left - right)), round(h * (1 - top - bottom))))


def faded(s):
    """Another scan: paler, less contrast, a cast of its own."""
    s = s.copy()
    s.fill((150, 165, 140), special_flags=pygame.BLEND_RGB_MULT)
    s.fill((70, 60, 85), special_flags=pygame.BLEND_RGB_ADD)
    return s


class LooksTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def save(self, name, s):
        p = self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        pygame.image.save(s, str(p))
        return p

    def test_another_file_of_a_cover_is_the_same_another_cover_is_not(self):
        a = cover(1)
        seen = looks.Looks()
        self.assertTrue(seen.new_file(self.save("a.png", a)))
        for name, s in (("jpg.jpg", a), ("small.png", pygame.transform.smoothscale(a, (140, 140))), ("light.png", lighter(a)),
                        ("trim.png", trimmed(a, 0.02)), ("trim4.png", trimmed(a, 0.04))):
            self.assertFalse(seen.new_file(self.save(name, s)), name)
        for n in range(2, 12):
            self.assertTrue(seen.new_file(self.save(f"{n}.png", cover(n))), n)

    def test_a_scan_with_other_colours_or_one_edge_cut_is_the_same(self):
        """SP 5 (2026-12-22): a faded and a colourful scan of one cover were both offered."""
        for n in range(20, 28):
            a, seen = cover(n), looks.Looks()
            self.assertTrue(seen.new_file(self.save(f"{n}.png", a)))
            for name, s in (("faded", faded(a)), ("left", cut(a, left=0.03)), ("bottom", cut(a, bottom=0.03)),
                            ("faded and cut", cut(faded(a), top=0.03, bottom=0.03))):
                self.assertFalse(seen.new_file(self.save(f"{n} {name}.png", s)), (n, name))

    def test_the_same_drawing_in_another_frame_is_the_same(self):
        """SP 5 (2026-12-22): one drawing with a black band and with a yellow one, for two regions, was offered twice."""
        for n in range(40, 48):
            boxes = []
            for band, badge in (((0, 0, 0), (200, 30, 30)), ((250, 230, 20), (240, 240, 240))):
                b = cover(n, fine=14)
                b.fill(band, (260, 0, 40, 300))
                b.fill(band, (0, 260, 300, 40))
                b.fill(badge, (10, 230, 40, 40))
                boxes.append(b)
            seen = looks.Looks()
            self.assertTrue(seen.new_file(self.save(f"{n}us.png", boxes[0])))
            self.assertFalse(seen.new_file(self.save(f"{n}eu.png", boxes[1])), n)

    def test_other_drawings_in_the_same_frame_are_two(self):
        seen = looks.Looks()
        for n in range(50, 60):
            b = cover(n, fine=14)
            b.fill((190, 190, 195), (0, 0, 45, 300))
            b.fill((0, 0, 0), (0, 262, 300, 38))
            self.assertTrue(seen.new_file(self.save(f"{n}.png", b)), n)

    def test_a_cover_with_most_of_it_drawn_anew_is_another(self):
        for n in range(30, 38):
            a, seen = cover(n, fine=14), looks.Looks()
            b = a.copy()
            b.blit(cover(n + 100, fine=14), (0, 100), (0, 100, 300, 200))
            self.assertTrue(seen.new_file(self.save(f"{n}.png", a)) and seen.new_file(self.save(f"{n}b.png", b)), n)

    def test_plain_dark_and_plain_light_are_two(self):
        seen, s = looks.Looks(), pygame.Surface((50, 50), 0, 24)
        for n, grey in enumerate((10, 240)):
            s.fill((grey,) * 3)
            self.assertTrue(seen.new_file(self.save(f"plain{n}.png", s)))

    def test_a_file_is_opened_once(self):
        p = self.save("a.png", cover(3))
        self.assertTrue(looks.Looks().new_file(p))
        was = looks.Looks._thumb
        self.addCleanup(setattr, looks.Looks, "_thumb", was)
        looks.Looks._thumb = None
        self.assertTrue(looks.Looks().new_file(p))

    def test_one_that_cannot_be_told_stays(self):
        p = self.dir / "broken.png"
        p.write_bytes(b"no picture")
        seen = looks.Looks()
        self.assertTrue(seen.new_file(p) and seen.new_file(p) and seen.new_file(self.dir / "gone.png"))

    def test_the_picker_shows_own_kept_and_fetched_copies_of_a_cover_once(self):
        a = cover(5)
        own = self.save("boxart/x.png", a)
        game = N(key="gba:x.gba", title="X", label=str(own), choices=[("art", str(self.save("boxart/x2.jpg", lighter(a, 10))))])
        self.save(f"posters/{poster_pick._safe(game.key)}-box-2D~us.png", trimmed(a, 0.02))
        got = poster_pick.fetch_dir(self.dir, game.key)
        self.save(str((got / "box-2D~eu.png").relative_to(self.dir)), pygame.transform.smoothscale(a, (200, 200)))
        other = self.save(str((got / "box-2D~jp.png").relative_to(self.dir)), cover(6))
        pics, ok = poster_pick.candidates(game, "", self.dir)
        self.assertTrue(ok)
        self.assertEqual([p for _name, p, _where in pics], [str(own), str(other)])


if __name__ == "__main__":
    unittest.main()
