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

    def test_only_genesis_label_keys_change_every_other_key_is_byte_identical(self):
        """Manager, 2026-12-05: the Genesis strip redraws only megadrive / genesis labels. Every other system's key is the
        md5 of exactly the string it was before (same path, mtime, size and w x h), so no other label is drawn again."""
        import hashlib
        import tempfile
        from cartshelf.art import ArtCache
        from cartshelf.systems import SYSTEMS
        with tempfile.TemporaryDirectory() as tmp:
            pic = Path(tmp) / "label.png"
            pygame.image.save(picture(40, 40), str(pic))
            st = pic.stat()
            cache = ArtCache(cache_dir=Path(tmp) / "cache")
            ids = sorted({s.id for s in SYSTEMS} | {"genesis", ""})
            self.assertGreater(len(ids), 30)
            for sid in ids:
                for cart_label in (None, label_fit.WHOLE, label_fit.EXACT, label_fit.LogoBox((1, 2, 30, 20))):
                    before = hashlib.md5(f"{pic}|{st.st_mtime_ns}|{st.st_size}|120x90|{sid}|{cart_label}|"
                                         f"{ArtCache.LABEL_CACHE_VERSION}".encode("utf-8")).hexdigest()
                    now = cache.cache_path(pic, 120, 90, sid, cart_label).stem
                    if sid in label_fit.GENESIS_STRIP:
                        self.assertNotEqual(now, before, (sid, cart_label))      # drawn again, without the strip
                    else:
                        self.assertEqual(now, before, (sid, cart_label))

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

    def test_tiny_scans_never_raise(self):
        """A beta tester's odd file (2026-12-05): open_corners read past a 1x1 to 3x3 picture's side (IndexError) in whole_label."""
        for size in ((1, 1), (2, 2), (3, 3), (1, 40), (40, 1), (2, 3)):
            img = picture(*size)
            self.assertIs(label_fit.open_corners(img), img, size)                     # too small for the corner samples: as it is
            self.assertEqual(label_fit.whole_label(img, 160, 100).get_size(), (160, 100), size)
            for sid in ("nes", "megadrive", ""):
                self.assertEqual(label_fit.fit(img, 160, 100, sid, label_fit.WHOLE).get_size(), (160, 100), (size, sid))
        four = picture(4, 4, (240, 240, 236))
        four.set_at((0, 0), (20, 20, 20, 255))
        self.assertEqual(label_fit.open_corners(four).get_size(), (4, 4))             # 4 px and up: looked at as before

    def test_see_through_scans_never_raise(self):
        for size in ((1, 1), (2, 2), (3, 3), (40, 30), (200, 200)):
            img = pygame.Surface(size, pygame.SRCALPHA)
            img.fill((0, 0, 0, 0))
            self.assertEqual(label_fit.open_corners(img).get_size(), size)
            self.assertEqual(label_fit.whole_label(img, 160, 100).get_size(), (160, 100), size)
            self.assertEqual(label_fit.fit(img, 160, 100, "gba", label_fit.WHOLE).get_size(), (160, 100), size)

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


def us_genesis(w=360, h=300, band=45, letters=True, worn=False, title_at=None):
    """A made-up US Genesis label scan: a picture, and down the left a red band with white letters, ending in solid red."""
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    for x in range(0, w, 6):                                   # a busy picture (blues and greens, no red)
        for y in range(0, h, 6):
            s.fill((30 + (x * 7) % 90, 60 + (y * 5) % 120, 120 + (x + y) % 110, 255), (x, y, 6, 6))
    red = (150, 35, 40) if worn else (214, 40, 44)
    s.fill((*red, 255), (0, 0, band, h))
    if letters:
        for y in range(int(h * 0.12), int(h * 0.88), h // 9):  # "GENESIS" written down the band, white
            s.fill((240, 240, 236, 255) if not worn else (160, 160, 158, 255), (band // 4, y, band // 2, h // 13))
    if title_at is not None:                                   # a white title starting just after the band
        s.fill((250, 250, 250, 255), (title_at, int(h * 0.1), w // 2, h // 8))
    return s


class GenesisStripTests(unittest.TestCase):
    """US Genesis label scans lose their own red GENESIS strip (owner, 2026-12-05); nothing else is touched."""

    @classmethod
    def setUpClass(cls):
        pygame.init()

    def red_columns(self, img):
        """How many of the left 30 columns are mostly red."""
        return sum(self.red_share(img, x) > 0.5 for x in range(30))

    def red_share(self, img, x):
        h = img.get_height()
        px = [img.get_at((x, y)) for y in range(h // 10, h - h // 10)]
        return sum(label_fit._red(c) for c in px) / len(px)

    def test_a_red_band_with_letters_is_cut_at_its_edge(self):
        for worn in (False, True):
            img = us_genesis(worn=worn)
            cut = label_fit.genesis_strip(img)
            self.assertTrue(45 <= cut <= 51, (worn, cut))                      # the band and its edge column, no more
            out = label_fit.cut_genesis_strip(img, "megadrive")
            self.assertEqual(out.get_size(), (360 - cut, 300))
            self.assertLess(self.red_share(out, 0), 0.1)                       # no red strip left
            self.assertEqual(label_fit.cut_genesis_strip(img, "genesis").get_size(), out.get_size())

    def test_the_title_beside_it_is_never_cut(self):
        img = us_genesis(title_at=60)
        cut = label_fit.genesis_strip(img)
        self.assertTrue(0 < cut <= 60, cut)

    def test_whole_label_fit_has_no_red_strip_left(self):
        before = label_fit.fit(us_genesis(), 240, 200, "snes", label_fit.WHOLE)          # (another system: as it was)
        after = label_fit.fit(us_genesis(), 240, 200, "megadrive", label_fit.WHOLE)
        self.assertGreaterEqual(self.red_columns(before), 3)
        self.assertEqual(self.red_columns(after), 0)
        self.assertEqual(after.get_size(), (240, 200))

    def test_labels_without_the_band_are_untouched(self):
        plain = us_genesis(band=0, letters=False)
        jp = us_genesis(band=0, letters=False)                                # a JP / EU label: a dark top band
        jp.fill((20, 20, 24, 255), (0, 0, 360, 48))
        jp.fill((240, 240, 240, 255), (120, 14, 120, 20))                     # its white "MEGA DRIVE"
        redsky = us_genesis(band=70, letters=False)                           # a red picture at the edge, no letters
        sunset = us_genesis(band=0, letters=False)
        for x in range(0, 90, 3):                                            # a red-to-orange sky across the left
            sunset.fill((230, 40 + x, 30, 255), (x, 0, 3, 300))
        short = us_genesis()
        short.fill((30, 90, 170, 255), (0, 0, 45, 150))                      # red only half-way down: not a strip
        wide = us_genesis(band=100)                                           # wider than a strip ever is
        for name, img in (("plain", plain), ("jp", jp), ("red sky", redsky), ("sunset", sunset), ("short", short),
                          ("wide", wide)):
            self.assertEqual(label_fit.genesis_strip(img), 0, name)
            self.assertIs(label_fit.cut_genesis_strip(img, "megadrive"), img, name)

    def test_other_systems_and_other_art_kinds_never_look(self):
        img = us_genesis()
        self.assertIs(label_fit.cut_genesis_strip(img, "snes"), img)
        self.assertIs(label_fit.cut_genesis_strip(img, ""), img)
        out = label_fit.fit(img, 240, 200, "megadrive")                       # box art / screenshots: not a label scan
        self.assertGreaterEqual(self.red_columns(out), 3)

    def test_tiny_and_odd_shapes_never_break(self):
        for size in ((1, 1), (3, 3), (10, 8), (59, 59), (400, 100), (100, 400)):
            img = picture(*size)
            self.assertEqual(label_fit.genesis_strip(img), 0, size)
            self.assertIs(label_fit.cut_genesis_strip(img, "megadrive"), img, size)
        for size in ((1, 1), (3, 3), (10, 8), (59, 59), (400, 100), (100, 400)):
            self.assertEqual(label_fit.fit(picture(*size), 120, 100, "megadrive", label_fit.WHOLE).get_size(), (120, 100))

    def test_only_these_systems_labels_are_drawn_again(self):
        self.assertEqual(label_fit.key_salt("megadrive"), label_fit.GENESIS_KEY)
        self.assertEqual(label_fit.key_salt("genesis"), label_fit.GENESIS_KEY)
        for sid in ("snes", "gba", "", "mastersystem"):
            self.assertEqual(label_fit.key_salt(sid), "", sid)


if __name__ == "__main__":
    unittest.main()
