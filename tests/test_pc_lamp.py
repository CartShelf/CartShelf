"""PC: the lamp is the screensaver (owner, 2026-11-25): softer, the rest as dim as the plain dim; its own settings page; the slideshow is the other style."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import lamp, menus, motion, pointer, rom_setup, screensaver as ss, screensaver_look  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class Base(unittest.TestCase):
    profile = "pc"

    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "roms" / "snes").mkdir(parents=True)
        for n in ("Alpha", "Bravo", "Cargo"):
            (self.base / "roms" / "snes" / f"{n}.sfc").write_bytes(b"x")
        self.clock = 1000.0
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", return_value=[]),
                  mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pygame.mouse, "set_visible"),
                  mock.patch.object(motion, "now", lambda: self.clock)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.addCleanup(pointer.enable, False)
        self.make()

    def make(self, **said):
        data = self.base / "data"
        data.mkdir(exist_ok=True)
        if said:
            (data / "config.json").write_text(json.dumps(said), encoding="utf-8")
        self.a = App(load_config(str(self.base / "roms"), str(data), dry_run=True, windowed=True, profile=self.profile), headless=True)
        self.a.cfg.motion = "full"
        self.a.saver.clock = lambda: self.clock
        self.a.saver.last_input = self.clock
        self.a.mode, self.a.menu = "home", None
        self.a.enter_shelf([s.id for s in self.a.shelves].index("snes"))
        self.a.t += 10
        self.a.fx.clear()
        return self.a

    def frame(self):
        a = self.a
        a.toast = None
        a.saver.update(busy=False)
        lamp.tick(a)
        a.render()
        return a.canvas.copy()

    def idle(self, minutes=5):
        self.clock += minutes * 60 + 1
        return self.frame()

    def saved(self):
        return json.loads((self.base / "data" / "config.json").read_text(encoding="utf-8-sig"))


class TheLamp(Base):
    def test_it_is_the_preset_and_stays_until_it_is_dark(self):
        self.assertEqual((self.a.saver.mode, self.a.saver.minutes, self.a.saver.blank_s), (ss.DIM, 5, 600))
        lit = self.frame()
        self.idle()
        self.clock += 0.81
        shown = self.frame()
        self.assertNotEqual(pygame.image.tobytes(shown, "RGB"), pygame.image.tobytes(lit, "RGB"))
        for _ in range(5):
            self.clock += 110
            with mock.patch.object(self.a.renderer, "draw", side_effect=AssertionError("drawn anew")):
                again = self.frame()
            self.assertEqual(pygame.image.tobytes(again, "RGB"), pygame.image.tobytes(shown, "RGB"))
        self.clock += 100
        self.frame()
        self.assertEqual(self.a.saver.state, ss.BLANK)
        self.assertEqual(self.a.canvas.get_at((640, 300))[:3], (0, 0, 0))

    def test_as_drawn(self):
        """The rest = the plain dim, the pool 75 %, nothing brighter than that, smooth between (the owner's pick)."""
        a = self.a
        for _ in range(60):                                 # every label is there
            lit = self.frame()
            pygame.time.wait(5)
        self.idle()
        self.clock += 0.81
        shown = self.frame()
        self.assertTrue(a.lamp.soft)
        x, y, half = a.lamp.pool
        w, h = a.canvas.get_size()
        veil = lit.copy()
        dark = pygame.Surface((w, h))
        dark.set_alpha(screensaver_look.DIM_ALPHA)
        veil.blit(dark, (0, 0))
        for at in ((3, 3), (w - 4, 3), (3, h - 4), (w - 4, h - 4), (3, h // 2), (w - 4, h // 2)):
            self.assertLessEqual(max(abs(p - q) for p, q in zip(shown.get_at(at)[:3], veil.get_at(at)[:3])), 2, at)
        for dx, dy in ((0, 0), (.3, 0), (0, -.4), (-.4, .2)):
            at = int(x + dx * half), int(y + dy * half)
            for p, q in zip(shown.get_at(at)[:3], lit.get_at(at)[:3]):
                self.assertAlmostEqual(p, q * 0.75, delta=5)
        mask = lamp.picture(a.lamp, 1.0)
        for d in (0, .25, .5):
            self.assertAlmostEqual(mask.get_at((int(x + d * half), int(y)))[0], 191, delta=3)
        row = [mask.get_at((px, int(y)))[0] for px in range(int(x), w)]
        self.assertTrue(all(b <= c + 1 for c, b in zip(row, row[1:])))                      # only ever darker outwards
        self.assertLess(max(c - b for c, b in zip(row, row[1:])), 4)                        # no edge
        self.assertEqual(row[-1], round(255 * lamp.plain()))

    def test_the_first_press_or_move_only_wakes_it(self):
        self.idle()
        self.assertTrue(self.a.saver.note_input())
        self.assertFalse(self.a.saver.active)

    def test_other_pages_have_the_plain_dim(self):
        self.a.menu = menus.main_menu(self.a).load()
        self.idle()
        self.assertIsNone(self.a.lamp)
        self.assertEqual(self.a.saver.state, ss.DIM)

    def test_never_dark(self):
        self.make(screensaver_dark_m=0)
        self.idle()
        self.clock += 1
        self.frame()
        self.assertIsNotNone(self.a.lamp)
        self.clock += 3000
        self.frame()
        self.frame()
        self.assertEqual((self.a.saver.state, self.a.lamp), (ss.DIM, None))                 # the plain dim, as before

    def test_calm_and_off(self):
        for kw in ({"motion": "calm"}, {"animations": False}):
            for k, v in kw.items():
                setattr(self.a.cfg, k, v)
            self.a.saver.note_input()
            self.idle()
            self.assertIsNone(self.a.lamp, kw)


class Settings(Base):
    def page(self):
        row = next(i for i in menus.display_sound(self.a).items if i.label == "Screensaver")
        self.assertEqual(row.kind, "submenu")
        self.a.menu = row.action().load()
        return {i.label: i for i in self.a.menu.items}

    def test_the_page(self):
        rows = self.page()
        self.assertEqual(list(rows), ["Start after", "Style", "Then dark after"])
        self.assertEqual([i.value for i in rows.values()], [5, "lamp", 10])
        self.assertLessEqual(len(menus.display_sound(self.a).items), 7)
        rows["Start after"].change(10)
        rows["Then dark after"].change(30)
        self.assertEqual((self.a.saver.minutes, self.a.saver.blank_s), (10, 1800))
        self.assertEqual((self.saved()["screensaver_minutes"], self.saved()["screensaver_dark_m"]), (10, 30))
        self.make()
        self.assertEqual((self.a.saver.minutes, self.a.saver.blank_s), (10, 1800))

    def test_the_slideshow_is_the_other_style(self):
        rows = self.page()
        with mock.patch.object(ss, "collect_art", return_value=[ss.Art(Path("x.png"))]):
            rows["Style"].change("art")
            self.assertEqual((self.a.saver.mode, bool(self.a.saver.slideshow), self.saved()["screensaver_style"]), (ss.SHOW, True, "art"))
            self.assertFalse(menus.choosable(rows["Then dark after"]))
            self.a.render()
            self.a.menu = None
            with mock.patch.object(screensaver_look, "draw"):
                self.idle()
                self.assertEqual(self.a.saver.state, ss.SHOW)
            rows["Style"].change("lamp")
        self.assertEqual((self.a.saver.mode, self.a.saver.slideshow, self.a.saver.state), (ss.DIM, None, ss.OFF))
        self.assertTrue(menus.choosable(rows["Then dark after"]))

    def test_what_somebody_set_before_stays(self):
        """Minutes and Off from before; only the style is new."""
        for minutes in (0, 10):
            self.make(screensaver_minutes=minutes, screensaver_blank_s=60)
            self.assertEqual((self.a.saver.minutes, self.a.saver.mode, self.a.saver.blank_s), (minutes, ss.DIM, 600))

    def test_odd_values(self):
        for said in ({"screensaver_style": 7}, {"screensaver_style": "disco"}, {"screensaver_dark_m": "x"}, {"screensaver_dark_m": -3}, {"screensaver_dark_m": 11}, {"screensaver_style": None}):
            self.make(**said)
            self.assertEqual(self.a.saver.mode, ss.DIM, said)
            self.assertIn(self.a.saver.blank_s, [m * 60 for m in ss.DARK_CHOICES])
            self.a.menu = menus.screensaver_page(self.a).load()
            self.a.render()

    def test_after_a_restore(self):
        (self.base / "data" / "config.json").write_text(json.dumps({"screensaver_style": "art", "screensaver_dark_m": 5}), encoding="utf-8")
        self.a.reload_settings()
        self.assertEqual((self.a.saver.mode, self.a.saver.blank_s), (ss.SHOW, 300))


class Handheld(Base):
    profile = "rg34xx-sp"

    def test_as_it_was(self):
        self.assertEqual((self.a.saver.mode, self.a.saver.blank_s), (ss.DIM, 0))      # the spotlight, never black (owner 2026-12-18)
        labels = [i.label for i in menus.screensaver_items(self.a)]
        self.assertEqual(labels, ["Let CartShelf control dimming and sleep", "Idle after", "Idle look", "Sleep after"])   # (+ Knulli's sleep: owner, 2026-12-01; the control row, 2026-12-21)
        self.idle(3)
        self.assertFalse(self.a.lamp is not None and self.a.lamp.soft)
        self.a.reload_settings()
        self.assertEqual(self.a.saver.mode, ss.DIM)


del Base

if __name__ == "__main__":
    unittest.main()
