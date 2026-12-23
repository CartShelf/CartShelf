"""The bottom bar while its opening changes width (2026-12-22): only the
middle is made for each width, the pixels are those of the whole pictures, and every console's plastic is made ahead on a thread."""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import bars, scale, slot_door  # noqa: E402

RENDERER = SimpleNamespace(clock_text=lambda: "12:34", _bar_cache={})


def theme(room=True, **colours):
    return SimpleNamespace(bar_style="system", room=lambda: room,
                           console_systems={k: dict(zip(("colour", "finish"), v)) for k, v in colours.items()})


def ground(w=720):
    s = pygame.Surface((w, 480))
    for i in range(48):
        k = (i * 37) % 255
        s.fill((k, 255 - k, (k * 7) % 255), ((i * 53) % w, (i * 29 + 300) % 480, 90, 40))
    return s


def pixels(s) -> bytes:
    return pygame.image.tobytes(s, "RGB")


class Base(unittest.TestCase):
    def setUp(self):
        pygame.init()
        pygame.display.set_mode((720, 480))
        self.addCleanup(scale.set_scale, scale.S)
        self.clear()
        self.addCleanup(self.clear)

    @staticmethod
    def clear():
        bars.forget()
        slot_door.clear()
        bars.CHOSEN[0] = None
        bars.BACK, bars.FRONT = bars.Memo(), bars.Memo()


class SameTests(Base):
    def draw(self, th, sid, width, door=None, W=720):
        """The bar drawn round a cart in the slot, and the same from the whole pictures."""
        got, want = ground(W), ground(W)
        bars.draw_bar_back(got, th, 0, sid, slot_w=width, door=door)
        layers = bars.bar_layers(th, sid, slot_w=width, W=W)
        y = 480 - layers["h"]
        if "top" in layers or layers.face is not None:
            want.blit(layers["top"], (0, y - layers["top"].get_height()))
        want.blit(layers["back"], (0, y))
        for c in (got, want):
            c.fill((200, 30, 90), (W // 2 - 50, 350, 100, 110))
        bars.draw_bar_front(got, RENDERER, th, None, False, system_id=sid, slot_w=width, door=door, doors=door is not None, quiet=True)
        want.blit(layers["shut" if door else "front"], (0, y))
        self.assertTrue(pixels(got) == pixels(want), (sid, width))

    def test_every_console_at_other_widths(self):
        for room in (True, False):
            for sid in bars.CONSOLE_BARS:
                door = (slot_door.KIND[sid], 0.0) if sid in slot_door.KIND else None
                for width in (96, 163.3, 214):
                    self.draw(theme(room), sid, width, door)

    def test_chosen_colours(self):
        for finish in ("solid", "clear", "glossy"):
            self.draw(theme(n64=("#b92a30", finish), psx=("#b92a30", finish)), "n64", 150)
            self.draw(theme(n64=("#b92a30", finish), psx=("#b92a30", finish)), "psx", None)

    def test_another_scale_and_an_uneven_width(self):
        scale.set_scale(1.5)
        self.draw(theme(), "megadrive", 201, W=1281)


class SlideTests(Base):
    def test_a_width_makes_only_its_middle(self):
        a, b = (bars.bar_layers(theme(), "gba", slot_w=w) for w in (120, 122))
        self.assertIsNot(a, b)
        self.assertIs(a.base, b.base)
        self.assertIs(a.face, b.face)
        for name in ("top", "back", "front"):
            self.assertLess(a.middle(name).get_width(), 200)
        self.assertFalse(set(a) & {"back", "front", "plugged", "top"})      # no whole picture for the screen

    def test_nothing_is_kept_while_it_slides_and_it_is_at_rest(self):
        c, th = ground(), theme()
        for width in range(100, 116, 2):
            bars.draw_bar_back(c, th, 0, "gba", slot_w=width)
        self.assertIsNone(bars.BACK.out)
        drawn = []
        for _ in range(3):
            c = ground()
            bars.draw_bar_back(c, th, 0, "gba", slot_w=114)
            drawn.append(pixels(c))
        self.assertEqual(len(set(drawn)), 1)
        self.assertEqual(bars.BACK.hits, 2)

    def test_the_last_used_widths_stay(self):
        first = bars.bar_layers(theme(), "gba", slot_w=100)
        for i in range(bars.BAR_CACHE + 20):
            bars.bar_layers(theme(), "snes", slot_w=60 + 2 * i)
            self.assertIs(bars.bar_layers(theme(), "gba", slot_w=100), first)
        self.assertEqual(len(bars._console_bars), bars.BAR_CACHE)


class AheadTests(Base):
    def test_the_plastics_are_made_on_a_thread(self):
        ids = ["gba", "snes", "psx"]
        bars.warm_ahead(theme(snes=("#b92a30", "solid")), 720, ids).join(30)
        self.assertEqual((len(bars._bases), len(bars._faces), len(bars._inks)), (3, 3, 1))
        base = bars._bases["gba"]
        self.assertEqual(pixels(bars.bar_layers(theme(), "gba").base), pixels(base))
        self.assertEqual(len(bars._bases), 3)

    def test_a_picture_for_the_old_screen_is_not_kept(self):
        real = bars._body_layer

        def body(spec, W):
            bars.forget()                        # the screen is made anew meanwhile
            return real(spec, W)
        bars._body_layer = body
        try:
            bars.warm_ahead(theme(), 720, ["gba", "snes"]).join(30)
        finally:
            bars._body_layer = real
        self.assertEqual(bars._bases, {})
        self.assertNotIn("snes", bars._faces)    # it stopped there


if __name__ == "__main__":
    unittest.main()
