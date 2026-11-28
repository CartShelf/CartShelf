"""Art for every label shape (owner, 2026-11-22; the Scrape Helper's side is scrapehelper/shapeart.py):
- never crop off a title: without a logo box a picture is cut at most 1.1x, the rest shown whole on a blurred copy;
  with the helper's logo.json box (made for this very picture) up to 1.3x, the window moved to keep the box whole;
- shapes/<system>/<id>/wide.jpg | tall.jpg are listed as kind "shape" (ROM and link games), logo.json as kind "logo"
  (never a label, never in the Cart Editor's pictures);
- a default box-art label far off the cart's label shape uses the closest shape picture; an Editor choice wins."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import art, label_fit, library, studio  # noqa: E402
from cartshelf.library import scan_system  # noqa: E402
from cartshelf.systems import BY_ID  # noqa: E402

GREEN, RED = (30, 200, 60), (230, 30, 30)


def picture(path: Path, w: int, h: int, colour=GREEN, band=None) -> Path:
    """A plain picture; `band` = (y0, y1) rows painted red (a "logo")."""
    path.parent.mkdir(parents=True, exist_ok=True)
    s = pygame.Surface((w, h))
    s.fill(colour)
    if band:
        s.fill(RED, (0, band[0], w, band[1] - band[0]))
    pygame.image.save(s, str(path))
    return path


class FitTests(unittest.TestCase):
    def test_logo_window_keeps_the_box_and_stays_near_the_usual_crop(self):
        # too tall: a full-width band; the usual crop is top-biased, the box pulls it down
        self.assertEqual(label_fit.logo_window((100, 150), 0.8, (0, 140, 100, 150)), (0, 25, 100, 125))
        self.assertEqual(label_fit.logo_window((100, 150), 0.8, (0, 10, 100, 20)), (0, 7, 100, 125))
        # too wide: a full-height band, centred unless the box is off to one side
        self.assertEqual(label_fit.logo_window((200, 100), 1.6, (0, 0, 30, 10)), (0, 0, 160, 100))
        self.assertEqual(label_fit.logo_window((200, 100), 1.6, (90, 0, 110, 10)), (20, 0, 160, 100))
        self.assertIsNone(label_fit.logo_window((100, 150), 0.8, (0, 0, 100, 150)))   # taller than any crop
        self.assertIsNone(label_fit.logo_window((100, 150), 0.8, (0, 0, 120, 10)))    # outside the picture

    def test_without_a_box_at_most_a_safe_crop_then_the_blurred_copy(self):
        img = pygame.Surface((100, 150))
        img.fill(GREEN)
        out = label_fit.fit(img, 80, 100)                 # 1.2x off: was cropped to fill, now 1.1x + blur
        edge, mid = out.get_at((0, 50))[:3], out.get_at((40, 50))[:3]
        self.assertEqual(mid, GREEN)
        self.assertLess(sum(edge), sum(mid))              # the darkened blurred copy shows at the sides
        out = label_fit.fit(img, 70, 100)                 # 1.05x off: still cropped to fill
        self.assertEqual(out.get_at((0, 50))[:3], GREEN)

    def test_with_a_box_the_crop_keeps_the_logo(self):
        img = pygame.Surface((100, 150))
        img.fill(GREEN)
        img.fill(RED, (0, 140, 100, 10))                  # the logo at the very bottom
        out = label_fit.fit(img, 80, 100, cart_label=label_fit.LogoBox((0, 140, 100, 150)))
        red = lambda c: c[0] > 200 and c[1] < 60          # noqa: E731 (smoothscale blends a little)
        self.assertTrue(red(out.get_at((40, 99))))         # still there, the label filled edge to edge
        self.assertLess(sum(abs(x - y) for x, y in zip(out.get_at((0, 50)), GREEN)), 12)   # no blurred copy: filled
        plain = label_fit.fit(img, 80, 100)
        self.assertFalse(red(plain.get_at((40, 99))))
        self.assertIn("LogoBox(0,140,100,150)", repr(label_fit.LogoBox((0, 140, 100, 150))))   # cache key


class ChoiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.roms, self.data = self.root / "roms", self.root / "data"
        (self.roms / "gba").mkdir(parents=True)
        (self.roms / "gba" / "Game.gba").write_bytes(b"x")
        self.shapes = self.data / "shapes" / "gba" / "Game"
        lw, lh = art.label_size("gba")
        self.want = lw / lh

    def game(self):
        return scan_system(BY_ID["gba"], self.roms, self.data / "labels")[0]

    def theme(self, **own):
        return SimpleNamespace(cart_games={"gba:Game.gba": own} if own else {})

    def test_shape_and_logo_files_are_listed_but_logo_is_never_a_picture(self):
        art_pic = picture(self.data / "boxart" / "gba" / "Game.jpg", 300, 300)
        wide = picture(self.shapes / "wide.jpg", 640, 300)
        (self.shapes / "logo.json").write_text("{}", encoding="utf-8")
        g = self.game()
        self.assertEqual([k for k, _ in g.choices], ["art", "shape", "logo"])
        self.assertEqual((g.label_kind, g.label), ("art", art_pic))
        st = SimpleNamespace(game=g)
        kinds = [k for k, _ in [c for c in g.choices if c[0] != "logo"]]
        self.assertNotIn("logo", kinds)
        self.assertEqual(studio.KIND_NAMES["shape"], "Shape art")
        self.assertTrue(wide.is_file() and st.game is g)

    def test_only_a_logo_file_never_becomes_the_label(self):
        self.shapes.mkdir(parents=True)
        (self.shapes / "logo.json").write_text("{}", encoding="utf-8")
        g = self.game()
        self.assertIsNone(g.label)
        self.assertEqual(art.label_choice(self.theme(), g), ("text", None))

    def test_a_far_off_box_art_uses_the_closest_shape_picture(self):
        tall = picture(self.data / "boxart" / "gba" / "Game.jpg", 600, 900)    # 2:3 on a ~2:1 GBA label
        wide = picture(self.shapes / "wide.jpg", 640, 300)
        picture(self.shapes / "tall.jpg", 427, 640)
        g = self.game()
        self.assertEqual(art.label_choice(self.theme(), g), ("shape", wide))
        self.assertEqual(art.label_choice(self.theme(label=str(tall)), g), ("art", tall))   # the Editor's pick wins

    def test_a_near_box_art_stays_and_no_shapes_means_no_change(self):
        near = picture(self.data / "boxart" / "gba" / "Game.jpg", round(300 * self.want * 1.05), 300)
        g = self.game()
        self.assertEqual(art.label_choice(self.theme(), g), ("art", near))     # nothing else to offer (handheld)
        picture(self.shapes / "wide.jpg", 640, 300)
        self.assertEqual(art.label_choice(self.theme(), self.game()), ("art", near))   # within the safe crop

    def test_a_logo_box_for_this_picture_allows_the_bigger_crop(self):
        w, h = round(300 * self.want * 1.25), 300                               # 1.25x off: needs the box
        main = picture(self.data / "boxart" / "gba" / "Game.jpg", w, h)
        picture(self.shapes / "tall.jpg", 427, 640)                             # no picture fits within 1.1x
        logo = {"src": "Game.jpg", "size": [w, h], "box": [w // 2 - 20, 10, w // 2 + 20, 60], "conf": 0.5}
        (self.shapes / "logo.json").write_text(json.dumps(logo), encoding="utf-8")
        g = self.game()
        self.assertEqual(art.logo_box(g, main, self.want), label_fit.LogoBox(logo["box"]))
        self.assertEqual(art.label_choice(self.theme(), g), ("art", main))     # the box keeps the main picture
        args = art.ArtCache._label_args(SimpleNamespace(theme=self.theme()), g)
        self.assertIsInstance(args[4], label_fit.LogoBox)

    def test_a_stale_logo_box_is_ignored(self):
        w, h = round(300 * self.want * 1.25), 300
        main = picture(self.data / "boxart" / "gba" / "Game.jpg", w, h)
        wide = picture(self.shapes / "wide.jpg", 640, 300)
        for stale in ({"src": "Other.jpg", "size": [w, h]}, {"src": "Game.jpg", "size": [w + 1, h]}):
            (self.shapes / "logo.json").write_text(json.dumps({**stale, "box": [0, 0, 10, 10]}), encoding="utf-8")
            os.utime(self.shapes / "logo.json", ns=(1, len(json.dumps(stale)) * 10 ** 9))
            g = self.game()
            self.assertIsNone(art.logo_box(g, main, self.want), stale)
            self.assertEqual(art.label_choice(self.theme(), g), ("shape", wide))

    def test_link_games_get_their_shape_files(self):
        folder = self.data / "shapes" / "epic" / "Fortnite_Release"
        wide = picture(folder / "wide.jpg", 640, 300)
        g = SimpleNamespace(key="epic:Fortnite:Release", title="Fortnite", system=SimpleNamespace(id="epic"),
                            choices=(("art", Path("cover.jpg")),))
        self.assertEqual(library.link_ident(g), "Fortnite_Release")
        library.add_shape_files([g], self.data)
        self.assertEqual(g.choices, (("art", Path("cover.jpg")), ("shape", wide)))
        library.add_shape_files([g], self.data)
        self.assertEqual(len(g.choices), 2)                                    # never added twice


class ComposeTests(unittest.TestCase):
    """"Logo over background" (owner, 2026-11-22): the logo centred over the hero, never cut; discs above the hole;
    chosen only when no picture fits within 1.1x and no logo-safe crop works; a checked square comes after it."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.roms, self.data = self.root / "roms", self.root / "data"
        (self.roms / "gbc").mkdir(parents=True)
        (self.roms / "gbc" / "Game.gbc").write_bytes(b"x")
        self.shapes = self.data / "shapes" / "gbc" / "Game"

    def logo_png(self, w=200, h=80):
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        s.fill((0, 0, 0, 0))
        s.fill((*RED, 255), (10, 10, w - 20, h - 20))
        path = self.shapes / "logo.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        pygame.image.save(s, str(path))
        return path

    def game(self):
        return scan_system(BY_ID["gbc"], self.roms, self.data / "labels")[0]

    def test_the_logo_fits_whole_in_its_room_over_the_hero(self):
        hero = pygame.Surface((400, 200))
        hero.fill(GREEN)
        logo = pygame.Surface((300, 60), pygame.SRCALPHA)
        logo.fill((*RED, 255))
        out = label_fit.compose(hero, logo, 100, 100)
        red = [(x, y) for y in range(100) for x in range(100) if out.get_at((x, y))[0] > 200 and out.get_at((x, y))[1] < 80]
        xs, ys = [x for x, _ in red], [y for _, y in red]
        self.assertGreaterEqual(min(xs), 7)            # inside the 84 % x 62 % room, centred, whole
        self.assertLessEqual(max(xs), 92)
        self.assertAlmostEqual((min(ys) + max(ys)) / 2, 50, delta=2)
        self.assertEqual(out.get_at((50, 5))[:3], GREEN)   # the hero fills the rest
        disc = label_fit.compose(hero, logo, 100, 100, disc=True)
        red = [y for y in range(100) if disc.get_at((50, y))[0] > 200 and disc.get_at((50, y))[1] < 80]
        self.assertTrue(red and min(red) >= 9 and max(red) <= 32)   # the band above the hole

    def test_compose_comes_after_a_fit_and_before_a_square(self):
        tall = picture(self.data / "boxart" / "gbc" / "Game.jpg", 600, 900)      # 1.76x off a GBC label
        hero = picture(self.shapes / "hero.jpg", 1280, 400)
        self.logo_png()
        square = picture(self.shapes / "square.jpg", 700, 640)   # near the GBC label (a 1:1 one is 1.17x off: unused)
        g = self.game()
        self.assertEqual([k for k, _ in g.choices], ["art", "square", "hero", "logoart", "logo"][:4])
        self.assertEqual((g.label_kind, g.label), ("art", tall))                  # hero / logo are never labels
        theme = SimpleNamespace(cart_games={})
        self.assertEqual(art.label_choice(theme, g), ("compose", hero))
        args = art.ArtCache._label_args(SimpleNamespace(theme=theme), g)
        self.assertIsInstance(args[4], label_fit.Compose)
        drawn = art.image_label(*args)
        self.assertEqual(drawn.get_size(), art.label_size("gbc"))
        (self.shapes / "logo.png").unlink()                                       # no logo: the checked square
        self.assertEqual(art.label_choice(theme, self.game()), ("square", square))
        picture(self.shapes / "wide.jpg", round(640 * art.label_size("gbc")[0] / art.label_size("gbc")[1]), 640)
        self.assertEqual(art.label_choice(theme, self.game())[0], "shape")       # a fitting picture beats both

    def test_the_editor_lists_logo_on_art_and_a_pick_sticks(self):
        picture(self.data / "boxart" / "gbc" / "Game.jpg", 600, 900)
        hero = picture(self.shapes / "hero.jpg", 1280, 400)
        self.logo_png()
        g = self.game()
        theme = SimpleNamespace(cart_games={g.key: {"label": str(hero)}})
        self.assertEqual(art.label_choice(theme, g), ("compose", hero))
        self.assertEqual(studio.KIND_NAMES["compose"], "Logo on art")
        listed = studio.label_choices(g)
        self.assertEqual([k for k, _ in listed], ["art", "compose", "text"])   # no hero / logo / logo.json alone
        self.assertIn(("compose", hero), listed)

    def test_the_new_kinds_survive_the_library_cache(self):
        from cartshelf import library_cache
        picture(self.data / "boxart" / "gbc" / "Game.jpg", 600, 900)
        picture(self.shapes / "hero.jpg", 1280, 400)
        self.logo_png()
        (self.shapes / "logo.json").write_text("{}", encoding="utf-8")
        lib = {"gbc": [self.game()]}
        path = self.root / "cache" / "library.json"
        library_cache.save(path, lib, self.roms, self.data / "labels")
        back = library_cache.load(path, self.roms, self.data / "labels")
        self.assertEqual(back["gbc"][0].choices, lib["gbc"][0].choices)
        self.assertEqual([k for k, _ in back["gbc"][0].choices], ["art", "hero", "logoart", "logo"])

    def test_a_light_logo_gets_a_dark_ellipse_behind_it(self):
        hero = pygame.Surface((400, 400))
        hero.fill((200, 200, 200))
        logo = pygame.Surface((300, 60), pygame.SRCALPHA)
        logo.fill((255, 255, 255, 255))
        out = label_fit.compose(hero, logo, 100, 100)
        self.assertLess(sum(out.get_at((50, 35))[:3]), 3 * 200)          # just above the logo: darkened
        self.assertEqual(out.get_at((50, 3))[:3], (200, 200, 200))         # far from it: the hero as is

    def test_a_new_logo_file_is_a_new_cache_key(self):
        path = self.logo_png()
        a = repr(label_fit.Compose(path))
        os.utime(path, ns=(1, 10 ** 9))
        self.assertNotEqual(a, repr(label_fit.Compose(path)))
        self.assertTrue(label_fit.Compose(path, True).disc)


class PickPerShapeTests(unittest.TestCase):
    """Bug report (0.2.10): Slay the Spire 2 on a disc kept the tall cover with blurred sides,
    because a cover picked in the Cart Editor for its own cart still won on the disc. A picture pick now belongs to the
    shape it was made on; printed-label and "Logo on art" picks fit every shape."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        roms, data = root / "roms", root / "data"
        (roms / "gbc").mkdir(parents=True)
        (roms / "gbc" / "Game.gbc").write_bytes(b"x")
        self.cover = picture(data / "boxart" / "gbc" / "Game.jpg", 600, 900)
        shapes_dir = data / "shapes" / "gbc" / "Game"
        self.hero = picture(shapes_dir / "hero.jpg", 1280, 400)
        logo = pygame.Surface((200, 80), pygame.SRCALPHA)
        logo.fill((*RED, 255))
        pygame.image.save(logo, str(shapes_dir / "logo.png"))
        self.game = scan_system(BY_ID["gbc"], roms, data / "labels")[0]

    def on(self, media):
        from cartshelf import shapes
        base = shapes.base_of(self.game.system)
        self.game.system = shapes.system_in(base, media)
        return self.game

    def test_an_old_pick_stays_on_its_own_cart_but_not_on_a_disc(self):
        theme = SimpleNamespace(cart_games={self.game.key: {"label": str(self.cover)}})      # no label_shape: old
        self.assertEqual(art.label_choice(theme, self.on("gbc")), ("art", self.cover))
        self.assertEqual(art.label_choice(theme, self.on("disc")), ("compose", self.hero))

    def test_a_pick_made_on_the_disc_wins_there_only(self):
        own = {"label": str(self.cover), "label_shape": "disc"}
        theme = SimpleNamespace(cart_games={self.game.key: own})
        self.assertEqual(art.label_choice(theme, self.on("disc")), ("art", self.cover))
        self.assertTrue(art.pick_applies(own, self.game, "disc"))
        self.assertFalse(art.pick_applies(own, self.game, "gbc"))

    def test_printed_and_logo_on_art_picks_fit_every_shape(self):
        for own, kind in (({"label": "text"}, "text"), ({"label": str(self.hero)}, "compose")):
            theme = SimpleNamespace(cart_games={self.game.key: own})
            for media in ("gbc", "disc", "snes"):
                self.assertEqual(art.label_choice(theme, self.on(media))[0], kind, (own, media))


if __name__ == "__main__":
    unittest.main()
