"""A cart's aspect from its PNG's header (art.picture_size / media_aspect), not by loading the picture (SP Shuffle bench, 2026-12-02:
a shape-shuffled shelf's first look loaded 24 pictures for their aspects). The numbers must be exactly those of the loaded picture,
for every template, and the same file must be chosen as template() chooses."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art  # noqa: E402


def fresh():
    art._templates.clear()
    art._sizes.clear()


class HeaderAspect(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.dirs = list(art._cart_dirs)
        self.addCleanup(art.set_cart_dirs, self.dirs)
        self.addCleanup(fresh)

    def medias(self):
        on_disk = {p.stem for p in art.BUILT_IN_CARTS.glob("*.png")}
        return sorted(set(art.MEDIA) | on_disk)

    def test_every_template_the_same_as_loaded(self):
        art.set_cart_dirs([art.BUILT_IN_CARTS])
        checked = 0
        for media in self.medias():
            with self.subTest(media=media):
                fresh()
                size, aspect = art.picture_size(media), art.media_aspect(media)
                self.assertNotIn(media, art._templates)                     # nothing was loaded for it
                fresh()
                t = art.template(media)
                loaded = t[0].get_size() if t else None
                self.assertEqual(size, loaded)
                self.assertEqual(aspect, art.media_aspect(media))           # (now from the loaded picture: exactly equal)
                if t:
                    self.assertEqual(aspect, t[0].get_width() / t[0].get_height())
                    checked += 1
        self.assertGreater(checked, 10)                                     # the built-in carts were really compared

    def test_no_picture_is_loaded_for_an_aspect(self):
        art.set_cart_dirs([art.BUILT_IN_CARTS])
        fresh()
        with mock.patch.object(pygame.image, "load", side_effect=AssertionError("a picture was loaded")):
            for media in self.medias():
                art.media_aspect(media)

    def own_folder(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        return d

    def test_a_users_own_picture_wins_and_uses_the_built_in_label(self):
        own = self.own_folder()
        pygame.image.save(pygame.Surface((90, 30)), str(own / "gba.png"))     # an odd size: clearly not the built-in one
        art.set_cart_dirs([own, art.BUILT_IN_CARTS])
        self.assertEqual(art.picture_size("gba"), (90, 30))
        self.assertEqual(art.media_aspect("gba"), 3.0)
        fresh()
        self.assertEqual(art.template("gba")[0].get_size(), (90, 30))      # template() chooses the same file

    def test_a_damaged_picture_falls_through_as_template_does(self):
        own = self.own_folder()
        (own / "gba.png").write_bytes(b"not a png at all, just bytes")
        art.set_cart_dirs([own, art.BUILT_IN_CARTS])
        size = art.picture_size("gba")
        fresh()
        with mock.patch.object(art.log, "warning"):
            t = art.template("gba")
        self.assertEqual(size, t[0].get_size())                             # both: the built-in picture

    def test_new_folders_forget_the_sizes(self):
        art.set_cart_dirs([art.BUILT_IN_CARTS])
        art.picture_size("gba")
        self.assertIn("gba", art._sizes)
        art.set_cart_dirs([art.BUILT_IN_CARTS])
        self.assertEqual(art._sizes, {})

    def test_each_folder_is_listed_once_not_a_stat_per_shape(self):
        # owner 2026-12-03 (SP perf.log after a game): a stat per shape per folder, cold, took 1.3 s of one shuffled-shelf frame
        own = self.own_folder()
        pygame.image.save(pygame.Surface((90, 30)), str(own / "GBA.PNG"))    # (the card's exFAT: any case)
        art.set_cart_dirs([own, art.BUILT_IN_CARTS])
        medias = self.medias()                                              # (its glob lists a folder too)
        listed = mock.Mock(wraps=os.scandir)
        with mock.patch.object(art.os, "scandir", listed), \
                mock.patch.object(Path, "is_file", side_effect=AssertionError("a stat per shape")):
            for media in medias:
                art.media_aspect(media)
        self.assertEqual(listed.call_count, 2)                              # one listing per folder
        self.assertEqual(art.picture_size("gba"), (90, 30))
        fresh()
        self.assertEqual(art.template("gba")[0].get_size(), (90, 30))      # template() finds it the same way
        (own / "nes.png").write_bytes(b"x")
        art.set_cart_dirs([own, art.BUILT_IN_CARTS])                       # new folders (or the same again): listed anew
        self.assertEqual(art._listed, {})
        self.assertEqual(art._in_folder(own, "nes.png"), own / "nes.png")
        self.assertIsNone(art._in_folder(own / "missing", "nes.png"))

    def test_png_size(self):
        d = self.own_folder()
        pygame.image.save(pygame.Surface((7, 3)), str(d / "x.png"))
        self.assertEqual(art.png_size(d / "x.png"), (7, 3))
        (d / "y.png").write_bytes(b"\x89PNG")
        self.assertIsNone(art.png_size(d / "y.png"))
        self.assertIsNone(art.png_size(d / "none.png"))


if __name__ == "__main__":
    unittest.main()
