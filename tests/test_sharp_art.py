"""Carts, labels and consoles drawn once at the size they are shown, above 1x (scale.ART; owner, 2026-11-23). 1x stays what it was."""
import hashlib
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art, consoles, profiles, scale, shell_finish as sf, shells, ui  # noqa: E402
from cartshelf.config import ZOOMS, load_config  # noqa: E402


PC = scale.Art(*profiles.PC.art)


class Base(unittest.TestCase):
    def setUp(self):
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        p = mock.patch.object(art, "REST", [None])              # (a Renderer of another test: not here)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(pygame.quit)
        pygame.init()
        art.reset_fonts()
        pygame.display.set_mode((10, 10))
        scale.set_scale(1.0)


class Sizes(Base):
    def test_one_is_as_ever_also_at_a_bigger_canvas_without_it(self):
        for s in (1.0, 1.5, 3.0):
            scale.set_scale(s)
            self.assertEqual((art.base_h(), consoles.base_h()), (260, 220))
            self.assertEqual(art.label_size("gba"), art.label_size("gba", 260))

    def test_as_tall_as_anything_rests_on_the_pc(self):
        scale.set_scale(profiles.PC.draw_scale, PC)
        most = max(ZOOMS.values())
        self.assertGreaterEqual(art.base_h(), ui.box_height("gb", most))
        self.assertLess(art.base_h(), ui.box_height("gb", most) + 5)
        self.assertGreaterEqual(consoles.base_h(), ui.console_height(1.0) * most)

    def test_the_old_numbers(self):
        self.assertEqual(scale.OLD, (art.BASE_H, consoles.BASE_H, 0))

    def test_only_the_pc_profile_also_at_another_drawing_scale(self):
        self.assertEqual([n for n, p in profiles.PROFILES.items() if profiles.art_for(p)], ["pc"])
        with tempfile.TemporaryDirectory() as t:
            for profile, want in (("pc", PC), ("rg34xx-sp", scale.OLD), ("desktop-dev", scale.OLD)):
                load_config(t, t, True, True, 1, False, profile=profile)
                self.assertEqual(scale.ART, want, profile)


class DrawnConsoles(Base):
    def test_lines_and_corners_grow_with_the_picture(self):
        for sid in consoles.CONSOLES:
            scale.set_scale(1.0)
            small = consoles.render_console(sid, 220)
            scale.set_scale(1.5, PC)
            big = consoles.render_console(sid, 412)
            back = pygame.transform.smoothscale(big, small.get_size())
            w, h = small.get_size()
            off = [abs(small.get_at((x, y))[i] - back.get_at((x, y))[i]) for x in range(0, w, 2) for y in range(0, h, 2) for i in (3,)]
            self.assertLess(sum(off) / len(off), 5.0, sid)                    # the outline (the corners' roundness)
            off = [abs(p - q) for x in range(0, w, 2) for y in range(0, h, 2) for p, q in zip(small.get_at((x, y))[:3], back.get_at((x, y))[:3])
                   if small.get_at((x, y)).a > 250]
            self.assertLess(sum(off) / len(off), 9.0, sid)

    def test_every_fixed_size_grows(self):
        seen = {}
        real = {n: getattr(pygame.draw, n) for n in ("line", "circle", "polygon", "rect")}

        def spy(name):
            def call(*a, **k):
                out[-1].append((name, a[at] if len(a) > (at := 3 if name in ("rect", "polygon") else 4) else None, k.get("border_radius")))
                return real[name](*a, **k)
            return call
        for sid in consoles.CONSOLES:
            out = []
            for s, a, h in ((1.0, scale.OLD, 220), (1.5, PC, 440)):
                scale.set_scale(s, a)
                out.append([])
                with mock.patch.multiple(pygame.draw, **{n: spy(n) for n in real}):
                    consoles.render_console(sid, h)
            for one, two in zip(*out):
                for x, y in zip(one[1:], two[1:]):
                    if x:
                        self.assertLessEqual(abs(y - 2 * x), 1, (sid, one, two))
            seen[sid] = len(out[0])
        self.assertTrue(all(seen.values()))


class Printed(Base):
    def test_the_title_s_shadow_grows_along(self):
        self.assertEqual((art._print(1), art._print(2)), (1, 2))
        scale.set_scale(1.5, PC)
        for zoom, want in ((1.0, (1, 3)), (1.3, (2, 3))):
            art.REST[0] = lambda media, z=zoom: ui.box_height(media, z)
            self.assertEqual((art._print(1), art._print(2)), want)


class AsShown(Base):
    """Drawn at exactly the height it is shown: smoothscale loses brightness each time it makes a picture smaller."""
    def setUp(self):
        super().setUp()
        scale.set_scale(1.5, PC)
        self.zoom = 1.0
        art.REST[0] = lambda media: ui.box_height(media, self.zoom)

    def test_every_shape_at_every_games_size(self):
        from cartshelf import shapes
        for self.zoom in ZOOMS.values():
            for media, _ in shapes.choices():
                q = int(round(ui.box_height(media, self.zoom) / 4)) * 4
                self.assertEqual(art.base_h(media), q, (media, self.zoom))
                self.assertEqual(art.label_size(media)[1], art.label_size(media, q)[1])

    def test_no_darker_and_no_thinner_than_it_was(self):
        def plastic(tall):
            s = art.render_media("gb", None, "T", "x", tall)
            w, h = s.get_size()
            return smooth(s, (round(w * 336 / h), 336)).get_at((round(w * 336 / h) // 2, round(336 * .95)))
        smooth = art.smoothscale
        old, new = plastic(260), plastic(None)
        self.assertEqual(new.a, 255)
        for a, b in zip(old[:3], new[:3]):
            self.assertLessEqual(abs(a - b), 2)

    def test_the_same_picture_at_every_games_size(self):
        """Pictures right on the edge of fitting a label (1.1 x its shape) or of a crop (1.3 x)."""
        from types import SimpleNamespace
        from cartshelf import shapes
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for media, _ in shapes.choices():
            w, h = art.label_size(media, 260)
            files = []
            for n, k in enumerate((1.095, 1.099, 1.1, 1.101, 1.105, 1 / 1.1, 1.3, 1 / 1.3)):
                files.append(Path(tmp.name, f"{media}{n}.png"))
                pygame.image.save(pygame.Surface((max(1, round(w * k * 2)), h * 2)), str(files[-1]))
            got = set()
            for self.zoom in ZOOMS.values():
                for first in files:
                    others = [f for f in files if f != first]
                    g = SimpleNamespace(system=SimpleNamespace(media=media), choices=[("art", first)] + [("shape", f) for f in others])
                    got.add((first, art.shape_pick(g, ("art", first)), shapes.best_choice(g, media)))
            self.assertEqual(len(got), len(files), media)

    def test_the_renderer_says_the_sizes_before_the_cache_is_made(self):
        with tempfile.TemporaryDirectory() as t:
            cfg = load_config(t, t, True, True, 1, False, profile="pc")
            art.REST[0] = None
            r = ui.Renderer(cfg)
            r.art.base["x"] = pygame.Surface((4, 4))
            r.art.begin_frame()
            self.assertIn("x", r.art.base)

    def test_another_games_size_starts_anew(self):
        c = art.ArtCache()
        c.base["x"] = c.scaled["y"] = pygame.Surface((4, 4))
        c.begin_frame()
        self.assertTrue(c.base and c.scaled)
        self.zoom = 1.3
        c.begin_frame()
        self.assertFalse(c.base or c.scaled)

    def test_not_for_the_handheld(self):
        scale.set_scale(1.0)
        self.assertEqual(art.base_h("gba"), 260)


class Pictures(Base):
    def test_a_cart_and_its_label_come_at_the_new_size(self):
        scale.set_scale(1.5, PC)
        self.assertEqual(art.render_media("gba", None, "T", "GBA").get_height(), 440)
        self.assertEqual(art.standin("gba", "GBA").get_height(), 440)

    def scan(self, w, h):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        s = pygame.Surface((w + 20, h + 20), pygame.SRCALPHA)
        pygame.draw.rect(s, (200, 60, 60, 255), (10, 10, w, h))
        path = Path(tmp.name, "s.png")
        pygame.image.save(s, str(path))
        return path

    def test_a_small_scan_is_not_enlarged_a_big_one_is_as_tall_as_shown(self):
        scale.set_scale(1.5, PC)
        for (w, h), tall in (((320, 300), 300), ((200, 180), 260), ((900, 1000), 440)):
            got = art.whole_photo(self.scan(w, h), 440, 440)
            self.assertLessEqual(abs(got.get_height() - tall), 1 if w < h * 1.02 else 24, (w, h))
            self.assertLessEqual(got.get_height(), 440)
        scale.set_scale(1.0)
        for tall in (260, 440):                                     # the handheld's: as ever, whatever is asked for
            self.assertEqual(art.whole_photo(self.scan(100, 90), tall, tall).get_height(), tall)

    def test_a_picture_shown_whole_keeps_its_pixels(self):
        scale.set_scale(1.5, PC)
        w, h = art.label_size("gba")
        for size in ((round(w * 1.4), h + 40), (round(h * .55), round(h * .8)), (round(w * .75), round(h * 1.3))):    # wide, a tall cover, between
            path = self.scan(*size)
            got = art.ArtCache._fit(path, w, h, "gba", None)
            self.assertGreaterEqual(got.get_height() / (size[1] + 20) + .01, min(1.0, got.get_width() / (size[0] + 20), h / (size[1] + 20)), size)
            whole = min(got.get_width() / (size[0] + 20), got.get_height() / (size[1] + 20))          # how big it is drawn when shown whole
            self.assertGreaterEqual(whole + .01, min(1.0, w / (size[0] + 20), h / (size[1] + 20)), size)

    def test_an_icon_s_label_stays_its_full_size(self):
        from cartshelf import label_fit
        scale.set_scale(1.5, PC)
        path = self.scan(236, 236)                                  # a 256 px icon
        for media in ("gba", "nes", "port"):
            w, h = art.label_size(media)
            self.assertEqual(art.ArtCache._fit(path, w, h, "user-p", label_fit.Icon()).get_size(), (w, h), media)

    def test_a_label_is_kept_no_bigger_than_its_picture(self):
        scale.set_scale(1.5, PC)
        w, h = art.label_size("gba")
        for k, want in ((2.0, 1.0), (.8, .8), (.2, .5)):
            path = self.scan(round(w * k) - 20, round(h * k) - 20)
            got = art.ArtCache._fit(path, w, h, "gba", None)
            self.assertLessEqual(abs(got.get_height() - h * want), 2, k)
            self.assertLessEqual(abs(got.get_width() - w * want), 2, k)
            self.assertEqual(art.render_media("gba", got, "T", "x").get_height(), 440)
            self.assertEqual(art.image_label(path, w, h, "gba").get_size(), (w, h))             # the Cart Editor's tiles
        scale.set_scale(1.5)
        self.assertEqual(art.ArtCache._fit(path, w, h, "gba", None).get_size(), (w, h))

    def test_console_pictures_are_not_enlarged_here(self):
        path = self.scan(280, 280)
        scale.set_scale(1.5, PC)
        for height, tall in ((220, 220), (412, 300), (250, 300)):
            got = consoles.load_picture(path.stem, height, [path.parent])
            self.assertEqual(got.get_height(), tall)


def digest(s):
    return hashlib.md5(pygame.image.tobytes(s, "RGBA")).hexdigest()


class Finishes(Base):
    def old_glitter(self, out, seed, colour):
        rng = random.Random(seed)
        w, h = out.get_size()
        light = tuple(min(255, int(c + (255 - c) * 0.7)) for c in colour)
        spots = set()
        for _ in range(int(w * h * 0.012)):
            x, y = rng.randrange(w), rng.randrange(h)
            if out.get_at((x, y)).a > 200:
                spots.add((x, y))
                if rng.random() < 0.3 and x + 1 < w and out.get_at((x + 1, y)).a > 200:
                    spots.add((x + 1, y))
        return spots, light

    def test_glitter_the_same_specks_at_the_same_places_as_big(self):
        light = (200, 210, 220)
        small = pygame.Surface((300, 260), pygame.SRCALPHA)
        small.fill((20, 30, 40, 255))
        spots, light = self.old_glitter(small, 7, (20, 30, 40))
        k = 440 / 260
        big = pygame.Surface((round(300 * k), 440), pygame.SRCALPHA)
        big.fill((20, 30, 40, 255))
        shells._big_specks(big, random.Random(7), light, k)
        share = sum(big.get_at((x, y))[:3] == light for x in range(0, big.get_width(), 2) for y in range(0, 440, 2)) / (big.get_width() * 440 / 4)
        self.assertAlmostEqual(share, len(spots) / (300 * 260), delta=0.004)
        for x, y in list(spots)[:200]:
            self.assertEqual(big.get_at((min(big.get_width() - 1, int((x + .5) * k)), min(439, int((y + .5) * k))))[:3], light)

    def test_up_to_the_old_size_every_finish_is_pixel_for_pixel_the_old_code(self):
        for media in ("gba", "md", "disc"):
            for finish in ("glitter", "clear", "glossy", "solid"):
                a = art.render_media(media, None, "T", "x", 260, ((40, 90, 200), finish))
                b = art.render_media(media, None, "T", "x", None, ((40, 90, 200), finish))
                self.assertEqual(digest(a), digest(b), (media, finish))

    def test_the_tall_board_is_the_small_one_drawn_finer(self):
        small = sf.cart_board(246, 208)
        k = 352 / 208
        scale.set_scale(1.5, PC)
        tall = sf.cart_board(round(246 * k), 352)
        back = pygame.transform.smoothscale(tall, (246, 208))
        off = [sum(abs(p - q) for p, q in zip(small.get_at((x, y))[:3], back.get_at((x, y))[:3])) for x in range(0, 246, 3) for y in range(0, 208, 3)]
        self.assertLess(sum(off) / len(off), 45)

    def test_every_finish_of_every_shape_draws_at_the_new_size(self):
        scale.set_scale(1.5, PC)
        from cartshelf import shapes
        for media, _ in shapes.choices():
            for finish in ("glitter", "clear", "glossy", "solid"):
                self.assertEqual(art.render_media(media, None, "T", "x", None, ((200, 60, 40), finish)).get_height(), 440, (media, finish))


class Memory(Base):
    def fill(self, cache, n):
        for i in range(n):
            cache[i] = pygame.Surface((500, 500), pygame.SRCALPHA)            # 1 MB

    def test_the_oldest_go_by_size_only_with_taller_pictures(self):
        for a, left in ((scale.OLD, (art.ArtCache().base_limit, art.ArtCache().scaled_limit)), (scale.Art(440, 412, 100), (100, 50))):
            for s in (1.0, 1.5):                        # the budget holds at any drawing scale
                scale.set_scale(s, a)
                c = art.ArtCache()
                for cache in (c.base, c.scaled):
                    self.fill(cache, 300)
                c._fit_memory()
                for cache, n in zip((c.base, c.scaled), left):
                    self.assertLessEqual(abs(len(cache) - n), 5)
                    self.assertEqual(list(cache), list(range(300 - len(cache), 300)))          # in the order they always went

    def test_small_pictures_are_not_counted_out(self):
        scale.set_scale(1.5, PC)
        c = art.ArtCache()
        for i in range(c.base_limit * 2):
            c.base[i] = pygame.Surface((10, 10), pygame.SRCALPHA)
        c._fit_memory()
        self.assertEqual(len(c.base), c.base_limit * 2)

    def test_tinted_shells_too(self):
        scale.set_scale(1.0, scale.Art(440, 412, 40))
        c = shells.ShellCache()
        for i in range(30):
            c.get(i, lambda: pygame.Surface((500, 500), pygame.SRCALPHA))
        self.assertLessEqual(len(c.items), 11)
        self.assertIn(29, c.items)

    def test_a_still_shelf_never_evicts_what_it_shows(self):
        one = PC.cart * PC.cart * 1.75 * 4 / 2 ** 20
        self.assertGreater(PC.mb / 2 / one, 40)


if __name__ == "__main__":
    unittest.main()
