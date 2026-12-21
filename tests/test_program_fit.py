"""A program's own picture on a cart other than the Deck (owner's pick C, 2026-11-24): a thin strip cut fills the label, else the whole picture on its own
colours; a disc: above the hub; a logo on plain paper; never more than twice its own pixels. Nothing else changes."""
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art, label_fit as lf, library, scale, shapes  # noqa: E402
from cartshelf.config import PROJECT_ROOT  # noqa: E402
from cartshelf.pc import custom  # noqa: E402

EDGE = (250, 20, 30)


def picture(w, h, edge=EDGE, fill=(40, 120, 90)):
    """A frame of EDGE round the whole picture: cut off = gone."""
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill((*edge, 255))
    t = max(2, min(w, h) // 12)
    s.fill((*fill, 255), (t, t, w - 2 * t, h - 2 * t))
    return s


def logo(w=600, h=200, colour=(240, 240, 250)):
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.ellipse(s, (*colour, 255), (w // 10, h // 4, w * 8 // 10, h // 2), h // 12)
    s.fill((*colour, 255), (w // 4, h // 2 - h // 20, w // 2, h // 10))
    return s


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        pygame.init()
        self.addCleanup(pygame.quit)
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        scale.set_scale(1.0, scale.OLD)                     # the handheld's sizes, whatever a test before left (2026-11-28: a PC test's 1.5x)
        pygame.display.set_mode((720, 480))
        self.addCleanup(art.set_cart_dirs, list(art._cart_dirs))
        art.set_cart_dirs([PROJECT_ROOT / "assets" / "carts"])
        self.data = self.base / "data"
        exe = self.base / "Moss Lantern.exe"
        exe.write_bytes(b"MZ")
        p = mock.patch.object(custom, "program_icon", lambda path: pygame.Surface((64, 64), pygame.SRCALPHA))
        p.start()
        self.addCleanup(p.stop)
        self.key = custom.add_program(self.data, None, exe)

    def game(self, surf=None, name="mine.png"):
        if surf is not None:
            path = self.base / name
            pygame.image.save(surf, str(path))
            custom.set_picture(self.data, self.key, path)
        return next(iter(custom.games(self.data).values()))[0]

    def label(self, game, media, times=1):
        kind, path = game.label_kind, game.label
        w, h = art.label_size(media, art.BASE_H * times)
        return art.image_label(path, w, h, game.system.id, art.fit_spec(game, kind, path, media))

    def spec(self, media, raw="x"):
        ring = art.WINDOWS.get(media) or art.RINGS.get(media)
        return lf.Program(raw, art.label_size(media, art.BASE_H)[0], [v * 0.497 / ring[1] for v in ring] if ring else None)

    def edge(self, s):
        """The box of the frame's colour."""
        rects = pygame.mask.from_threshold(s, EDGE, (60, 60, 60, 255)).get_bounding_rects()
        return rects[0].unionall(rects[1:]) if rects else None


class Rules(Base):
    SIZES = ((920, 430), (1600, 400), (300, 700), (500, 500), (640, 480), (2000, 200))

    def medias(self):
        return [m for m, _ in shapes.choices() if m != "port"]

    def test_whole_or_a_thin_strip_cut(self):
        for media in self.medias():
            w, h = art.label_size(media)
            for size in self.SIZES:
                spec = self.spec(media)
                if spec.ring and size[0] <= size[1] * lf.PROGRAM_WIDE:
                    continue                                                               # it fills the disc (OnADisc)
                out = lf.fit(picture(*size), w, h, "", spec)
                self.assertEqual(out.get_size(), (w, h))
                box = self.edge(out)
                aspect = size[0] / size[1]
                if not spec.ring and lf.mismatch(size, w / h) <= lf.PROGRAM_CROP:
                    kept = min((w / h) / aspect, aspect / (w / h))
                    self.assertGreaterEqual(kept, 1 / lf.PROGRAM_CROP - 1e-6)
                    self.assertTrue(abs(box.w - w) <= 2 or abs(box.h - h) <= 2, (media, size, box))              # no ground at its sides
                    self.assertTrue(all(abs(a - b) <= 4 for a, b in zip(out.get_at((w // 2, h // 2))[:3], (40, 120, 90))))
                else:
                    self.assertLessEqual(abs(box.w - box.h * aspect), 3 + 3 * aspect, (media, size, box))          # its own shape: nothing cut
                    if not spec.ring:
                        self.assertTrue(abs(box.w - w) <= 2 or abs(box.h - h) <= 2, (media, size, box, (w, h)))     # over the whole width or height

    def test_on_a_disc_it_is_clear_of_the_hub_and_the_rim(self):
        for media in [m for m in self.medias() if m in art.RINGS or m in art.WINDOWS]:
            w, h = art.label_size(media)
            hub, rim = self.spec(media).ring
            for size in [s for s in self.SIZES if s[0] > s[1] * lf.PROGRAM_WIDE]:              # (the others fill it: OnADisc)
                box = self.edge(lf.fit(picture(*size), w, h, "", self.spec(media)))
                self.assertLessEqual(box.bottom, h / 2 - hub * w + 1, (media, size))
                for x in (box.left, box.right):
                    self.assertLess(math.hypot(x - w / 2, box.top - h / 2), rim * w + 1.5, (media, size))

    def test_a_small_picture_is_not_blown_up(self):
        for media in self.medias():
            for size in ((24, 24), (48, 20), (20, 48)):
                for times in (1, 2):
                    w, h = art.label_size(media, art.BASE_H * times)
                    out = lf.fit(picture(*size), w, h, "", self.spec(media))
                    box = self.edge(out)
                    self.assertLessEqual(box.w, size[0] * lf.PROGRAM_MOST * times * 1.06 + 2, (media, size, times))

    def test_the_same_look_at_every_size(self):
        """The decisions don't change with the Games size (at twice the size everything is twice as large)."""
        for media in ("snes", "nes", "gba", "hucard", "disc"):
            for size in ((60, 40), (150, 70), (920, 430)):
                w, h = art.label_size(media)
                one = self.edge(lf.fit(picture(*size), w, h, "", self.spec(media)))
                w2, h2 = 2 * w, 2 * h
                two = self.edge(lf.fit(picture(*size), w2, h2, "", self.spec(media)))
                for a, b in zip(one, two):
                    self.assertLessEqual(abs(2 * a - b), 6, (media, size, one, two))

    def test_the_ground_is_the_picture_s_own_colour(self):
        s = picture(1600, 300, edge=(30, 60, 200), fill=(30, 60, 200))
        w, h = art.label_size("nes")
        out = lf.fit(s, w, h, "", self.spec("nes"))
        for at in ((3, 3), (w - 4, h - 4)):
            r, g, b, al = out.get_at(at)
            self.assertEqual(al, 255)
            self.assertTrue(b > g > r, (at, (r, g, b)))

    def test_a_logo_is_whole_on_plain_paper_it_stands_out_from(self):
        for colour, paper in (((240, 240, 250), lf.ICON_PAPER), ((20, 24, 30), lf.LIGHT_PAPER)):
            for media in ("snes", "nes", "gba", "disc"):
                w, h = art.label_size(media)
                out = lf.fit(logo(colour=colour), w, h, "", self.spec(media))
                self.assertEqual(out.get_at((w // 2, h - 3))[:3], paper, media)
                box = pygame.mask.from_threshold(out, colour, (40, 40, 40, 255)).get_bounding_rects()
                box = box[0].unionall(box[1:])
                self.assertTrue(pygame.Rect(0, 0, w, h).contains(box))
                self.assertLess(abs(box.w / box.h - 480 / 100), 0.9, (media, box))         # its seen part: 480 x 100

    def test_odd_pictures(self):
        for s in (pygame.Surface((10, 10), pygame.SRCALPHA), picture(1, 1), picture(400, 1), picture(1, 400), picture(5000, 40)):
            for media in ("snes", "disc", "umd", "nes"):
                w, h = art.label_size(media)
                self.assertEqual(lf.fit(s, w, h, "", self.spec(media)).get_size(), (w, h))


class OnADisc(Base):
    """Owner, 2026-11-24: a tall cover on a disc as it was, the hub over its middle; 2026-11-25: a square or nearly square picture whole, as large as
    the circle takes, the hub over its middle, its own colours round it (pick B)."""
    def made(self, surf, media):
        """(the label, the one it was before: the Deck's label as it is)."""
        g = self.game(surf)
        w, h = art.label_size(media)
        self.assertIsInstance(art.fit_spec(g, "alt", g.label, media), lf.Program)
        return self.label(g, media), art.image_label(g.label, w, h, g.system.id, lf.EXACT)

    def same(self, a, b):
        return pygame.image.tobytes(a, "RGBA") == pygame.image.tobytes(b, "RGBA")

    def discs(self):
        return [m for m, _ in shapes.choices() if m in art.RINGS or m in art.WINDOWS]

    def test_tall_covers_are_as_before(self):
        self.assertTrue({"disc", "gcdisc"} <= set(self.discs()))
        for size in ((400, 500), (600, 860), (600, 900), (300, 1000)):
            for media in self.discs():
                got, before = self.made(picture(*size), media)
                self.assertTrue(self.same(got, before), (size, media))

    def test_square_and_nearly_square_ones_are_whole_round_the_hub(self):
        for size in ((500, 500), (500, 620), (620, 500), (500, 400)):
            for media in self.discs():
                got, before = self.made(picture(*size), media)
                w, h = art.label_size(media)
                box = self.edge(got)
                rim = self.spec(media).ring[1] * w
                self.assertLess(abs(box.w / box.h - size[0] / size[1]), 0.03, (size, media, box))                       # its own shape: nothing cut
                for x, y in (box.topleft, box.topright, box.bottomleft, box.bottomright):
                    self.assertLess(abs(math.hypot(x - w / 2, y - h / 2) - rim), 3, (size, media, box))                  # its corners at the rim
                self.assertLess(abs(box.centerx - w / 2) + abs(box.centery - h / 2), 3, (size, media))
                self.assertEqual(got.get_at((2, 2))[3], 255)
                self.assertFalse(self.same(got, before))

    def test_wide_ones_are_above_the_hub(self):
        for size in ((640, 480), (500, 399), (920, 430)):
            for media in self.discs():
                got, before = self.made(picture(*size), media)
                w, h = art.label_size(media)
                self.assertFalse(self.same(got, before), (size, media))
                self.assertLessEqual(self.edge(got).bottom, h / 2 - self.spec(media).ring[0] * w + 1, (size, media))

    def test_logos_and_small_ones_are_not_covers(self):
        for surf in (pygame.transform.rotate(logo(), 90), picture(30, 44)):
            for media in self.discs():
                got, before = self.made(surf, media)
                self.assertFalse(self.same(got, before), (surf.get_size(), media))

    def test_on_carts_nothing_of_it(self):
        for media in ("snes", "nes", "n64", "gba", "hucard"):
            w, h = art.label_size(media)
            self.assertFalse(lf.tall_on_disc(picture(600, 860), w, h, self.spec(media)), media)

    def test_the_same_choice_at_every_size(self):
        for size in ((600, 860), (500, 620), (100, 130), (60, 90), (40, 60)):
            got = {lf.tall_on_disc(picture(*size), *art.label_size("disc", art.BASE_H * t), self.spec("disc")) for t in (1, 2)}
            self.assertEqual(len(got), 1, size)


class WhoHasIt(Base):
    def test_a_program_s_own_picture_on_other_carts(self):
        g = self.game(picture(920, 430))
        self.assertEqual(g.label_kind, "alt")
        for media in ("snes", "nes", "gba", "disc"):
            spec = art.fit_spec(g, "alt", g.label, media)
            self.assertIsInstance(spec, lf.Program)
            self.assertEqual(Path(spec.raw).name, "mine.png")
        self.assertEqual(art.fit_spec(g, "alt", g.label, "port"), lf.EXACT)               # the Deck: as before
        box = self.edge(self.label(g, "gba"))
        self.assertGreater(box.w, art.label_size("gba")[0] - 4)                           # (its title was cut off and it sat small)

    def test_icons_and_other_games_as_before(self):
        g = self.game()
        self.assertEqual(g.label_kind, "icon")
        self.assertIsInstance(art.fit_spec(g, "icon", g.label, "snes"), lf.Icon)
        store = SimpleNamespace(system=SimpleNamespace(id="steam"), choices=(("alt", Path("a.png")), ("raw", Path("b.png"))), key="steam:1")
        rom = SimpleNamespace(system=SimpleNamespace(id="snes"), choices=(("alt", Path("a.png")),), key="snes:x")
        for game in (store, rom):
            for media in art.MEDIA:
                self.assertEqual(art.fit_spec(game, "alt", Path("a.png"), media), lf.EXACT, media)
        for kind in library.PICTURE_KINDS + ("cover", "text", "hero", "logo"):
            if kind != "alt":
                for media in art.MEDIA:
                    self.assertNotIsInstance(art.fit_spec(rom, kind, Path("a.png"), media), lf.Program, (kind, media))

    def test_another_picture_of_the_program_is_not_its_own(self):
        g = self.game(picture(920, 430))
        self.assertEqual(art.fit_spec(g, "alt", Path("other.png"), "snes"), lf.EXACT)

    def test_the_picture_is_gone_the_kept_one_stays(self):
        g = self.game(picture(920, 430))
        (self.base / "mine.png").unlink()
        with self.assertLogs("cartshelf.art", "WARNING"):
            self.assertIsNotNone(self.label(g, "snes"))
        again = self.game()                                                                # at the next start: as before this
        self.assertEqual((again.label_kind, art.fit_spec(again, "alt", again.label, "snes")), ("alt", lf.EXACT))

    def test_nothing_stored_changes(self):
        g = self.game(picture(920, 430))
        before = {p.name: p.read_bytes() for p in self.data.rglob("*") if p.is_file()}
        for media, _ in shapes.choices():
            self.label(g, media)
        self.assertEqual({p.name: p.read_bytes() for p in self.data.rglob("*") if p.is_file()}, before)

    def test_the_kept_label_s_key(self):
        """A changed picture, another shape, a disc: other keys; the same again: the same."""
        g = self.game(picture(920, 430))
        keys = {m: repr(art.fit_spec(g, "alt", g.label, m)) for m in ("snes", "nes", "gba", "disc", "umd")}   # gcdisc = disc's ring (2026-12-19)
        self.assertEqual(len(set(keys.values())), 5)
        self.assertEqual(keys["snes"], repr(art.fit_spec(g, "alt", g.label, "snes")))
        self.assertEqual(hash(art.fit_spec(g, "alt", g.label, "snes")), hash(art.fit_spec(g, "alt", g.label, "snes")))
        g = self.game(picture(500, 500))
        self.assertNotEqual(keys["snes"], repr(art.fit_spec(g, "alt", g.label, "snes")))

    def test_on_the_shelf_and_in_the_editor_s_grid_the_same(self):
        g = self.game(picture(920, 430))
        cache = art.ArtCache(theme=None, cache_dir=self.base / "labels")
        g.system = SimpleNamespace(id=g.system.id, media="snes", short="APP", name="Programs")
        args = cache._label_args(g)
        self.assertIsInstance(args[4], lf.Program)
        kept = cache._label(*args)
        self.assertEqual(pygame.image.tobytes(kept, "RGBA"), pygame.image.tobytes(self.label(g, "snes"), "RGBA"))
        self.assertTrue(cache.cache_path(*args).is_file())
        with mock.patch.object(art, "image_label", side_effect=AssertionError("made again")):
            self.assertEqual(pygame.image.tobytes(cache._label(*args), "RGBA"), pygame.image.tobytes(kept, "RGBA"))


if __name__ == "__main__":
    unittest.main()
