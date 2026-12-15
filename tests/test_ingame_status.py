"""The in-game menu's clock and battery (owner's pick A, 2026-12-03: "can the ingame overlay show SP battery and time? maybe in the
top right corner?"): the shelves' own style with a 1 px dark outline, "Game paused" just below; read when the menu opens and on the
minute while it is open, never while the game plays; 12 h / 24 h as the shelves (clock_24h in game.json)."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pygame  # noqa: E402

from cartshelf.ingame import blend, geom, kit, menu as menu_mod, pad, screen, themed, watcher  # noqa: E402
import test_ingame_watcher as tw  # noqa: E402

W, H, S = tw.W, tw.H, tw.STRIDE
INFO = {"stride": S, "xres": W, "yres": H}
T = time.struct_time((2026, 12, 3, 21, 47, 0, 3, 337, -1))
T_MORNING = time.struct_time((2026, 12, 3, 9, 5, 0, 3, 337, -1))


class Reading(unittest.TestCase):
    def test_the_clock_as_the_shelves_say_it(self):
        self.assertEqual(kit.clock_words(T, True), "21:47")
        self.assertEqual(kit.clock_words(T, False), "9:47 PM")
        self.assertEqual(kit.clock_words(T_MORNING, True), "9:05")       # one leading zero dropped, as Renderer.clock_text
        self.assertEqual(kit.clock_words(T_MORNING, False), "9:05 AM")
        for words in ("21:47", "9:47 PM", "9:05 AM", "0:16"):
            self.assertEqual("".join(kit._tokens(words, geom.CLOCK_TOKENS)), words)   # every one can be spelled

    def test_the_battery_from_the_driver(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, d, True)
        self.assertEqual(kit.battery_now(str(d)), (None, False))                     # none: only the clock shows
        (d / "axp2202-battery").mkdir()
        (d / "axp2202-battery" / "capacity").write_text("85\n")
        (d / "axp2202-battery" / "status").write_text("Discharging\n")
        self.assertEqual(kit.battery_now(str(d)), (85, False))
        for words, charging in (("Charging", True), ("Full", True), ("Not charging", False)):
            (d / "axp2202-battery" / "status").write_text(words + "\n")
            self.assertEqual(kit.battery_now(str(d))[1], charging)
        (d / "axp2202-battery" / "capacity").write_text("130\n")
        self.assertEqual(kit.battery_now(str(d))[0], 100)

    def test_which_icon(self):
        self.assertEqual([kit.battery_key(v, False) for v in (0, 15, 20, 22, 50, 85, 100)],
                         ["bat_0_1_0", "bat_1_1_0", "bat_1_1_0", "bat_1_0_0", "bat_2_0_0", "bat_4_0_0", "bat_4_0_0"])
        self.assertEqual(kit.battery_key(42, True), "bat_2_0_1")


class Drawn(unittest.TestCase):
    def setUp(self):
        from cartshelf import art, menu_look
        pygame.init()
        pygame.display.set_mode((10, 10))
        art.reset_fonts()
        menu_look.clear()
        self.addCleanup(menu_look.clear)
        self.addCleanup(art.reset_fonts)
        self.addCleanup(pygame.quit)
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.data, True)

    def test_every_state_is_in_the_kit_and_see_through(self):
        kit.prepare(self.data, "Kirby", "", {"key": "x"})
        pieces, _ = kit.load_kit(kit.folder(self.data) / kit.BASE)
        for level in range(0, 101):
            for charging in (False, True):
                self.assertIn(kit.battery_key(level, charging), pieces)
        for i in range(len(geom.CLOCK_TOKENS)):
            self.assertTrue(blend.is_see(pieces[f"c_{i}"][2]))
        for i in range(len(geom.PCT_TOKENS)):
            self.assertTrue(blend.is_see(pieces[f"p_{i}"][2]))

    def test_the_kits_corner_looks_like_the_pygame_one(self):
        from cartshelf.ingame import draw
        for look, panel in (("plain", None), ("themed", "panel")):
            d = Path(tempfile.mkdtemp())
            self.addCleanup(__import__("shutil").rmtree, d, True)
            p = None
            if panel:
                sc = pygame.Surface((W, H))
                sc.fill((120, 90, 60))
                p = themed.panel(sc)
            kit.prepare(d, "Kirby", "", {"key": "x"}, panel=p)
            pieces, meta = kit.load_kit(kit.folder(d) / kit.BASE)
            gk = kit.load(kit.folder(d) / kit.GAME_KIT)
            for name, page in (("white", bytes([255, 255, 255, 0]) * (W * H)), ("game", bytes([200, 150, 100, 0]) * (W * H))):
                for st in ({"clock": "21:47", "level": 85, "charging": False}, {"clock": "9:47 PM", "level": 12, "charging": True},
                           {"clock": "0:16", "level": None, "charging": False}):
                    with self.subTest(look=look, frame=name, status=st):
                        view = {**menu_mod.Menu(menu_mod.rows("port")).view(), "title": "Kirby", "status": st}
                        base = kit.frame_base(page, INFO, pieces, gk.get("header"))
                        ours = kit.compose(base, S, view, "port", pieces, meta)
                        ref = draw._surface_from(page, W, H, S)
                        if p is not None:                                     # the same themed base under pygame's drawing
                            opaque = bytearray(base)
                            opaque[3::4] = bytes([255]) * (W * H)            # (as draw._surface_from: fb0's 4th byte is padding)
                            ref = pygame.image.frombuffer(bytes(opaque), (W, H), "BGRA").copy()
                        theirs = draw.bgrx(draw.compose(ref, view))
                        cx, cy, cw, ch = kit.status_rect(S)
                        spots = [y * S + x * 4 for y in range(cy, cy + ch) for x in range(cx, cx + cw)]
                        diff = sum(1 for i in spots if abs(ours[i] - theirs[i]) + abs(ours[i + 1] - theirs[i + 1])
                                   + abs(ours[i + 2] - theirs[i + 2]) > 30)
                        self.assertLess(diff, len(spots) // 100)              # < 1 %: glyph joins, alpha steps
                        drawn = sum(1 for i in spots if ours[i:i + 3] != base[i:i + 3])
                        self.assertGreater(drawn, 150)                        # something is there

    def test_game_paused_moves_below_it(self):
        kit.prepare(self.data, "Kirby", "", {"key": "x"})
        pieces, meta = kit.load_kit(kit.folder(self.data) / kit.BASE)
        page = bytes([200, 150, 100, 0]) * (W * H)
        base = kit.frame_base(page, INFO, pieces, None)
        tw_, th_, _ = pieces["tag"]
        x = W - tw_ - 18 + 6                                                   # inside the pill, left of its words
        self.assertEqual(tuple(base[(geom.TAG_TOP + th_ // 2) * S + x * 4:(geom.TAG_TOP + th_ // 2) * S + x * 4 + 3]),
                         tuple(screen.bgrx(screen.PANEL)[:3]))                 # the pill's middle at its new place
        self.assertGreater(geom.TAG_TOP, geom.STATUS_MID + 14)                 # clear of the clock's line
        corner = geom.TAG_TOP * S + (W - tw_ - 18) * 4                         # its rounded corner shows the game, not black
        self.assertEqual(tuple(base[corner:corner + 3]), tuple(page[corner:corner + 3].translate(screen.dim_table())))


class InTheWatcher(tw.Base):
    def setUp(self):
        super().setUp()
        from cartshelf import art, menu_look
        pygame.init()
        art.reset_fonts()
        menu_look.clear()
        self.addCleanup(menu_look.clear)
        self.addCleanup(art.reset_fonts)
        self.addCleanup(pygame.quit)
        kit.prepare(self.data, "Kirby", "", {"key": "x", "clock_24h": False})
        self.reads = []
        real = kit.status_now

        def counted(h24=True, t=None, power=None):
            self.reads.append(h24)
            return real(h24, T, power)
        p = mock.patch.object(kit, "status_now", side_effect=counted)
        p.start()
        self.addCleanup(p.stop)

    def test_read_when_the_menu_opens_as_12_h(self):
        self.assertEqual(self.watcher(tw.FakePad([[(pad.B, 1)]])).open(time.time()), "resume")
        self.assertEqual(self.reads, [False])                                  # once, at the opening; clock_24h from game.json
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)

    def test_on_the_minute_while_open(self):
        minutes = iter([(1, 21, 47)] * 3 + [(1, 21, 48)] * 200)
        corner = []
        real = screen.Screen.write
        cx, _, cw, _ = kit.status_rect(S)

        def write(self_, off, data):
            if len(data) == cw * 4:
                corner.append(off)
            return real(self_, off, data)
        with mock.patch.object(watcher, "_minute", side_effect=lambda: next(minutes)), \
                mock.patch.object(screen.Screen, "write", write):
            self.watcher(tw.FakePad([[] for _ in range(6)] + [[(pad.B, 1)]])).open(time.time())
        self.assertEqual(len(self.reads), 2)                                   # the opening + the new minute
        self.assertTrue(corner)                                                # only the corner written again for it

    def test_never_while_the_game_plays(self):
        w = self.watcher(tw.FakePad([]))
        end = time.monotonic() + 0.2
        w.run(until=lambda: time.monotonic() > end)
        self.assertEqual(self.reads, [])


if __name__ == "__main__":
    unittest.main()
