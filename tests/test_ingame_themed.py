"""The themed in-game menu (R1, owner's pick 2026-12-01: the user's still wall / desk with the left-side stickers, the v3 look, an edge
sweeping right): the still panel, the kit drawn for the look it was made for, its see-through pieces pasted without pygame against
draw.compose's pygame page, and the sweep's frames (the settled menu left of the edge, the shadow right of it, the game dimming)."""
import os
import random
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pygame  # noqa: E402

from cartshelf.ingame import blend, geom, kit, menu as menu_mod, pad, screen, setting, themed  # noqa: E402
import test_ingame_stage3 as t3  # noqa: E402
import test_ingame_watcher as tw  # noqa: E402

W, H, S = tw.W, tw.H, tw.STRIDE
INFO = {"stride": S, "xres": W, "yres": H}


def scene():
    """A textured stand-in for the home screen's wall / desk: stripes and noise, so a flat colour couldn't pass for it."""
    s = pygame.Surface((W, H))
    rng = random.Random(3)
    for y in range(H):
        pygame.draw.line(s, (120 + (y // 6) % 40, 90 + (y // 3) % 30, 60), (0, y), (W, y))
    for _ in range(400):
        pygame.draw.circle(s, (rng.randrange(256), rng.randrange(256), rng.randrange(256)), (rng.randrange(W), rng.randrange(H)), 3)
    return s


def game_page():
    rng = random.Random(5)
    return bytes(rng.randrange(256) for _ in range(64)) * (W * H * 4 // 64)


class Pygame(t3.Pygame):
    def setUp(self):
        super().setUp()
        self.panel = themed.panel(scene())

    def themed_kit(self, extra=None):
        kit.prepare(self.data, "Kirby & The Amazing Mirror", "", extra or {**t3.INFO_GAME, "ach": t3.PORT_ACH}, panel=self.panel)
        pieces, meta = kit.load_kit(kit.folder(self.data) / kit.BASE)
        return pieces, meta, kit.load(kit.folder(self.data) / kit.GAME_KIT)


class Panel(Pygame):
    def test_only_the_left_stickers_and_the_v3_look(self):
        p = SimpleNamespace
        self.assertEqual([s.x for s in themed.stickers_left([p(x=10), p(x=429), p(x=430), p(x=600)])], [10, 429])
        self.assertEqual(self.panel.get_size(), (themed.PW, H))
        sc = scene()
        x, y, w, h = themed.STRIP
        inside = self.panel.get_at((x + w // 2, y + h // 2))
        self.assertLess(sum(inside[:3]), sum(sc.get_at((x + w // 2, y + h // 2))[:3]))       # frosted: darker than the wall
        self.assertLess(sum(self.panel.get_at((60, H - 5))[:3]), sum(sc.get_at((60, H - 5))[:3]))   # the hints' band
        self.assertEqual(self.panel.get_at((2, y + h + 5))[:3], sc.get_at((2, y + h + 5))[:3])   # the wall itself, untouched

    def test_posters_stay_off_the_panel_and_stickers_on_it(self):
        """A poster and a record showed through the rows (2026-12-22)."""
        from cartshelf import desk, desk_look, poster
        put = [desk.Placement(poster.PREFIX + "gba:Made Up.gba", 90, 110), desk.Placement(poster.PREFIX + "gba:Two.gba", 210, 95, shape="record"),
               desk.Placement(desk.STICKERS[0], 300, 200)]
        drawn = []
        with mock.patch.object(desk_look, "draw_one", side_effect=lambda c, name, *a: drawn.append(name)), \
                mock.patch.dict(desk_look.poster_look.STATE, on=True):
            themed.panel(scene(), put)
        self.assertEqual(drawn, [desk.STICKERS[0]])

    def test_from_app_uses_the_theme_and_the_desk(self):
        drawn = []
        app = SimpleNamespace(renderer=SimpleNamespace(background=lambda shelf: drawn.append(shelf) or scene()),
                              desk=[SimpleNamespace(x=900, sticker="far")])
        self.assertEqual(themed.from_app(app).get_size(), (themed.PW, H))
        self.assertEqual(drawn, [None])                                   # the home screen's background

    def test_no_renderer_means_the_plain_look(self):
        with self.assertLogs("cartshelf.ingame.setting", "WARNING"):
            self.assertIsNone(setting.themed_panel(SimpleNamespace(cfg=SimpleNamespace())))      # themed, but no renderer


class Kit(Pygame):
    def test_drawn_for_its_look_and_again_when_the_look_changes(self):
        pieces, meta, gkit = self.themed_kit()
        self.assertTrue(meta["look"].startswith("themed-"))
        self.assertTrue(kit.themed(pieces, INFO))
        self.assertTrue(blend.is_see(pieces["row_off_resume"][2]))           # words keep their alpha
        self.assertTrue(blend.is_see(gkit["header"][2]))
        self.assertFalse(blend.is_see(pieces["spin0"][2]))                   # the spinner is written straight to the screen
        self.assertFalse(blend.is_see(pieces["t_ink1_0"][2]))               # words on the pill's own colour stay flat
        with mock.patch.object(kit, "draw_menu_pieces", side_effect=AssertionError("drawn again")):
            self.themed_kit()                                               # the same look: the kit stays
        kit.prepare(self.data, "Kirby", "", t3.INFO_GAME)                   # the plain look: drawn again
        pieces, meta = kit.load_kit(kit.folder(self.data) / kit.BASE)
        self.assertEqual(meta["look"], "plain")
        self.assertFalse(kit.themed(pieces, INFO))
        self.assertFalse(blend.is_see(pieces["row_off_resume"][2]))
        self.assertFalse(kit.SEE[0])                                        # never left on

    def test_see_through_pieces_are_small(self):
        pieces, _, _ = self.themed_kit()
        w, h, data = pieces["row_off_resume"]
        self.assertLess(len(data), w * h * 4 // 3)                         # only the pixels that show

    def test_a_panel_that_doesnt_fit_the_screen_is_plain(self):
        pieces, _, _ = self.themed_kit()
        self.assertFalse(kit.themed(pieces, {**INFO, "yres": 600}))
        self.assertFalse(kit.themed({k: v for k, v in pieces.items() if k != "theme_shadow"}, INFO))


class Pages(Pygame):
    """The watcher's themed pages (bytes only) against draw.compose (pygame) over the same themed base."""

    def reference_base(self, page):
        base = pygame.image.frombuffer(bytes(kit._dimmed(page, screen.DIM)), (W, H), "BGRA").copy()
        base.blit(self.panel, (0, 0))
        sh = pygame.Surface((themed.SHADOW_W, H), pygame.SRCALPHA)
        for i in range(themed.SHADOW_W):
            pygame.draw.line(sh, (0, 0, 0, themed.shadow_alpha(i)), (i, 0), (i, H))
        base.blit(sh, (themed.PW, 0))
        return base

    def differ(self, ours, theirs):
        return sum(1 for i in range(0, len(ours), 4) if abs(ours[i] - theirs[i]) + abs(ours[i + 1] - theirs[i + 1])
                   + abs(ours[i + 2] - theirs[i + 2]) > 30)

    def test_every_tab_looks_like_the_pygame_one(self):
        from cartshelf.ingame import draw
        pieces, meta, gkit = self.themed_kit()
        ach = {**t3.PORT_ACH, "themed": True}
        kit.SEE[0] = True
        try:
            apieces = kit.draw_ach_pieces(ach)
        finally:
            kit.SEE[0] = False
        page = game_page()
        now = time.time()
        for tab, sel in ((geom.TAB_MENU, 0), (geom.TAB_MENU, 1), (geom.TAB_MENU, 3), (geom.TAB_ACH, 7)):
            with self.subTest(tab=tab, sel=sel):
                m = menu_mod.Menu(menu_mod.rows("retroarch", [(1, now - 3600), (4, now - 700)], 40, 65, now=now))
                m.ach = list(ach["items"])
                m.tab = tab
                m.sel, m.asel = (sel, 0) if tab == geom.TAB_MENU else (0, sel)
                view = {**m.view(), "title": "Kirby & The Amazing Mirror", "ach": ach}
                ours = kit.compose(kit.frame_base(page, INFO, pieces, gkit.get("header")), S, view, "retroarch", pieces, meta,
                                   ach=ach, apieces=apieces)
                theirs = draw.bgrx(draw.compose(self.reference_base(page), view))
                self.assertLess(self.differ(ours, theirs), W * H // 300)            # < 0.33 %: kerning, round ends, alpha steps


class Reveal(Pygame):
    def test_the_sweep_frames(self):
        pieces, meta, gkit = self.themed_kit()
        page = game_page()
        base = kit.frame_base(page, INFO, pieces, gkit.get("header"))
        m = menu_mod.Menu(menu_mod.rows("port"))
        settled = kit.compose(base, S, m.view(), "port", pieces, meta)
        start = kit.reveal_page(page, settled, INFO, pieces, 0.0)
        self.assertEqual(bytes(start[S * 10 + 200 * 4:S * 10 + 204 * 4]), page[S * 10 + 200 * 4:S * 10 + 204 * 4])   # not dim yet
        for part in (0.2, 0.5, 0.8):
            got = kit.reveal_page(page, settled, INFO, pieces, part)
            edge = int(themed.PW * kit.sweep(part))
            k = 1 - (1 - screen.DIM) * part
            for y in (0, 150, H - 1):
                a = y * S
                self.assertEqual(bytes(got[a:a + (edge - 3) * 4]), bytes(settled[a:a + (edge - 3) * 4]))     # still, not moving
                far = a + (edge + themed.SHADOW_W) * 4
                self.assertEqual(bytes(got[far:a + S]), page[far:a + S].translate(screen.dim_table(k)))      # the game dimming
                lip = a + (edge - 2) * 4
                self.assertGreater(sum(got[lip:lip + 3]), sum(settled[lip:lip + 3]))                       # the lit edge
                self.assertLess(sum(got[a + edge * 4:a + edge * 4 + 3]),
                                sum(page[a + edge * 4:a + edge * 4 + 3].translate(screen.dim_table(k))) + 1)  # its shadow
        end = kit.reveal_page(page, settled, INFO, pieces, 1.0)
        for y in (0, 200, H - 1):
            a = y * S
            self.assertEqual(bytes(end[a:a + (themed.PW + themed.SHADOW_W) * 4 - 12]),
                             bytes(settled[a:a + (themed.PW + themed.SHADOW_W) * 4 - 12]))

    def test_timed_by_the_clock_not_by_frames(self):
        pieces, meta, gkit = self.themed_kit()
        page = game_page()
        settled = kit.compose(kit.frame_base(page, INFO, pieces, gkit.get("header")), S, menu_mod.Menu(menu_mod.rows("port")).view(),
                              "port", pieces, meta)
        writes = []
        scr = SimpleNamespace(info=INFO, write=lambda off, data: writes.append((off, len(data))))
        ticks = iter([0.0, 0.02, 0.06, 0.11, 0.16, 0.21])
        n = watcher_reveal(scr, page, settled, pieces, clock=lambda: next(ticks))
        self.assertEqual(n, 4)                                             # 0.20 s (owner: "a tiny tiny bit slower")
        self.assertEqual(writes, [(480, W * H * 4)] * 4)
        slow = iter([0.0, 0.5])
        self.assertEqual(watcher_reveal(scr, page, settled, pieces, clock=lambda: next(slow)), 0)    # a slow start: straight on


    def test_the_close_is_the_open_backwards_and_quicker(self):
        """Owner 2026-12-18: a closing animation, "make sure it is quick still": the edge goes back left, the veil lifts."""
        pieces, meta, gkit = self.themed_kit()
        page = game_page()
        settled = kit.compose(kit.frame_base(page, INFO, pieces, gkit.get("header")), S, menu_mod.Menu(menu_mod.rows("port")).view(),
                              "port", pieces, meta)
        frames = []
        scr = SimpleNamespace(info=INFO, write=lambda off, data: frames.append(bytes(data)))
        ticks = iter([0.0] + [geom.CLOSE_S * f for f in (0.0, 0.3, 0.6, 0.9, 1.0)])
        from cartshelf.ingame import watcher
        watcher._lazy()
        n = watcher.Watcher.conceal(SimpleNamespace(), scr, 480, page, settled, pieces, clock=lambda: next(ticks))
        self.assertEqual(n, 4)
        want = [kit.reveal_page(page, settled, INFO, pieces, 1 - f) for f in (0.0, 0.3, 0.6, 0.9)]
        self.assertEqual(frames, [bytes(b) for b in want])
        self.assertLessEqual(geom.CLOSE_S, geom.REVEAL_S)


class Sweep(unittest.TestCase):
    def test_slow_at_the_start_then_faster_and_a_touch_longer(self):
        """Owner 2026-12-02: "a tiny tiny bit slower? may slow at start and then speed up? I still dont want it too take too much
        time"."""
        self.assertTrue(0.18 <= geom.REVEAL_S <= 0.22)
        steps = [kit.sweep(i / 10) for i in range(11)]
        self.assertEqual((steps[0], steps[-1]), (0.0, 1.0))
        moves = [b - a for a, b in zip(steps, steps[1:])]
        self.assertEqual(moves, sorted(moves))                             # every step longer than the one before
        self.assertLess(kit.sweep(0.5), 0.5)                               # slow at the start
        self.assertGreater(int(themed.PW * kit.sweep(0.05)), 0)            # yet the first frame already moves
        self.assertEqual(kit.sweep(-1), 0.0)
        self.assertEqual(kit.sweep(2), 1.0)


def watcher_reveal(scr, page, settled, pieces, clock):
    from cartshelf.ingame import watcher
    watcher._lazy()
    return watcher.Watcher.reveal(SimpleNamespace(), scr, 480, page, settled, pieces, clock=clock)


class Opening(tw.Base):
    """The whole opening with a themed kit: the sweep's frames come first, then the settled menu; everything given back."""

    def setUp(self):
        super().setUp()
        from cartshelf import art, menu_look
        pygame.init()
        art.reset_fonts()
        menu_look.clear()
        self.addCleanup(menu_look.clear)
        self.addCleanup(art.reset_fonts)
        self.addCleanup(pygame.quit)

    def test_r1_then_the_menu_then_back(self):
        kit.prepare(self.data, "Kirby", "", t3.INFO_GAME, panel=themed.panel(scene()))
        from cartshelf.ingame import watcher
        watcher._lazy()
        shots = []
        real = screen.Screen.write

        def write(self_, off, data):
            shots.append(len(data))
            return real(self_, off, data)
        with mock.patch.object(screen.Screen, "write", write), mock.patch.object(geom, "REVEAL_S", 0.3):
            self.assertEqual(self.watcher(tw.FakePad([[(pad.B, 1)]])).open(time.time()), "resume")
        full = W * H * 4
        self.assertGreaterEqual(shots.count(full), 2)                      # at least one sweep frame + the settled menu
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)    # the game's page given back

    def test_the_close_sweeps_back_then_the_game_s_page(self):
        kit.prepare(self.data, "Kirby", "", t3.INFO_GAME, panel=themed.panel(scene()))
        from cartshelf.ingame import watcher
        watcher._lazy()
        parts = []
        real = kit.reveal_page

        def reveal(saved, settled, info, pieces, part):
            parts.append(part)
            return real(saved, settled, info, pieces, part)
        with mock.patch.object(kit, "reveal_page", reveal), mock.patch.object(geom, "REVEAL_S", 1e-9), \
                mock.patch.object(geom, "CLOSE_S", 0.3):
            self.assertEqual(self.watcher(tw.FakePad([[(pad.B, 1)]])).open(time.time()), "resume")
        self.assertTrue(parts)                                             # (no open sweep: REVEAL_S ~0) the close's frames
        self.assertEqual(parts, sorted(parts, reverse=True))
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)    # then the game's page given back

    def test_quit_has_no_close_sweep(self):
        from cartshelf.ingame import watcher
        watcher._lazy()
        self.assertFalse(watcher.closes("quit", {"theme_panel": 1}, INFO, {}))
        self.assertFalse(watcher.closes("resume", {}, INFO, {"animate": False}))

    def test_animations_off_the_menu_just_appears(self):
        """CartShelf's one Animations setting (owner: "I just want one global setting to turn them all off"): Off = no sweep."""
        kit.prepare(self.data, "Kirby", "", {**t3.INFO_GAME, "animate": False}, panel=themed.panel(scene()))
        from cartshelf.ingame import watcher
        watcher._lazy()
        shots = []
        real = screen.Screen.write

        def write(self_, off, data):
            shots.append(len(data))
            return real(self_, off, data)
        with mock.patch.object(screen.Screen, "write", write), \
                mock.patch.object(kit, "reveal_page", side_effect=AssertionError("swept")):
            self.assertEqual(self.watcher(tw.FakePad([[(pad.B, 1)]])).open(time.time()), "resume")
        self.assertEqual(shots.count(W * H * 4), 2)                        # the settled menu at once, then the game given back
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)

    def test_game_json_says_whether_to_move(self):
        from cartshelf.ingame import extras
        game = SimpleNamespace(key="gba:Kirby.gba", system=SimpleNamespace(id="gba"))
        for animations, motion_, want in ((True, "calm", True), (True, "full", True), (False, "calm", False)):
            with self.subTest(animations=animations, motion=motion_):
                cfg = SimpleNamespace(animations=animations, motion=motion_, profile="rg34xx-sp")
                with mock.patch.object(extras, "achievements", return_value=None):
                    self.assertEqual(extras.game_data(SimpleNamespace(cfg=cfg), game)["animate"], want)


if __name__ == "__main__":
    unittest.main()
