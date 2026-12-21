"""A program's icon on every cart shape (owner, 2026-11-23): always whole, never stretched, on discs above the hub.
Games' own pictures are never fitted this way. Made-up pictures only."""
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art, label_fit, library, shapes, studio  # noqa: E402
from cartshelf.config import PROJECT_ROOT  # noqa: E402
from cartshelf.pc import custom  # noqa: E402

RED = (235, 20, 20)
SHAPES = ((256, 256), (300, 100), (100, 300), (32, 32), (512, 400))


def block(w, h, colour=RED):
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill((*colour, 255))
    return s


def round_icon(n=64):
    s = pygame.Surface((n, n), pygame.SRCALPHA)
    pygame.draw.circle(s, (*RED, 255), (n // 2, n // 2), n // 2)
    return s


def red(surf):
    m = pygame.mask.from_threshold(surf, (*RED, 255), (70, 70, 70, 255))
    return m


class Base(unittest.TestCase):
    def setUp(self):
        pygame.init()
        pygame.display.set_mode((8, 8))
        art.set_cart_dirs([PROJECT_ROOT / "assets" / "carts"])
        self.addCleanup(pygame.quit)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def spec(self, media, kind="icon", choices=()):
        return art.fit_spec(SimpleNamespace(choices=choices), kind, "x.png", media)


class FitTests(Base):
    def test_whole_and_unstretched_in_every_shapes_label(self):
        for media, _ in shapes.choices():
            lw, lh = art.label_size(media)
            for iw, ih in SHAPES:
                out = label_fit.fit(block(iw, ih), lw, lh, "", self.spec(media))
                self.assertEqual(out.get_size(), (lw, lh), media)
                boxes = red(out).get_bounding_rects()
                self.assertEqual(len(boxes), 1, (media, iw, ih, boxes))
                r = boxes[0]
                self.assertTrue(pygame.Rect(1, 1, lw - 2, lh - 2).contains(r), (media, iw, ih, r))
                self.assertLessEqual(abs(r.w - r.h * iw / ih), 2 + 2 * iw / ih, (media, iw, ih, r))     # its own shape
                self.assertLessEqual(abs(r.centerx - lw / 2), 1.5, (media, r))
                if media not in art.DISC_MEDIA:
                    self.assertLessEqual(abs(r.centery - lh / 2), 1.5, (media, r))
                    pad = round(min(lw, lh) * label_fit.ICON_PAD)
                    self.assertTrue(r.w >= lw - 2 * pad - 3 or r.h >= lh - 2 * pad - 3, (media, r))     # as big as fits

    def test_the_whole_icon_survives_on_the_cart_itself(self):
        """Nothing hides it: not the hub, the hole, the rim or the window's edge."""
        for media, _ in shapes.choices():
            lw, lh = art.label_size(media)
            k = 1.0
            if media in art.DISC_MEDIA:
                k = (art.WINDOWS.get(media) or art.RINGS[media])[1] / 0.497      # the print is shrunk to the face
            for iw, ih in SHAPES:
                label = label_fit.fit(block(iw, ih), lw, lh, "", self.spec(media))
                cart = art.render_media(media, label, "T", "APP")
                want = red(label).count() * k * k
                r = red(label).get_bounding_rects()[0]
                edge = 2 * (r.w + r.h) * k                                        # a soft edge may cost a pixel all round
                self.assertGreaterEqual(red(cart).count(), want - edge, (media, iw, ih))

    def test_on_a_disc_it_is_above_the_hub_once(self):
        for media in art.DISC_MEDIA:
            w, h = art.label_size(media)
            hub, rim = self.spec(media)
            for iw, ih in SHAPES:
                r = label_fit.icon_room(w, h, iw / ih, (hub, rim))
                self.assertLess(r.bottom, h / 2 - hub * w, (media, r))
                for x in (r.left, r.right):
                    self.assertLess(math.hypot(x - w / 2, r.top - h / 2), rim * w, (media, r))
            self.assertAlmostEqual(rim, 0.497, 3)

    def test_the_background_is_plain_paper(self):
        out = label_fit.fit(round_icon(), 200, 100, "", self.spec("snes"))
        self.assertEqual(out.get_at((3, 3)), (*label_fit.ICON_PAPER, 255))
        self.assertEqual(label_fit.ICON_PAPER, custom.LABEL_BG)

    def test_see_through_edges_do_not_count(self):
        s = pygame.Surface((200, 200), pygame.SRCALPHA)
        s.fill((*RED, 255), (80, 80, 40, 40))
        self.assertEqual(red(label_fit.fit(s, 100, 100, "", self.spec("snes"))).get_bounding_rects()[0].w,
                         red(label_fit.fit(block(40, 40), 100, 100, "", self.spec("snes"))).get_bounding_rects()[0].w)

    def test_an_empty_or_one_pixel_picture_is_no_crash(self):
        for s in (pygame.Surface((10, 10), pygame.SRCALPHA), block(1, 1), block(400, 1), block(1, 400)):
            for media in ("snes", "disc", "umd", "nes"):
                lw, lh = art.label_size(media)
                self.assertEqual(label_fit.fit(s, lw, lh, "", self.spec(media)).get_size(), (lw, lh))

    def test_cache_keys_differ_per_ring(self):
        keys = {repr(self.spec(m)) for m in ("snes", "disc", "cd", "umd")}   # gcdisc = disc's ring since 2026-12-19
        self.assertEqual(len(keys), 4, keys)


class GamesUntouchedTests(Base):
    def test_no_other_kind_is_ever_fitted_as_an_icon(self):
        for media in art.MEDIA:
            for kind in library.PICTURE_KINDS + ("cover", "compose", "text", "hero", "logo", "logoart"):
                if kind != "icon":
                    self.assertNotIsInstance(self.spec(media, kind, (("logoart", "l.png"),)), label_fit.Icon, (media, kind))

    def test_the_other_specs_are_what_they_were(self):
        self.assertEqual(self.spec("snes", "label"), label_fit.WHOLE)
        self.assertEqual(self.spec("snes", "alt"), label_fit.EXACT)
        self.assertEqual(self.spec("snes", "cover"), label_fit.PORT_COVER)
        self.assertIsNone(self.spec("snes", "square"))

    def test_icon_is_the_last_picture_kind_and_has_a_name(self):
        self.assertEqual(library.PICTURE_KINDS[-1], "icon")
        self.assertIn("icon", studio.KIND_NAMES)

    def test_scanned_games_never_get_an_icon(self):
        """library's own scan has no way to make that kind: only pc/custom.py does."""
        src = Path(library.__file__).read_text(encoding="utf-8")
        self.assertEqual(src.count('("icon"'), 0)


class IconLikeTests(Base):
    def test_icons(self):
        self.assertTrue(label_fit.icon_like(round_icon()))
        rounded = pygame.Surface((100, 110), pygame.SRCALPHA)
        pygame.draw.rect(rounded, (*RED, 255), rounded.get_rect(), border_radius=20)
        self.assertTrue(label_fit.icon_like(rounded))

    def test_not_icons(self):
        self.assertFalse(label_fit.icon_like(block(64, 64)))            # a square photo or cover
        self.assertFalse(label_fit.icon_like(block(600, 900)))
        wide = pygame.Surface((300, 100), pygame.SRCALPHA)
        pygame.draw.ellipse(wide, (*RED, 255), wide.get_rect())
        self.assertFalse(label_fit.icon_like(wide))                     # see-through, but a logo's shape
        self.assertFalse(label_fit.icon_like(block(1, 1)))
        self.assertFalse(label_fit.icon_like(pygame.Surface((40, 40))))  # no see-through at all


class ProgramTests(Base):
    def setUp(self):
        super().setUp()
        self.data = self.base / "data"
        self.exe = self.base / "Paint Box.exe"
        self.exe.write_bytes(b"MZ")
        self.icon = round_icon(256)
        p = mock.patch.object(custom, "program_icon", lambda path: self.icon)
        p.start()
        self.addCleanup(p.stop)
        self.key = custom.add_program(self.data, None, self.exe)
        self.cache = self.data / "cache" / "custom_labels"

    def game(self):
        return next(iter(custom.games(self.data).values()))[0]

    def own(self, surf, name="mine.png"):
        path = self.base / name
        pygame.image.save(surf, str(path))
        custom.set_picture(self.data, self.key, path)
        return self.game()

    def test_a_programs_icon_is_kept_whole_as_an_icon(self):
        g = self.game()
        self.assertEqual((g.label_kind, g.choices), ("icon", (("icon", g.label),)))
        self.assertEqual(pygame.image.load(str(g.label)).get_size(), (256, 256))
        self.assertEqual(art.label_choice(None, g), ("icon", g.label))

    def test_a_wide_program_icon_too(self):
        self.icon = block(300, 100)
        self.assertEqual(self.game().label_kind, "icon")

    def test_own_icon_like_picture(self):
        self.assertEqual(self.own(round_icon(128)).label_kind, "icon")

    def test_own_photo_stays_as_it_was(self):
        g = self.own(block(300, 200))
        self.assertEqual(g.label_kind, "alt")
        self.assertEqual(Path(g.label).name, "p1.png")
        want = custom.fit_inside(block(300, 200), (max(1, round(custom.LABEL_H * custom.label_shape())), custom.LABEL_H))
        got = pygame.image.load(str(g.label))
        self.assertEqual(pygame.image.tobytes(got, "RGBA"), pygame.image.tobytes(want, "RGBA"))

    def test_back_to_its_own_icon(self):
        self.own(block(300, 200))
        custom.set_picture(self.data, self.key, None)
        self.assertEqual(self.game().label_kind, "icon")

    def test_made_once(self):
        first = self.game().label.stat().st_mtime_ns
        with mock.patch.object(custom, "program_icon", side_effect=AssertionError("read again")):
            self.assertEqual(self.game().label.stat().st_mtime_ns, first)

    def test_a_picture_from_before_is_made_again_and_left_alone(self):
        """The old Deck-shaped picture keeps its file: a remembered library may still show it until the rescan."""
        st = self.exe.stat()
        self.cache.mkdir(parents=True)
        old = self.cache / "p1.png"
        pygame.image.save(block(40, 60), str(old))
        (self.cache / "p1.from").write_text(f"{self.exe}|{st.st_mtime_ns}|{st.st_size}", encoding="utf-8")
        before = old.read_bytes()
        g = self.game()
        self.assertEqual((g.label_kind, Path(g.label).name), ("icon", "p1.icon.png"))
        self.assertEqual(old.read_bytes(), before)
        self.game()                                            # the next scan: nothing shows it any more
        self.assertFalse(old.exists())
        self.assertTrue((self.cache / "p1.icon.png").exists())

    def test_the_icon_goes_when_a_photo_took_its_place(self):
        self.game()
        self.own(block(300, 200))
        self.game()
        self.assertEqual(sorted(f.name for f in self.cache.iterdir()), ["p1.from", "p1.png"])

    def test_one_bad_file_never_takes_the_other_programs_with_it(self):
        other = self.base / "Other.exe"
        other.write_bytes(b"MZ")
        custom.add_program(self.data, None, other)

        def both():
            return next(iter(custom.games(self.data).values()))
        both()
        (self.cache / "p1.from").write_bytes(bytes([0xFF, 0xFE, 0x80]))      # not UTF-8
        self.assertEqual([g.label_kind for g in both()], ["icon", "icon"])
        read = Path.read_text

        def held(path, *a, **k):
            if path.name == "p1.from":
                raise PermissionError("held")
            return read(path, *a, **k)
        with mock.patch.object(Path, "read_text", held):
            self.assertEqual([g.label_kind for g in both()], ["icon", "icon"])

    def test_a_full_disk_costs_one_picture_not_the_programs(self):
        with mock.patch.object(pygame.image, "save", side_effect=pygame.error("disk full")):
            g = self.game()
        self.assertEqual((g.title, g.label, g.choices), ("Paint Box", None, ()))
        self.assertEqual(self.game().label_kind, "icon")                     # room again: there it is

    def test_a_picture_that_cannot_be_removed_is_no_crash(self):
        self.game()
        self.icon = None
        os.utime(self.exe, ns=(1, 1))
        with mock.patch.object(Path, "unlink", side_effect=PermissionError("held")):
            self.assertIsNone(self.game().label)

    def test_program_moved_keeps_its_last_picture_and_kind(self):
        self.game()
        self.exe.unlink()
        g = self.game()
        self.assertEqual((g.label_kind, Path(g.label).name), ("icon", "p1.icon.png"))

    def test_program_moved_with_only_a_picture_from_before(self):
        self.cache.mkdir(parents=True)
        pygame.image.save(block(40, 60), str(self.cache / "p1.png"))
        (self.cache / "p1.from").write_text("gone|1|1", encoding="utf-8")
        self.exe.unlink()
        self.assertEqual((self.game().label_kind, Path(self.game().label).name), ("alt", "p1.png"))

    def raw(self):
        return custom.raw_picture(self.data, custom.load(self.data)["shelves"][0]["programs"][0])

    def test_raw_picture_is_bare(self):
        self.assertEqual(self.raw(), self.game().label)                              # its icon
        photo = self.base / "mine.png"
        self.own(block(300, 200))
        self.assertEqual(self.raw(), photo)                                          # the user's own, no paper round it
        self.own(round_icon(64))
        self.assertEqual(self.raw().name, "p1.icon.png")

    def test_raw_picture_when_the_users_file_is_gone_or_there_is_none(self):
        self.own(block(300, 200))
        (self.base / "mine.png").unlink()
        self.assertEqual(self.raw().name, "p1.png")                                  # the last one kept
        custom.set_picture(self.data, self.key, None)
        self.icon = None
        self.assertIsNone(self.raw())

    def test_no_icon_is_a_printed_title(self):
        self.game()
        self.icon = None
        os.utime(self.exe, ns=(1, 1))
        g = self.game()
        self.assertEqual((g.label, g.label_kind, g.choices), (None, "label", ()))
        self.assertEqual(list(self.cache.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
