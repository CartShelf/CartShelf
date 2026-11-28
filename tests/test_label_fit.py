"""Label fitting tests with synthetic pictures."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import label_fit  # noqa: E402


def picture(w, h, colour=(200, 40, 40)):
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill((*colour, 255))
    return s


class LabelFitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    def test_output_is_always_the_label_size(self):
        for size in ((640, 640), (1200, 300), (200, 900), (160, 205), (3, 3)):
            out = label_fit.fit(picture(*size), 180, 120, "gba")
            self.assertEqual(out.get_size(), (180, 120), size)

    def test_eight_bit_png_is_accepted(self):
        img = pygame.Surface((64, 64), depth=8)
        out = label_fit.fit(img, 50, 40)
        self.assertEqual(out.get_size(), (50, 40))

    def test_pico8_cart_file_gives_its_label(self):
        cart = picture(160, 205, (90, 90, 90))
        cart.fill((10, 200, 10, 255), (16, 24, 128, 128))
        label = label_fit.pico8_label(cart)
        self.assertEqual(label.get_size(), (128, 128))
        self.assertEqual(tuple(label.get_at((64, 64)))[:3], (10, 200, 10))

    def test_gba_box_strip_is_cut(self):
        box = picture(640, 640, (30, 60, 200))
        box.fill((200, 200, 200, 255), (0, 0, 70, 640))  # the silver strip
        out = label_fit.cut_system_strip(box, "gba")
        self.assertEqual(out.get_width(), 640 - int(640 * label_fit.STRIP_SYSTEMS["gba"]))
        self.assertEqual(tuple(out.get_at((2, 300)))[:3], (30, 60, 200))

    def test_screenshot_keeps_its_edges(self):
        shot = picture(480, 320)  # GBA screenshot shape, not a box front
        self.assertEqual(label_fit.cut_system_strip(shot, "gba").get_size(), (480, 320))

    def test_black_bars_are_trimmed(self):
        img = picture(200, 200, (0, 0, 0))
        img.fill((250, 120, 0, 255), (0, 30, 200, 140))
        out = label_fit.trim_borders(img)
        self.assertEqual(out.get_height(), 140)

    def test_vertical_crop_keeps_more_top(self):
        img = picture(100, 400, (0, 0, 255))
        img.fill((255, 0, 0, 255), (0, 0, 100, 40))       # title band at the top
        out = label_fit._crop_to(img, 100 / 300)          # must lose 100 px of height
        self.assertEqual(tuple(out.get_at((50, 5)))[:3], (255, 0, 0))

    def test_cart_photo_is_cut_to_its_label(self):
        # a grey cart on a white photo backdrop, with a green label at known fractions
        photo = picture(260, 240, (252, 252, 252))
        photo.fill((120, 120, 125, 255), (30, 20, 200, 200))        # the cart
        photo.fill((20, 200, 40, 255), (30 + 40, 20 + 50, 120, 100))  # its label
        label = label_fit.crop_cart_photo(photo, (0.2, 0.25, 0.6, 0.5))
        self.assertEqual(label.get_size(), (120, 100))
        self.assertEqual(tuple(label.get_at((60, 50)))[:3], (20, 200, 40))
        out = label_fit.fit(photo, 90, 75, "gb", cart_label=(0.2, 0.25, 0.6, 0.5))
        self.assertEqual(out.get_size(), (90, 75))
        r, g, b = tuple(out.get_at((45, 37)))[:3]   # smooth scaling shifts colours slightly
        self.assertTrue(abs(r - 20) <= 6 and abs(g - 200) <= 6 and abs(b - 40) <= 6, (r, g, b))


class LabelSourceTests(unittest.TestCase):
    def test_priority_label_then_cart_photo_then_box_art(self):
        import tempfile
        from cartshelf.library import scan_system
        from cartshelf.systems import BY_ID
        with tempfile.TemporaryDirectory() as tmp:
            roms, labels = Path(tmp) / "roms", Path(tmp) / "labels"
            d = roms / "nds"
            (d / "img").mkdir(parents=True)
            for n in ("A", "B", "C"):
                (d / f"{n}.nds").write_bytes(b"x")
                for kind in ("box", "cart"):
                    pygame.image.save(picture(8, 8), str(d / "img" / f"{n}-{kind}.png"))
            (d / "gamelist.xml").write_text("<gameList>" + "".join(
                f"<game><path>./{n}.nds</path><image>./img/{n}-box.png</image>"
                + (f"<cartridge>./img/{n}-cart.png</cartridge>" if n != "C" else "") + "</game>"
                for n in ("A", "B", "C")) + "</gameList>")
            (labels / "nds").mkdir(parents=True)
            pygame.image.save(picture(8, 8), str(labels / "nds" / "A.png"))
            kinds = {g.path.stem: (g.label_kind, g.label.name) for g in scan_system(BY_ID["nds"], roms, labels)}
            self.assertEqual(kinds["A"], ("label", "A.png"))
            self.assertEqual(kinds["B"], ("cart", "B-cart.png"))
            self.assertEqual(kinds["C"], ("art", "C-box.png"))


class LabelCacheTests(unittest.TestCase):
    def test_every_picture_is_cached_as_a_raw_file(self):
        """2026-11-20: raw RGBA files (.rsc), for every picture: reading one needs no
        decoding, so it's faster than any PNG / JPG."""
        import tempfile
        from cartshelf.art import ArtCache
        pygame.display.init()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            big, small = tmp / "big.bmp", tmp / "small.png"
            pygame.image.save(picture(400, 400), str(big))
            pygame.image.save(picture(40, 40), str(small))
            cache = ArtCache(cache_dir=tmp / "cache")
            first = cache._label(big, 120, 90, "gba", None)
            self.assertEqual(first.get_size(), (120, 90))
            self.assertEqual(len(list((tmp / "cache").glob("*.rsc"))), 1)
            again = cache._label(big, 120, 90, "gba", None)      # from the cache now
            self.assertEqual(again.get_size(), (120, 90))
            self.assertEqual(tuple(again.get_at((60, 45)))[:3], tuple(first.get_at((60, 45)))[:3])
            cache._label(small, 120, 90, "gba", None)
            cache._label(big, 100, 90, "gba", None)              # another size: its own entry
            self.assertEqual(len(list((tmp / "cache").glob("*.rsc"))), 3)

    def test_prep_fills_the_cache_in_the_background(self):
        import tempfile
        import time
        from cartshelf.art import ArtCache
        from cartshelf.library import Game
        from cartshelf.systems import BY_ID
        pygame.display.init()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            games = []
            for n in range(3):
                pic = tmp / f"g{n}.png"
                pygame.image.save(picture(200, 200), str(pic))
                games.append(Game(BY_ID["gba"], tmp / f"g{n}.gba", f"G{n}", pic, f"gba:g{n}", "art",
                                  (("art", pic),)))
            cache = ArtCache(cache_dir=tmp / "cache")
            cache.start_prep(games)

            class Stop:                        # what it goes over next ends its thread (it would go on for the whole run, in other tests' time.sleep)
                def __iter__(self):
                    raise SystemExit
            self.addCleanup(setattr, cache, "_prep_games", Stop())
            end = time.time() + 5
            while cache.prepped < 3 and time.time() < end:
                time.sleep(0.05)
            self.assertEqual(cache.prepped, 3)
            self.assertEqual(len(list((tmp / "cache").glob("*.rsc"))), 3)


class SkraperFolderTests(unittest.TestCase):
    def test_skraper_media_folders_are_label_choices(self):
        import tempfile
        from cartshelf.library import scan_system
        from cartshelf.systems import BY_ID
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp) / "roms"
            d = roms / "gba"
            (d / "media" / "labels").mkdir(parents=True)
            (d / "media" / "cartphotos").mkdir(parents=True)
            (d / "img").mkdir()
            (d / "Game.gba").write_bytes(b"x")
            pygame.image.save(picture(8, 8), str(d / "media" / "labels" / "Game.png"))
            pygame.image.save(picture(8, 8), str(d / "media" / "cartphotos" / "Game.png"))
            pygame.image.save(picture(8, 8), str(d / "img" / "box.png"))
            (d / "gamelist.xml").write_text("<gameList><game><path>./Game.gba</path>"
                                            "<image>./img/box.png</image></game></gameList>")
            game = scan_system(BY_ID["gba"], roms, Path(tmp) / "labels")[0]
            self.assertEqual(game.label_kind, "label")             # the label scan wins
            self.assertEqual([k for k, _ in game.choices], ["label", "cart", "art"])

    def test_extra_carts_in_a_folder_named_after_the_game_are_choices(self):
        import tempfile
        from cartshelf.library import scan_system
        from cartshelf.systems import BY_ID
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp) / "roms"
            (roms / "ports").mkdir(parents=True)
            (roms / "ports" / "Dead Cells.sh").write_text("#!/bin/sh\n")
            carts = Path(tmp) / "cartphotos" / "ports"
            (carts / "Dead Cells").mkdir(parents=True)
            pygame.image.save(picture(8, 8), str(carts / "Dead Cells.png"))
            for n in ("2", "1", "notes.txt"):
                p = carts / "Dead Cells" / (n if n.endswith(".txt") else n + ".png")
                p.write_text("x") if n.endswith(".txt") else pygame.image.save(picture(8, 8), str(p))
            game = scan_system(BY_ID["ports"], roms, Path(tmp) / "labels")[0]
            self.assertEqual(game.label, carts / "Dead Cells.png")  # the main cart stays first
            self.assertEqual([p.name for _, p in game.choices], ["Dead Cells.png", "1.png", "2.png"])

    def test_alt_art_folder_adds_alt_choices_last_and_they_fit_exactly(self):
        import tempfile
        from cartshelf.library import scan_system
        from cartshelf.label_fit import fit, EXACT
        from cartshelf.systems import BY_ID
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp) / "roms"
            (roms / "snes").mkdir(parents=True)
            (roms / "snes" / "Game.sfc").write_bytes(b"x")
            alt = Path(tmp) / "altart" / "snes" / "Game"
            alt.mkdir(parents=True)
            labels = Path(tmp) / "labels" / "snes"
            labels.mkdir(parents=True)
            pygame.image.save(picture(8, 8), str(labels / "Game.png"))
            for n in ("02", "01"):
                pygame.image.save(picture(40, 17), str(alt / (n + ".png")))
            game = scan_system(BY_ID["snes"], roms, Path(tmp) / "labels")[0]
            self.assertEqual(game.label_kind, "label")                     # default unchanged
            self.assertEqual([(k, p.name) for k, p in game.choices],
                             [("label", "Game.png"), ("alt", "01.png"), ("alt", "02.png")])
            # a plain border must survive (box-art fitting would trim it)
            img = pygame.Surface((40, 17), pygame.SRCALPHA); img.fill((255, 255, 255, 255))
            img.fill((200, 0, 0, 255), (4, 4, 32, 9))
            out = fit(img, 80, 34, "snes", EXACT)
            self.assertEqual(out.get_size(), (80, 34))
            self.assertEqual(tuple(out.get_at((1, 1)))[:3], (255, 255, 255))


class WholePhotoTests(unittest.TestCase):
    def test_transparent_cart_photo_is_used_whole_backdrop_photo_is_not(self):
        import tempfile
        from cartshelf.art import whole_photo
        with tempfile.TemporaryDirectory() as tmp:
            cut = pygame.Surface((200, 120), pygame.SRCALPHA)
            cut.fill((0, 0, 0, 0))
            cut.fill((150, 150, 160, 255), (20, 10, 160, 100))      # the cart, on nothing
            pygame.image.save(cut, str(Path(tmp) / "cut.png"))
            flat = picture(200, 120, (250, 250, 250))               # a photo on a white table
            pygame.image.save(flat, str(Path(tmp) / "flat.jpg"))
            got = whole_photo(Path(tmp) / "cut.png", 100, 100)
            self.assertEqual(got.get_size(), (100, 100))
            self.assertGreater(got.get_at((50, 99))[3], 240)         # stands on the bottom edge
            self.assertEqual(got.get_at((50, 2))[3], 0)              # space above stays clear
            self.assertIsNone(whole_photo(Path(tmp) / "flat.jpg", 100, 100))


class WholeLabelTests(unittest.TestCase):
    """2026-11-20: real label scans are never cropped or stretched."""

    def test_scan_keeps_its_shape_on_paper(self):
        scan = pygame.Surface((60, 100))
        scan.fill((200, 30, 30))
        out = label_fit.fit(scan, 160, 100, "nes", label_fit.WHOLE)
        self.assertEqual(out.get_size(), (160, 100))
        self.assertEqual(tuple(out.get_at((5, 50)))[:3], label_fit.PAPER)   # paper at the sides
        self.assertEqual(tuple(out.get_at((80, 50)))[:3], (200, 30, 30))    # the whole scan centred

    def test_dark_notch_in_a_corner_is_opened(self):
        """The DS label scan's cut corner shows as a dark triangle (owner, 2026-11-20):
        it becomes see-through so the cart's plastic shows."""
        scan = pygame.Surface((200, 200), pygame.SRCALPHA)
        scan.fill((240, 240, 236, 255))
        pygame.draw.polygon(scan, (40, 40, 50, 255), [(0, 199), (0, 170), (29, 199)])
        out = label_fit.open_corners(scan)
        self.assertEqual(out.get_at((3, 196)).a, 0)
        self.assertEqual(tuple(out.get_at((100, 100))), (240, 240, 236, 255))

    def test_pico8_cart_picture_as_a_label_shows_only_its_screenshot(self):
        cart = pygame.Surface((160, 205), pygame.SRCALPHA)
        cart.fill((40, 40, 60, 255))
        cart.fill((250, 10, 10, 255), (16, 24, 128, 128))
        out = label_fit.fit(cart, 100, 100, "pico8", label_fit.WHOLE)
        for p in ((2, 2), (97, 97)):   # screenshot red right to the edges: no cart frame
            r, g, b = tuple(out.get_at(p))[:3]
            self.assertGreater(r, 240)
            self.assertLess(g + b, 30)

    def test_corners_of_a_plain_label_are_left_alone(self):
        scan = pygame.Surface((200, 200), pygame.SRCALPHA)
        scan.fill((30, 90, 200, 255))
        self.assertIs(label_fit.open_corners(scan), scan)

    def test_nearly_the_same_shape_fills(self):
        scan = pygame.Surface((105, 100))
        scan.fill((10, 120, 10))
        out = label_fit.fit(scan, 100, 100, "gb", label_fit.WHOLE)
        self.assertEqual(tuple(out.get_at((1, 50)))[:3], (10, 120, 10))


class CartPicturesSettingTests(unittest.TestCase):
    """2026-11-20: Interface > Cart pictures. Skraper photos by default; CartShelf art
    skips the cart photos and prints the next best picture on CartShelf's own cart."""

    def test_switching_between_photos_and_our_carts(self):
        from types import SimpleNamespace
        from cartshelf import art
        game = SimpleNamespace(key="snes:x", label=Path("photo.png"), label_kind="cart",
                               choices=[("cart", Path("photo.png")), ("label", Path("scan.png")),
                                        ("art", Path("box.png"))])
        theme = SimpleNamespace(cart_games={})
        try:
            art.use_cart_photos(True)
            self.assertEqual(art.label_choice(theme, game), ("cart", Path("photo.png")))
            art.use_cart_photos(False)
            self.assertEqual(art.label_choice(theme, game), ("label", Path("scan.png")))
            only_photo = SimpleNamespace(key="n64:y", label=Path("p.png"), label_kind="cart",
                                         choices=[("cart", Path("p.png"))])
            self.assertEqual(art.label_choice(theme, only_photo), ("text", None))
        finally:
            art.use_cart_photos(True)


if __name__ == "__main__":
    unittest.main()
