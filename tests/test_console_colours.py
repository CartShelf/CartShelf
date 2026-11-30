"""#27 step 1: the colour of a console's bottom bar (console_colours.py, bars.py, menus.console_colour_menu)."""
import json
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

from cartshelf import bars, battery_icon, menus, slot_door  # noqa: E402
from cartshelf import console_colours as cc  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.theme import Theme  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared

NONE = SimpleNamespace(bar_style="system", console_systems={})


def theme(sid, colour, finish="solid", **more):
    return SimpleNamespace(bar_style="system", console_systems={sid: {"colour": colour, "finish": finish, **more}})


def pixels(s):
    return pygame.image.tobytes(s, "RGBA")


class Base(unittest.TestCase):
    def setUp(self):
        pygame.display.init()
        pygame.display.set_mode((720, 480))
        pygame.font.init()
        self.clear()
        self.addCleanup(self.clear)

    @staticmethod
    def clear():
        bars.CHOSEN[0] = None
        bars._console_bars.clear()
        bars._bases.clear()
        bars._inks.clear()
        slot_door.clear()


class BarTests(Base):
    def test_nothing_chosen_is_as_drawn(self):
        for sid in bars.CONSOLE_BARS:
            bars.CHOSEN[0] = None
            plain = {k: pixels(v) for k, v in bars._console_layers(sid).items() if k in ("back", "front", "plugged")}
            self.clear()
            for th in (NONE, SimpleNamespace(bar_style="system"), SimpleNamespace(bar_style="system", console_systems="?"),
                       SimpleNamespace(bar_style="system", console_systems={sid: "?"}), theme(sid, "red"), theme(sid, None), theme(sid, "#12345"),
                       theme("other", "#112233")):
                got = bars.bar_layers(th, sid)
                bars.CHOSEN[0] = th
                self.assertIs(bars.spec_of(sid), bars.CONSOLE_BARS[sid])
                self.assertNotIn("battery", got)
            self.assertEqual({k: pixels(v) for k, v in bars._console_layers(sid).items() if k in plain}, plain, sid)

    def test_a_colour_is_that_console_only_and_both_stay_ready(self):
        th = theme("n64", "#c9a445")
        gold, gba = bars.bar_layers(th, "n64"), bars.bar_layers(th, "gba")
        self.assertIs(bars.bar_layers(th, "n64"), gold)
        drawn = bars.bar_layers(NONE, "n64")
        self.assertIsNot(drawn, gold)
        self.assertIs(bars.bar_layers(NONE, "gba"), gba)
        self.assertIs(bars.bar_layers(th, "n64"), gold)
        r, g, b = gold["front"].get_at((90, 30))[:3]
        self.assertGreater(r, b + 60)
        self.assertEqual(gold["notch"], drawn["notch"])
        self.assertEqual(pygame.mask.from_surface(gold["front"]).count(), pygame.mask.from_surface(drawn["front"]).count())     # the same shapes

    def test_clear_shows_a_board_and_is_not_solid(self):
        a, b = bars.bar_layers(theme("n64", "#7a3fa6", "clear"), "n64"), bars.bar_layers(theme("n64", "#7a3fa6"), "n64")
        self.assertNotEqual(pixels(a["front"]), pixels(b["front"]))
        row = {a["front"].get_at((x, 40))[:3] for x in range(8, 240)}
        self.assertGreater(max(max(v) - min(w) for v in row for w in row), 40)
        board = cc.board(720, 58)
        self.assertIs(cc.board(720, 58), board)

    def test_the_text_can_be_read(self):
        for sid, pal in cc.PALETTES.items():
            for name, colour, finish in pal if sid in bars.CONSOLE_BARS else ():
                layers = bars.bar_layers(theme(sid, colour, finish), sid)
                px = cc.under_text(bars._bases[(sid, bars.spec_of(sid)["own"])])
                seen = [cc.contrast(layers["text"], p) for p in px]
                self.assertIn(layers["text"], (cc.NEAR_BLACK, cc.WHITE))
                self.assertGreaterEqual(sum(seen) / len(seen), 4.45, f"{sid} {name}")
                self.assertGreaterEqual(min(seen), 3.4, f"{sid} {name}")

    def test_the_text_can_be_read_on_every_glossy_bar(self):
        for sid, pal in cc.PALETTES.items():
            for name, colour, _ in pal if sid in bars.CONSOLE_BARS else ():
                layers = bars.bar_layers(theme(sid, colour, "glossy"), sid)
                seen = [cc.contrast(layers["text"], p) for p in cc.under_text(bars._bases[(sid, bars.spec_of(sid)["own"])])]
                self.assertGreaterEqual(sum(seen) / len(seen), 4.45, f"{sid} {name}")
                self.assertGreaterEqual(min(seen), 3.4, f"{sid} {name}")

    def test_a_glossy_bar(self):
        matte, gloss, clear = (bars.bar_layers(theme("gba", "#b92a30", f), "gba")["front"] for f in ("solid", "glossy", "clear"))
        self.assertEqual(len({pixels(x) for x in (matte, gloss, clear)}), 3)
        self.assertGreater(sum(gloss.get_at((300 if gloss.get_at((300, 5)).a else 20, 5))[:3]), sum(gloss.get_at((20, 30))[:3]) + 100)     # the shine band
        self.assertEqual(pixels(bars.bar_layers(theme("gba", "#b92a30", "nonsense"), "gba")["front"]), pixels(matte))
        for w in (852, 1280):
            self.assertEqual(cc.glossy_body((20, 90, 200), w).get_size(), (w, 58))

    def test_the_battery_is_filled_in_the_text_colour_where_its_green_is_dull(self):
        self.assertEqual(bars.bar_layers(theme("n64", "#c9a445"), "n64")["battery"], cc.NEAR_BLACK)
        self.assertIsNone(bars.bar_layers(theme("n64", "#3e3e42"), "n64")["battery"])
        plain, filled = battery_icon.icon(80, False, (12, 12, 14)), battery_icon.icon(80, False, (12, 12, 14), (12, 12, 14))
        self.assertNotEqual(pixels(plain), pixels(filled))
        self.assertEqual(pixels(battery_icon.icon(15, False, (12, 12, 14))), pixels(battery_icon.icon(15, False, (12, 12, 14), (12, 12, 14))))   # red

    def test_nothing_under_the_clock_and_the_battery(self):
        for w in (720, 852, 1280):
            b = cc.board(w, 58)
            for x in list(range(0, 120)) + list(range(w - 120, w)):
                self.assertEqual({b.get_at((x, y))[:3] for y in range(58)}, {(46, 74, 60)}, (w, x))

    def test_the_door_follows(self):
        bars.bar_layers(NONE, "n64")
        drawn = pixels(slot_door.plate("n64", 214))
        bars.bar_layers(theme("n64", "#c9a445"), "n64")
        self.assertNotEqual(pixels(slot_door.plate("n64", 214)), drawn)
        bars.bar_layers(NONE, "n64")
        self.assertEqual(pixels(slot_door.plate("n64", 214)), drawn)

    def test_names(self):
        self.assertEqual(cc.name_of(NONE, "n64"), cc.DRAWN)
        self.assertEqual(cc.name_of(theme("n64", "#7A3FA6", "clear"), "n64"), "Clear purple")
        self.assertEqual(cc.name_of(theme("n64", "#7a3fa6"), "n64"), cc.CUSTOM)
        self.assertEqual(cc.name_of(theme("n64", "#c9a445", hsv=[44, 66, 79]), "n64"), cc.CUSTOM)
        self.assertEqual(sum(len(p) for p in cc.PALETTES.values()), 133)
        self.assertEqual(cc.palette("snes"), ())                      # no known ones: the sliders only
        for sid, pal in cc.PALETTES.items():
            self.assertEqual(len({n for n, _, _ in pal}), len(pal), sid)
            for _, c, f in pal:
                self.assertIsNotNone(cc.parse(c))
                self.assertIn(f, (cc.SOLID, cc.CLEAR))
        self.assertTrue(set(cc.PALETTES) <= set(bars.CONSOLE_BARS) | {"gamegear"})


class ConsoleTests(Base):
    """Step 2: the drawn console in another colour (recolour)."""

    def pic(self, sid):
        from cartshelf.consoles import load_picture
        return load_picture(sid, 220, [Path(cc.__file__).resolve().parent.parent / "assets" / "consoles_drawn"])

    def test_the_body_changes_the_rest_stays(self):
        for sid, body, stays in (("n64", (0.5, 0.65), ((0.185, 0.24), (0.5, 0.11))), ("gba", (0.5, 0.94), ((0.5, 0.45), (0.82, 0.178))),
                                 ("snes", (0.1, 0.5), ((0.23, 0.53),)), ("nes", (0.3, 0.4), ((0.9, 0.5), (0.39, 0.916)))):
            pic = self.pic(sid)
            got = cc.recolour(pic, sid, (200, 40, 40))
            w, h = pic.get_size()
            self.assertEqual(got.get_size(), (w, h))
            p = got.get_at((round(body[0] * w), round(body[1] * h)))
            self.assertGreater(p.r, p.b + 60, sid)
            for x, y in stays:
                at = (round(x * w), round(y * h))
                self.assertLess(max(abs(a - b) for a, b in zip(got.get_at(at)[:3], pic.get_at(at)[:3])), 24, (sid, x, y))

    def test_the_body_has_the_colour_itself(self):
        for sid, at in (("gbc", (0.5, 0.55)), ("gba", (0.5, 0.955)), ("n64", (0.5, 0.65)), ("psx", (0.08, 0.6)), ("wii", (0.2, 0.5))):
            pic = self.pic(sid)
            for rgb in ((106, 62, 156), (200, 190, 40)):
                got = cc.recolour(pic, sid, rgb)
                p = got.get_at((round(at[0] * pic.get_width()), round(at[1] * pic.get_height())))[:3]
                self.assertLess(max(abs(a - b) for a, b in zip(p, rgb)), 26, (sid, rgb, p))

    def test_every_drawn_console_and_its_outline(self):
        from cartshelf.console_shapes import SHAPES
        root = Path(cc.__file__).resolve().parent.parent / "assets" / "consoles_drawn"
        self.assertEqual({f.stem for f in root.glob("*.png")}, set(SHAPES))
        for sid in SHAPES:
            pic = self.pic(sid)
            for finish, _ in cc.FINISHES:
                got = cc.recolour(pic, sid, (40, 90, 200), finish)
                self.assertEqual(pygame.image.tobytes(got, "RGBA")[3::4], pygame.image.tobytes(pic, "RGBA")[3::4], sid)
                self.assertNotEqual(pixels(got), pixels(pic))
        self.assertTrue(set(cc.PALETTES) <= set(SHAPES))

    def test_clear_has_light_at_the_top_and_bottom_only(self):
        pic = self.pic("wii")                               # (a console without a board inside)
        self.assertNotIn("wii", cc.SEE_THROUGH)
        a, b = cc.recolour(pic, "wii", (122, 63, 166)), cc.recolour(pic, "wii", (122, 63, 166), cc.CLEAR)
        w, h = pic.get_size()
        self.assertEqual(a.get_at((w // 5, round(h * 0.6))), b.get_at((w // 5, round(h * 0.6))))
        for y in (0.04, 0.97):
            self.assertGreater(sum(b.get_at((w // 5, round(h * y)))[:3]), sum(a.get_at((w // 5, round(h * y)))[:3]) + 30)

    def clear_and_shell(self, sid, height=220, rgb=(238, 138, 44)):
        """(the clear console, the same one without its board, the drawn picture)."""
        from cartshelf.consoles import load_picture
        pic = load_picture(sid, height, [Path(cc.__file__).resolve().parent.parent / "assets" / "consoles_drawn"])
        got = cc.recolour(pic, sid, rgb, cc.CLEAR)
        with mock.patch.object(cc, "SEE_THROUGH", ()):
            return got, cc.recolour(pic, sid, rgb, cc.CLEAR), pic

    @staticmethod
    def far(a, b, x, y):
        return max(abs(p - q) for p, q in zip(a.get_at((x, y))[:3], b.get_at((x, y))[:3]))

    def test_the_owners_consoles_show_a_board(self):
        self.assertEqual(cc.SEE_THROUGH, ("n64", "gbc", "gb", "gba", "dreamcast", "xbox", "ps2"))   # one at a time, after the owner has seen each
        self.assertEqual(cc.BOARD_LIGHT, 0.5)               # the owner's A
        for height in (110, 220, 630):
            got, shell, pic = self.clear_and_shell("n64", height)
            w, h = pic.get_size()
            spots = [(x, y) for x in range(w // 10, w * 9 // 10, 3) for y in range(round(h * .5), round(h * .72), 3)]
            changed = [s for s in spots if self.far(got, shell, *s) > 12]
            self.assertGreater(len(changed), len(spots) * .5, height)
            tones = {got.get_at(s)[:3] for s in changed}
            self.assertGreater(len(tones), 20, height)                        # parts, not one flat colour

    def test_nothing_covers_the_slot_the_keys_the_panel_and_the_word(self):
        from cartshelf.console_shapes import SHAPES
        for height in (110, 220, 630):
            got, shell, pic = self.clear_and_shell("n64", height)
            w, h = pic.get_size()
            (mm_w, mm_h), _, parts, _ink = SHAPES["n64"]
            for x, y, pw, ph, r, body in parts:
                at = (round((x + pw / 2) / mm_w * w), round((y + ph / 2) / mm_h * h))
                if not body:
                    self.assertLessEqual(self.far(got, shell, *at), 2, (height, x, y))
            own = pygame.transform.grayscale(pic).get_at((round(w * .5), round(h * .65)))[0]
            grey = pygame.transform.grayscale(pic)
            bright = [(x, y) for x in range(w) for y in range(h) if grey.get_at((x, y))[0] > own * 1.3 and pic.get_at((x, y))[3] > 250]
            self.assertTrue(bright)
            self.assertLessEqual(max(self.far(got, shell, *p) for p in bright), 2, height)
            rim = max(3, round(h * .03))
            self.assertLessEqual(max(self.far(got, shell, x, 1) for x in range(w // 4, w * 3 // 4)), 2)       # the shell's own edge
            self.assertLessEqual(max(self.far(got, shell, x, h - rim // 2 - 1) for x in range(w // 4, w * 3 // 4)), 2)

    def test_no_board_on_the_edge_of_a_key(self):
        """GBC, Clear: its Start and Select were half in two tones (UI, 2026-11-24)."""
        from cartshelf.console_shapes import SHAPES
        got, shell, pic = self.clear_and_shell("gbc", 440, (214, 216, 220))
        w, h = pic.get_size()
        (mm_w, mm_h), _, parts, _ink = SHAPES["gbc"]
        for x, y, pw, ph, r, body in parts:
            for fx in (.2, .5, .8):
                for fy in (.15, .5, .85):
                    at = (round((x + pw * fx) / mm_w * w), round((y + ph * fy) / mm_h * h))
                    self.assertLessEqual(self.far(got, shell, *at), 2, (x, y, fx, fy))

    def test_moulded_holes_still_show_on_the_board(self):
        """The GBC's speaker: its holes are only a little darker than the body (found on its first picture)."""
        from cartshelf.consoles import load_picture
        pic = load_picture("gbc", 440, [Path(cc.__file__).resolve().parent.parent / "assets" / "consoles_drawn"])
        w, h = pic.get_size()
        area = pygame.Rect(round(w * .68), round(h * .82), round(w * .24), round(h * .12))
        grey = pygame.transform.grayscale(pic)
        spots = [(x, y) for x in range(area.left, area.right) for y in range(area.top, area.bottom)]
        set_of = set(spots)
        light = sorted(grey.get_at(s)[0] for s in spots)
        holes = [s for s in spots if grey.get_at(s)[0] < light[len(light) // 2] * .93]
        self.assertGreater(len(holes), 30)
        with mock.patch.object(cc, "SEE_THROUGH", ("gbc",)):
            got = pygame.transform.grayscale(cc.recolour(pic, "gbc", (95, 174, 76), cc.CLEAR))
        dark = set(holes)
        seen = far = 0
        for x, y in holes:                                                   # each against the flat plastic round it
            near = [got.get_at((x + i, y + k))[0] for i in range(-4, 5) for k in range(-4, 5)
                    if (x + i, y + k) not in dark and (x + i, y + k) in set_of]
            if near:
                seen, far = seen + 1, far + sorted(near)[len(near) // 2] - got.get_at((x, y))[0]
        self.assertGreater(seen, 30)
        self.assertGreater(far / seen, 8)

    def gbc(self, height, rgb, finish):
        from cartshelf.consoles import load_picture
        pic = load_picture("gbc", height, [Path(cc.__file__).resolve().parent.parent / "assets" / "consoles_drawn"])
        return pic, cc.recolour(pic, "gbc", rgb, finish)

    def test_no_yellow_is_left_on_a_recoloured_gbc(self):
        """Owner, 2026-11-24: the thin edge round its keys and screen, the drawn yellow body's."""
        def yellow(surf):
            w, h = surf.get_size()
            return [(x, y) for x in range(w) for y in range(h) for c in (surf.get_at((x, y)),)
                    if c[3] > 200 and min(c[0], c[1]) > 70 and min(c[0], c[1]) - c[2] > 62]
        for height in (110, 148, 220, 440, 630):
            for rgb in ((106, 62, 156), (214, 216, 220), (40, 90, 200)):
                for finish, _ in cc.FINISHES:
                    self.assertEqual(yellow(self.gbc(height, rgb, finish)[1]), [], (height, rgb, finish))
        with mock.patch.object(cc, "OWN_EDGES", ()), mock.patch.object(cc, "STRAYS", ()):
            self.assertGreater(len(yellow(self.gbc(440, (106, 62, 156), cc.SOLID)[1])), 500)     # it was there

    def test_the_gbcs_screen_light_word_and_keys_stay(self):
        for height in (220, 440):
            pic, got = self.gbc(height, (106, 62, 156), cc.SOLID)
            w, h = pic.get_size()
            for x, y in ((.5, .24), (.3, .1), (.215, .66), (.76, .63), (.65, .67)):              # screen, its frame, keys
                at = (round(x * w), round(y * h))
                self.assertLessEqual(self.far(got, pic, *at), 2, (height, x, y))
            lit = [(x, y) for x in range(round(w * .1), round(w * .2)) for y in range(round(h * .2), round(h * .25))]
            self.assertTrue(any(got.get_at(s)[0] > got.get_at(s)[1] + 50 for s in lit), height)  # still red
            word = [(x, y) for x in range(w // 3, w * 2 // 3) for y in range(round(h * .40), round(h * .46)) if min(pic.get_at((x, y))[:3]) > 150]
            self.assertTrue(word)
            self.assertLessEqual(max(self.far(got, pic, *s) for s in word), 2)

    def test_only_the_gbc_has_dark_lines_to_lose(self):
        self.assertEqual(cc.STRAYS, ("gbc",))
        for sid in cc.PALETTES:
            if sid != "gbc":
                with mock.patch.object(cc, "_dark_strays", side_effect=AssertionError(sid)):
                    cc.recolour(self.pic(sid), sid, (40, 90, 200))

    def test_pale_edges_go_and_the_parts_stay(self):
        """Owner, 2026-11-24: every light console had a pale edge of the drawn body round its keys, slots and screens."""
        from cartshelf.console_shapes import SHAPES
        from cartshelf.consoles import load_picture
        self.assertNotIn("gba", cc.OWN_EDGES)
        for sid in cc.OWN_EDGES:
            if sid == "gbc":
                continue                                                          # (its own tests)
            pic = load_picture(sid, 440, [Path(cc.__file__).resolve().parent.parent / "assets" / "consoles_drawn"])
            w, h = pic.get_size()
            (mm_w, mm_h), own, parts, _ink = SHAPES[sid]
            parts = [p for p in parts if not p[5]]
            body = cc.parse(own)
            ring = set()
            for x, y, pw, ph, r, _ in parts:
                middle = pic.get_at((round((x + pw / 2) / mm_w * w), round((y + ph / 2) / mm_h * h)))
                inside = any((a, c, d, e) != (x, y, pw, ph) and a <= x and c <= y and a + d >= x + pw and c + e >= y + ph for a, c, d, e, *_o in parts)
                if inside or max(abs(middle[k] - body[k]) for k in range(3)) < 100:
                    continue                          # in another part (not on the body), or a key nearly as pale as the body
                box = pygame.Rect(round(x / mm_w * w), round(y / mm_h * h), max(1, round(pw / mm_w * w)), max(1, round(ph / mm_h * h)))
                for k in range(-2, 2):                                            # a frame 4 px wide on the edge
                    f = box.inflate(-2 * k, -2 * k)
                    ring |= {(u, v) for u in range(f.left, f.right) for v in (f.top, f.bottom - 1)}
                    ring |= {(u, v) for v in range(f.top, f.bottom) for u in (f.left, f.right - 1)}
            ring = {s for s in ring if 0 <= s[0] < w and 0 <= s[1] < h}

            def pale(surf):
                """Edge pixels still showing the drawn body's colour, where the picture had it."""
                return sum(max(abs(surf.get_at(s)[k] - body[k]) for k in range(3)) < 60 and
                           max(abs(pic.get_at(s)[k] - body[k]) for k in range(3)) < 60 for s in ring)
            after = cc.recolour(pic, sid, (40, 90, 200))
            with mock.patch.object(cc, "OWN_EDGES", ()):
                before = cc.recolour(pic, sid, (40, 90, 200))
            self.assertLessEqual(pale(after), pale(before) * .5 + 8, (sid, pale(before), pale(after)))
            for x, y, pw, ph, r, _ in parts:
                if min(pw / mm_w * w, ph / mm_h * h) >= 8:
                    at = (round((x + pw / 2) / mm_w * w), round((y + ph / 2) / mm_h * h))
                    self.assertLessEqual(self.far(after, pic, *at), 6, (sid, x, y))

    def test_every_other_console_and_finish_is_as_it_was(self):
        for sid in cc.PALETTES:
            for finish, _ in cc.FINISHES:
                if sid in cc.SEE_THROUGH and finish == cc.CLEAR:
                    continue
                pic = self.pic(sid)
                with mock.patch.object(cc, "_board_inside", side_effect=AssertionError("no board here")):
                    cc.recolour(pic, sid, (40, 90, 200), finish)

    def test_it_stays_the_consoles_colour(self):
        for rgb in ((238, 138, 44), (95, 182, 214), (47, 158, 92)):           # orange, blue, green
            got, _, pic = self.clear_and_shell("n64", 220, rgb)
            w, h = pic.get_size()
            px = [got.get_at((x, y))[:3] for x in range(w // 8, w * 7 // 8, 4) for y in range(round(h * .5), round(h * .72), 4)]
            mean = [sum(p[c] for p in px) / len(px) for c in range(3)]
            self.assertEqual(max(range(3), key=lambda c: mean[c]), max(range(3), key=lambda c: rgb[c]), (rgb, mean))

    def test_the_board_is_the_same_every_time_and_at_every_size(self):
        self.assertEqual(pixels(cc.console_board(300, 220)), pixels(cc.console_board(300, 220)))
        small, big = cc.console_board(300, 220), pygame.transform.smoothscale(cc.console_board(900, 660), (300, 220))
        far = [max(abs(a - b) for a, b in zip(small.get_at((x, y))[:3], big.get_at((x, y))[:3])) for x in range(0, 300, 3) for y in range(0, 220, 3)]
        self.assertLess(sum(far) / len(far), 30)
        for size in ((1, 1), (3, 2), (8, 60), (60, 8)):
            self.assertEqual(cc.console_board(*size).get_size(), size)

    def test_a_very_wide_console_has_parts_as_big_as_the_others(self):
        """The PS2's picture is 850 x 220 and shown 88 high: on the 200-high grid its parts were tiny."""
        def chip(surf, shown):                                             # the widest run of chip colour, as shown
            w, h = surf.get_size()
            best = 0
            for y in range(0, h, 2):
                run = 0
                for x in range(w):
                    run = run + 1 if surf.get_at((x, y))[:3] == (20, 20, 24) else 0
                    best = max(best, run)
            return best * shown
        n64, ps2 = chip(cc.console_board(301, 220), 210 / 220), chip(cc.console_board(850, 220), 340 / 850)
        self.assertGreater(ps2, n64 * .5)
        for size in ((9, 2), (60, 8), (400, 10), (850, 3)):
            self.assertEqual(cc.console_board(*size).get_size(), size)

    def test_a_tiny_picture_is_no_crash(self):
        for size in ((1, 1), (4, 4), (9, 7)):
            s = pygame.Surface(size, pygame.SRCALPHA)
            s.fill((47, 47, 52, 255))
            self.assertEqual(cc.recolour(s, "n64", (238, 138, 44), cc.CLEAR).get_size(), size)

    def test_made_at_start_up_not_on_the_first_frame(self):
        import tempfile
        from cartshelf.app import App
        from cartshelf.config import load_config
        with tempfile.TemporaryDirectory() as tmp:
            rom = Path(tmp) / "roms" / "n64" / "A.z64"
            rom.parent.mkdir(parents=True)
            rom.write_bytes(b"x")
            data = Path(tmp) / "data"
            data.mkdir()
            (data / "theme.json").write_text(json.dumps({"console_systems": {"n64": {"colour": "#ee8a2c", "finish": "clear"}}}), encoding="utf-8")
            app = App(load_config(str(Path(tmp) / "roms"), str(data), dry_run=True, windowed=True, profile="rg34xx-sp"), headless=True)
            app.renderer.warm_up(app)
            self.assertIn("n64", app.renderer.consoles.base)
            with mock.patch.object(cc, "recolour", side_effect=AssertionError("made on a frame")):
                for k in range(3):
                    app.update(1 / 60, k / 60)
                    app.render()

    def test_glossy_shines_on_the_body_only(self):
        for sid, body, stays in (("n64", (0.5, 0.2), ((0.5, 0.11),)), ("gba", (0.12, 0.2), ((0.5, 0.3), (0.82, 0.39))), ("c64", (0.03, 0.2), ((0.085, 0.32),))):
            pic = self.pic(sid)
            matte, gloss = (cc.recolour(pic, sid, (60, 90, 200), f) for f in (cc.SOLID, cc.GLOSSY))
            w, h = pic.get_size()
            at = (round(body[0] * w), round(body[1] * h))
            self.assertGreater(sum(gloss.get_at(at)[:3]), sum(matte.get_at(at)[:3]) + 30, sid)
            for x, y in stays:
                a, b = (z.get_at((round(x * w), round(y * h)))[:3] for z in (matte, gloss))
                self.assertLess(max(abs(p - q) for p, q in zip(a, b)), 12, (sid, x, y))

    def test_white_stays_white_when_glossy(self):
        pic = self.pic("wii")
        matte, gloss = (cc.recolour(pic, "wii", (240, 240, 244), f) for f in (cc.SOLID, cc.GLOSSY))
        at = (round(0.2 * pic.get_width()), round(0.7 * pic.get_height()))
        self.assertLess(sum(matte.get_at(at)[:3]) - sum(gloss.get_at(at)[:3]), 40)

    def test_an_unknown_console_is_as_it_is(self):
        s = pygame.Surface((40, 30), pygame.SRCALPHA)
        self.assertIs(cc.recolour(s, "steam", (1, 2, 3)), s)


class MenuTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        for sid, ext in (("n64", "z64"), ("gba", "gba")):
            (base / "roms" / sid).mkdir(parents=True)
            (base / "roms" / sid / f"A.{ext}").write_bytes(b"x")
        self.app = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1), headless=True)
        self.addCleanup(pygame.quit)
        self.addCleanup(Base.clear)
        self.file = base / "data" / "theme.json"
        self.app.theme.bar_mode, self.app.theme.bar_style = "all", "charcoal"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("n64"))
        self.app.t += 10
        self.app.menu = menus.console_colour_menu(self.app, "n64").load()

    def item(self, label):
        return next(i for i in self.app.menu.items if i.label == label)

    def saved(self):
        return json.loads(self.file.read_text(encoding="utf-8")).get("console_systems")

    def value(self, label):
        return self.item(label).value

    def test_the_way_to_it(self):
        th = menus.theme_menu(self.app)
        self.assertLessEqual(len(th.items), 7)
        page = next(i for i in th.items if i.label == "Cart colours").action()
        self.assertEqual(page.items[page.sel].label, "Nintendo 64")
        two = page.items[page.sel].action()
        self.assertEqual([i.label for i in two.items], ["Cart colour", "Console colour", "Console Editor"])
        self.assertTrue(two.preview)
        self.assertEqual([i.label for i in two.items[1].action().items], ["Colour", "Hue", "Richness", "Brightness", "Finish", "Systems page too", "Reset"])

    def test_pick_and_back(self):
        self.assertEqual((self.value("Colour"), self.value("Finish")), (cc.DRAWN, cc.SOLID))
        self.item("Colour").set("Clear purple")
        self.assertEqual(self.saved(), {"n64": {"colour": "#7a3fa6", "finish": "clear"}})
        self.assertEqual((self.value("Colour"), self.value("Finish"), self.app.theme.bar_style), ("Clear purple", "clear", "system"))
        self.app.render()
        self.item("Colour").set(cc.DRAWN)
        self.assertEqual(self.saved(), {})
        self.app.render()

    def test_sliders_make_it_custom(self):
        self.item("Colour").set("Gold")
        self.item("Hue").set(200)
        e = self.saved()["n64"]
        self.assertEqual((self.value("Colour"), e["hsv"][0], self.value("Hue")), (cc.CUSTOM, 200, 200))
        self.item("Finish").set("clear")
        self.assertEqual((self.value("Finish"), self.value("Hue")), ("clear", 200))
        self.item("Colour").set("Gold")
        self.assertEqual(self.saved()["n64"], {"colour": "#c9a445", "finish": "solid"})

    def test_custom_and_finish_start_from_the_drawn_one(self):
        self.item("Colour").set(cc.CUSTOM)
        self.assertEqual(self.value("Colour"), cc.CUSTOM)
        self.assertEqual(self.saved()["n64"]["colour"], "#3e3e42")
        self.item("Reset").action()
        self.item("Finish").set("clear")
        self.assertEqual(self.saved()["n64"], {"colour": "#3e3e42", "finish": "clear"})

    def test_reset_at_once(self):
        self.item("Colour").set("Gold")
        self.item("Reset").action()
        self.assertEqual((self.saved(), self.value("Colour")), ({}, cc.DRAWN))
        self.assertEqual(self.app.toast[0], "As drawn again")

    def test_presets_and_reloading_keep_it(self):
        self.item("Colour").set("Gold")
        self.app.theme.apply_preset("classic")
        self.assertEqual(self.app.theme.console_systems["n64"]["colour"], "#c9a445")
        self.app.theme.save()
        self.assertEqual(Theme.load(self.file).console_systems["n64"]["colour"], "#c9a445")

    def test_a_cart_with_another_consoles_bar_has_that_consoles_colour(self):
        """Owner: one setting per real system; whatever the shelf, the bar that is drawn has its own console's colour."""
        from cartshelf import shapes, systems
        self.item("Colour").set("Gold")
        self.app.menu = None
        r = self.app.renderer
        for sid in ("gba", "all"):                                    # a GBA game that shows the N64's bar (Cart Editor > Bottom)
            self.app.mode = "home"
            self.app.enter_shelf([s.id for s in self.app.shelves].index(sid))
            self.app.t += 10
            self.app.fx.clear()
            g = next(g for g in self.app.shelf.games if g.system.id == "gba")
            k = self.app.shelf.games.index(g)
            self.app.state.positions[sid], self.app.cam = k, float(k)
            for own, gold in (({}, False), ({g.key: {"bottom": "n64"}}, True)):
                self.app.theme.cart_games = own
                for _ in range(6):
                    self.app.t += 2
                    r.bottom(self.app)
                sid_now = r.bar_system(self.app)
                self.assertEqual("battery" in bars.bar_layers(r.theme, sid_now, 200), gold, (sid, sid_now))
        steam = systems.PC_SYSTEMS[0]
        game = SimpleNamespace(key="steam:1", system=shapes.system_in(steam, "n64"))       # a Steam game in the N64's shape
        self.assertEqual(shapes.bottom_of(self.app.theme, game), "n64")

    def icon(self, sid="n64"):
        return pixels(self.app.renderer.consoles.get_exact(sid, 160))

    def test_the_systems_page_follows_and_has_a_switch(self):
        drawn, other = self.icon(), self.icon("gba")
        self.item("Systems page too").set(True)                       # nothing picked: nothing to switch
        self.assertNotIn("n64", self.app.theme.console_systems)
        self.item("Colour").set("Gold")
        self.assertIs(self.value("Systems page too"), True)
        gold = self.icon()
        self.assertNotEqual(gold, drawn)
        self.assertEqual(self.icon("gba"), other)
        self.item("Systems page too").set(False)
        self.assertEqual(self.icon(), drawn)
        self.item("Colour").set("Smoke")                              # stays switched off
        self.assertEqual(self.icon(), drawn)
        self.item("Systems page too").set(True)
        self.assertNotEqual(self.icon(), drawn)
        self.item("Reset").action()
        self.assertEqual(self.icon(), drawn)

    def test_own_photos_never_change(self):
        with tempfile.TemporaryDirectory() as d:
            photo = pygame.Surface((300, 200))
            photo.fill((90, 60, 30))
            pygame.image.save(photo, str(Path(d) / "n64.png"))
            c = self.app.renderer.consoles
            c.own.insert(0, d)
            c.forget("n64")
            before = self.icon()
            self.item("Colour").set("Gold")
            self.assertEqual(self.icon(), before)

    def test_a_console_without_a_bar_of_its_own(self):
        two = menus.system_colours(self.app, "gamegear")
        self.app.menu = two.items[1].action().load()
        self.assertEqual([i.label for i in self.app.menu.items], ["Colour", "Hue", "Richness", "Brightness", "Finish", "Reset"])
        before = self.icon("gamegear")
        self.app.theme.bar_style = "charcoal"
        self.item("Colour").set("Blue")
        self.assertEqual(self.app.theme.bar_style, "charcoal")
        self.assertNotEqual(self.icon("gamegear"), before)

    def test_the_pcs_own_systems(self):
        from cartshelf import systems
        app = self.app
        app.systems = systems.for_build("pc")
        app.library = {s.id: [] for s in app.systems}
        page = menus.colour_systems(app)
        self.assertLessEqual(len(page.items), 7)
        names = {}
        for i in page.items:
            sub = i.action()
            self.assertLessEqual(len(sub.items), 7)
            if i.label == menus.NEWER:              # the "Newer" groups, folded into one row (owner's pick A, 2026-11-30)
                self.assertEqual([j.label for j in sub.items], [n for n, _ in menus.NEWER_GROUPS])
                for j in sub.items:
                    inner = j.action()
                    self.assertLessEqual(len(inner.items), 7)
                    names.update({k.label: k for k in inner.items})
                continue
            names.update({j.label: j for j in sub.items})
        for s in ("GameCube", "Wii", "PlayStation 2", "Xbox", "Nintendo 64"):
            self.assertIn(s, " ".join(names))
        two = names["PlayStation 2"].action()
        self.assertEqual([i.label for i in two.items], ["Cart colour", "Console colour", "Console Editor"])
        two.items[1].action().load()
        two.items[0].action().load()

    def test_a_broken_theme_is_no_crash(self):
        for bad in (None, [], "x", {"n64": 3}, {"n64": {"colour": 7}}):
            self.app.theme.console_systems = bad
            self.app.render()
            self.app.menu = menus.console_colour_menu(self.app, "n64").load()
            self.item("Colour").set("Gold")
            self.assertEqual(self.app.theme.console_systems["n64"]["colour"], "#c9a445")


if __name__ == "__main__":
    unittest.main()
