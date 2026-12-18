"""Real cart / disc pictures for ports under Look > Cart pictures = "Your own pictures" (cart_art "skraper"; owner,
2026-12-07: Ocarina of Time (PC) as its real N64 cart, the GameCube ports as GameCube discs, "just like we have on
CartShelf for PC"). <data>/cartphotos/<system>/<game>/shape-<media>.png gives the game that console's shape
(shapes.real_shape) and is drawn exactly as that console's own shelf draws its Skraper picture: on a cart the photo IS
the cart (the N64 shelf's media/cartphotos), on a disc the scan is printed on our drawn disc (the GameCube shelf's
labels/gc). With CartShelf's pictures (cart_art "cartshelf") everything is as before."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art, library, profiles, scale, shapes, studio  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.systems import PC_EMU_SYSTEMS  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared

OOT, OTHER, DISC = "Ocarina of Time (PC)", "Open Racer", "Example Disc"
PC = scale.Art(*profiles.PC.art)


def deck_cart(path):
    """A Deck-style whole-cart picture (see-through, 600 x 900), cover red (as test_cart_shapes.cart_photos)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    s = pygame.Surface((600, 900), pygame.SRCALPHA)
    pygame.draw.rect(s, (40, 40, 48, 255), (10, 10, 580, 880), border_radius=40)
    pygame.draw.rect(s, (200, 60, 60, 255), (62, 84, 476, 700))
    pygame.image.save(s, str(path))


def real_cart(path, see_through=True):
    """A Skraper "Support 2D"-like photo of a gold N64 cart (800 x 514), on a see-through or a white backdrop."""
    path.parent.mkdir(parents=True, exist_ok=True)
    s = pygame.Surface((800, 514), pygame.SRCALPHA)
    s.fill((0, 0, 0, 0) if see_through else (255, 255, 255, 255))
    pygame.draw.rect(s, (205, 170, 40, 255), (60, 30, 680, 460), border_radius=30)
    pygame.draw.rect(s, (30, 90, 200, 255), (200, 80, 400, 300))          # its label, blue
    pygame.image.save(s, str(path))


def disc_scan(path):
    """A Skraper "Support texture"-like scan of a GameCube disc: round, see-through corners, green print, a hole."""
    path.parent.mkdir(parents=True, exist_ok=True)
    s = pygame.Surface((600, 600), pygame.SRCALPHA)
    pygame.draw.circle(s, (40, 170, 60, 255), (300, 300), 298)
    pygame.draw.circle(s, (240, 240, 240, 255), (300, 300), 60)
    pygame.draw.circle(s, (0, 0, 0, 0), (300, 300), 28)
    pygame.image.save(s, str(path))


class PortRealPictureTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        self.addCleanup(art.use_cart_photos, art.CART_PHOTOS["on"])
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.roms = base / "roms"
        (self.roms / "ports").mkdir(parents=True)
        for n in (OOT, OTHER, DISC):
            (self.roms / "ports" / f"{n}.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        self.n = 0

    def tearDown(self):
        shapes.save_now()
        pygame.quit()
        self.tmp.cleanup()

    def make(self, files=(), see_through=True, own_pictures=True):
        """A fresh data folder (no saved library from before) with every port's Deck cart, the shape-*.png pictures in
        `files` ("name" = OoT's cart photo, ("stem", "shape-gcdisc.png") = a disc scan) and Look > Cart pictures set."""
        self.n += 1
        self.data = Path(self.tmp.name) / f"data{self.n}"
        for n in (OOT, OTHER, DISC):
            deck_cart(self.data / "cartphotos" / "ports" / f"{n}.png")
        for f in files:
            stem, name = f if isinstance(f, tuple) else (OOT, f)
            path = self.data / "cartphotos" / "ports" / stem / name
            disc_scan(path) if name == "shape-gcdisc.png" else real_cart(path, see_through)
        shapes._sizes.clear()
        cfg = load_config(str(self.roms), str(self.data), dry_run=True, windowed=True)
        cfg.cart_art = "skraper" if own_pictures else "cartshelf"
        self.app = App(cfg, headless=True)
        self.app.cfg.animations = False
        return self.app

    def game(self, stem):
        return next(g for g in self.app.library["ports"] if g.path.stem == stem)

    def editor(self, stem=OOT):
        app = self.app
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("ports"))
        games = next(s for s in app.shelves if s.id == "ports").games
        app.set_index([g.path.stem for g in games].index(stem))
        app.open_studio()
        return app.studio

    def drawn(self, game):
        return pygame.image.tobytes(self.app.renderer.art._base(game), "RGBA")

    def photo(self, name="shape-n64.png", stem=OOT):
        return self.data / "cartphotos" / "ports" / stem / name

    # -- the library ------------------------------------------------------------------------------------------------

    def test_found_as_its_own_kind_and_not_as_another_deck_cart(self):
        for where in ("sp", "pc"):        # the handheld's /userdata/system/cartshelf and the PC's data folder: the same code
            self.make(["shape-n64.png", "cart.png"])
            game = self.game(OOT)
            own = game.__dict__.get("_choices0", game.choices)
            self.assertIn((library.SHAPE_CART, self.photo()), own, where)
            self.assertIn(("cart", self.photo("cart.png")), own, where)                    # an extra Deck cart, as ever
            self.assertNotIn(("cart", self.photo()), own, where)
            self.assertNotIn(library.SHAPE_CART, library.PICTURE_KINDS)
            self.assertIsNone(shapes.best_choice(game, "snes"))                             # never a label picture

    def test_kept_by_the_saved_library(self):
        self.make(["shape-n64.png"])
        again = App(load_config(str(self.roms), str(self.data), dry_run=True, windowed=True), headless=True)
        game = next(g for g in again.library["ports"] if g.path.stem == OOT)
        self.assertIn((library.SHAPE_CART, self.photo()), game.__dict__.get("_choices0", game.choices))
        self.assertEqual(game.system.media, "n64")

    # -- Your own pictures: a cart ------------------------------------------------------------------------------------

    def check_n64(self):
        game, theme = self.game(OOT), self.app.theme
        self.assertEqual(game.system.media, "n64")                       # no pick: the setting does it
        self.assertEqual(art.label_choice(theme, game), ("cart", self.photo()))
        got = self.app.renderer.art._base(game)
        want = art.whole_photo(self.photo(), *art.media_size("n64", art.base_h("n64")))
        self.assertIsNotNone(want)
        self.assertEqual(pygame.image.tobytes(got, "RGBA"), pygame.image.tobytes(want, "RGBA"))   # the photo IS the cart
        self.assertEqual(self.game(OTHER).system.media, "port")          # the others: their Deck carts
        self.assertEqual(art.label_choice(theme, self.game(OTHER))[0], "cart")
        st = self.editor()                                               # the Cart Editor knows it
        self.assertEqual(st.choices[0], ("cart", self.photo()))
        self.assertEqual(st.choices[st.printer], ("cart", self.photo()))
        self.assertTrue(st._photo(st.choices[0]))
        h = art.base_h("n64")
        tile = studio.shape_picture(self.app.renderer, st, "n64", h)
        self.assertEqual(pygame.image.tobytes(tile, "RGBA"),
                         pygame.image.tobytes(art.whole_photo(self.photo(), *art.media_size("n64", h)), "RGBA"))
        for page in ("printer", "shape", "list"):
            st.page = page
            self.app.render()
        self.app.close_studio()
        self.app.render()

    def test_your_own_pictures_shows_the_real_n64_cart(self):
        self.make(["shape-n64.png"])
        self.check_n64()

    def test_the_same_at_the_pc_drawing_scale(self):
        scale.set_scale(profiles.PC.draw_scale, PC)
        self.make(["shape-n64.png"])
        self.check_n64()

    def test_cartshelfs_pictures_is_as_today_and_switching_moves_it(self):
        self.make(own_pictures=False)
        today = {s: (self.game(s).system.media, self.drawn(self.game(s))) for s in (OOT, OTHER)}
        self.make(["shape-n64.png"], own_pictures=False)
        for s in (OOT, OTHER):
            self.assertEqual((self.game(s).system.media, self.drawn(self.game(s))), today[s], s)   # pixel-identical, the Deck
        self.app.set_cart_art("skraper")                                 # Look > Cart pictures, both ways
        self.assertEqual(self.game(OOT).system.media, "n64")
        self.assertEqual(art.label_choice(self.app.theme, self.game(OOT)), ("cart", self.photo()))
        self.app.set_cart_art("cartshelf")
        self.assertEqual(self.game(OOT).system.media, "port")
        self.assertEqual(self.drawn(self.game(OOT)), today[OOT][1])

    def test_without_a_real_picture_as_today(self):
        self.make()
        today = {s: (self.game(s).system.media, self.drawn(self.game(s))) for s in (OOT, OTHER, DISC)}
        self.make(["shape-n64.png"])
        for s in (OTHER, DISC):
            self.assertEqual((self.game(s).system.media, self.drawn(self.game(s))), today[s], s)
        self.make(["shape-xyz.png", "shape-stream.png", "shape-port.png"])   # no such shape / not offered / its own
        self.assertEqual((self.game(OOT).system.media, self.drawn(self.game(OOT))), today[OOT])

    def test_a_photo_with_a_backdrop_gets_its_label_cut_onto_our_cart(self):
        """As the N64 shelf does with a cart photo that has no see-through corners (ArtCache._base)."""
        self.make(["shape-n64.png"], see_through=False)
        game = self.game(OOT)
        self.assertEqual(art.label_choice(self.app.theme, game), ("cart", self.photo()))
        self.assertIsNone(art.whole_photo(self.photo(), 100, 100))
        cache = self.app.renderer.art
        got = cache._base(game)
        t = art.template("n64")
        lw, lh = art.label_size("n64")
        label = cache._label(self.photo(), lw, lh, "ports", t[1] if t else art.MEDIA["n64"][1])
        want = art.render_media("n64", label, game.title, game.system.short, shell=cache._shell(game, label),
                                label_hue_=art.label_hue(self.app.theme, game))
        self.assertEqual(pygame.image.tobytes(got, "RGBA"), pygame.image.tobytes(want, "RGBA"))
        st = self.editor()
        self.assertFalse(st._photo(("cart", self.photo())))          # the editor: a drawn cart, with a shell to colour
        self.app.render()
        self.app.close_studio()

    # -- Your own pictures: a GameCube disc ---------------------------------------------------------------------------

    def test_a_gamecube_port_shows_its_own_disc_scan_whole(self):
        """The port's disc scan on the GameCube-disc shape == the GameCube ROM shelf's own drawing of the same scan
        (CartShelf's labels/gc/<rom>.png: a label, printed whole on our drawn GameCube disc)."""
        self.make([(DISC, "shape-gcdisc.png")])
        game, cache = self.game(DISC), self.app.renderer.art
        scan = self.photo("shape-gcdisc.png", DISC)
        self.assertEqual(game.system.media, "gcdisc")
        # 2026-12-18 (owner, the Galaxy disc): a disc shape's own scan is chosen as the photo ("cart"); one with see-through corners
        # is shown whole, one without (this one) is still printed on our drawn disc, as the GameCube shelf does
        self.assertEqual(art.label_choice(self.app.theme, game), ("cart", scan))
        gc = next(s for s in PC_EMU_SYSTEMS if s.id == "gc")
        (self.roms / "gc").mkdir()
        (self.roms / "gc" / f"{DISC}.iso").write_bytes(b"\0" * 16)
        rom_labels = self.data / "labels"
        (rom_labels / "gc").mkdir(parents=True, exist_ok=True)
        (rom_labels / "gc" / f"{DISC}.png").write_bytes(scan.read_bytes())
        rom = library.scan_system(gc, self.roms, rom_labels)[0]
        self.assertEqual(art.label_choice(self.app.theme, rom), ("label", rom_labels / "gc" / f"{DISC}.png"))
        self.assertEqual(rom.title, game.title)
        got, shelf = cache._base(game), cache._base(rom)
        self.assertEqual(got.get_size(), shelf.get_size())
        # (2026-12-18, owner: the port's round scan is the disc itself, whole, with its own hub and rim; the GameCube ROM shelf's
        # label is still printed on our drawn disc, so the two pictures are no longer the same bytes)
        self.assertNotEqual(pygame.image.tobytes(got, "RGBA"), pygame.image.tobytes(shelf, "RGBA"))
        self.assertLess(got.get_at((0, 0))[3], 40)                                          # see-through corner: the scan, whole
        mid = got.get_at((got.get_width() // 2 + got.get_width() // 4, got.get_height() // 2))
        self.assertGreater(mid[1], 120, mid)                                                 # its green print
        st = self.editor(DISC)
        self.assertEqual(st.choices[0], ("cart", scan))
        self.assertEqual(st.choices[st.printer], ("cart", scan))
        st.page = "shape"
        self.app.render()
        self.app.close_studio()

    def test_a_cart_comes_before_a_disc(self):
        self.make(["shape-gcdisc.png", "shape-n64.png"])
        self.assertEqual(self.game(OOT).system.media, "n64")             # shapes.ORDER: the N64 cart first

    # -- picks ------------------------------------------------------------------------------------------------------

    def test_a_picked_shape_wins_and_the_deck_can_be_picked(self):
        self.make(["shape-n64.png"])
        st = self.editor()
        game, theme = st.game, self.app.theme
        st.set_shape("snes")
        self.assertEqual(game.system.media, "snes")
        self.assertNotEqual(art.label_choice(theme, game)[0], "cart")       # as today on a picked shape without a photo
        st.set_shape("port")                                                # the Deck, picked: kept (it isn't the default now)
        self.assertEqual(theme.cart_games[game.key].get("shape"), "port")
        self.assertEqual(game.system.media, "port")
        self.assertEqual(art.label_choice(theme, game)[1].name, f"{OOT}.png")
        st.set_shape("n64")                                                 # back to its real cart: nothing stored
        self.assertNotIn("shape", (theme.cart_games or {}).get(game.key, {}))
        self.assertEqual(art.label_choice(theme, game), ("cart", self.photo()))
        self.app.close_studio()

    def test_a_real_picture_wins_over_a_shuffle_and_the_shelf(self):
        self.make(["shape-n64.png"])
        th = self.app.theme
        th.cart_games = {**(th.cart_games or {}), self.game(OOT).key: {"shape": "gba", "shuffled": True}}
        th.cart_systems = {**(th.cart_systems or {}), "ports": {"shape": "snes"}}
        self.app.apply_shapes(everything=True)
        self.assertEqual(self.game(OOT).system.media, "n64")
        self.assertEqual(self.game(OTHER).system.media, "snes")

    def test_a_picked_label_wins_on_that_shape(self):
        self.make(["shape-n64.png"])
        st = self.editor()
        game, theme = st.game, self.app.theme
        st.page = "printer"
        st.printer = st.choices.index(("text", None))
        st.action("a")                                               # the printed label, picked on the N64 shape
        self.assertEqual(art.label_choice(theme, game), ("text", None))
        st.printer = st.choices.index(("cart", self.photo()))
        st.action("a")                                               # back to the real cart
        self.assertEqual(art.label_choice(theme, game), ("cart", self.photo()))
        self.app.close_studio()


if __name__ == "__main__":
    unittest.main()
