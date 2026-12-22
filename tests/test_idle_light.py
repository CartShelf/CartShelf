"""The real backlight down while idle, the person's exact level back at wake (idle_light.py, owner 2026-12-18)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import idle_light, screensaver as ss  # noqa: E402


class FakeDevice:
    def __init__(self, level):
        self.level, self.sets = level, []

    def live_brightness(self):
        return self.level

    def set_backlight(self, percent):
        self.sets.append(percent)
        self.level = percent
        return True


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class IdleLightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.cfg = SimpleNamespace(data_dir=str(self.data), idle_backlight=10)
        self.dev = FakeDevice(60)
        self.light = idle_light.IdleLight(self.dev, self.cfg)
        self.clock = Clock()
        self.saver = ss.Saver(ss.DIM, 1, 0, self.clock, on_change=self.light.on_change)

    def idle(self):
        self.clock.t += 61
        self.saver.update()

    def test_it_says_when_the_light_is_its_own_change(self):
        self.assertFalse(self.light.moving())
        self.idle()
        self.assertTrue(self.light.moving())
        self.light.moved -= 10
        self.assertFalse(self.light.moving())
        self.saver.note_input()                          # rising: until its last step, and a moment more
        self.light.moved -= 10
        self.assertTrue(self.light.moving())
        self.light.finish()
        self.assertTrue(self.light.moving())
        self.light.moved -= 10
        self.assertFalse(self.light.moving())

    def test_down_while_idle_and_exactly_back_on_the_press(self):
        self.idle()
        self.assertEqual(self.dev.level, 10)
        self.assertTrue((self.data / idle_light.FILE).exists())
        self.assertTrue(self.saver.note_input())
        self.assertFalse((self.data / idle_light.FILE).exists())
        self.light.finish()
        self.assertEqual(self.dev.level, 60)
        self.assertEqual(self.dev.sets[0], 10)

    def test_it_rises_in_a_quarter_second_to_the_exact_level(self):
        self.idle()
        self.dev.sets = []
        self.light.up(now=0.0)
        self.assertEqual(self.dev.sets, [])
        for t in (0.07, 0.13, 0.19, 0.26):
            self.light.tick(t)
        self.assertEqual(self.dev.sets, [22, 35, 48, 60])
        self.assertEqual(self.light.rise, [])
        self.light.tick(5.0)
        self.assertEqual(len(self.dev.sets), 4)

    def test_a_late_frame_jumps_to_the_last_due_step(self):
        self.idle()
        self.dev.sets = []
        self.light.up(now=0.0)
        self.light.tick(1.0)
        self.assertEqual(self.dev.sets, [60])

    def test_idle_again_mid_rise_finishes_first(self):
        self.idle()
        self.light.up(now=0.0)
        self.light.tick(0.07)
        self.light.down()
        self.assertEqual(self.light.saved, 60)
        self.assertEqual(self.dev.level, 10)

    def test_busy_also_brings_it_back(self):
        self.idle()
        self.saver.update(busy=True)
        self.light.finish()
        self.assertEqual(self.dev.level, 60)

    def test_already_dimmer_is_left_alone(self):
        for level in (10, 5, 1):
            self.dev.level, self.dev.sets = level, []
            self.idle()
            self.saver.note_input()
            self.assertEqual((self.dev.level, self.dev.sets), (level, []))

    def test_a_brightness_key_while_idle_is_kept(self):
        self.idle()
        self.dev.level = 25                              # MENU + volume while idle: Knulli set it
        self.saver.note_input()
        self.assertEqual(self.dev.level, 25)
        self.assertEqual(self.dev.sets, [10])

    def test_off(self):
        self.cfg.idle_backlight = 0
        self.idle()
        self.saver.note_input()
        self.assertEqual(self.dev.sets, [])

    def test_blank_after_dim_keeps_it_down_once(self):
        self.saver.blank_s = 30
        self.idle()
        self.clock.t += 31
        self.saver.update()
        self.assertEqual(self.saver.state, ss.BLANK)
        self.assertEqual(self.dev.sets, [10])
        self.saver.note_input()
        self.light.finish()
        self.assertEqual(self.dev.level, 60)

    def test_a_start_after_ending_while_idle_puts_it_back(self):
        self.idle()
        again = idle_light.IdleLight(self.dev, self.cfg)  # CartShelf ended while idle; a new start
        again.at_start()
        self.assertEqual(self.dev.level, 60)
        self.assertFalse((self.data / idle_light.FILE).exists())

    def test_a_start_leaves_a_level_someone_changed(self):
        (self.data / idle_light.FILE).write_text(json.dumps({"level": 60, "set": 10}))
        self.dev.level = 40
        idle_light.IdleLight(self.dev, self.cfg).at_start()
        self.assertEqual(self.dev.level, 40)

    def test_bad_values(self):
        for v, want in (("x", 10), (None, 10), (-5, 0), (0, 0), (500, 100), (3, 3)):
            self.assertEqual(idle_light.percent_of(SimpleNamespace(idle_backlight=v)), want, v)
        (self.data / idle_light.FILE).write_text("{junk")
        idle_light.IdleLight(self.dev, self.cfg).at_start()
        self.assertEqual(self.dev.sets, [])


class InTheAppTests(unittest.TestCase):
    def test_handheld_app_wires_it_and_quit_restores(self):
        import pygame
        from cartshelf.app import App
        from cartshelf.config import load_config
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "A.gba").write_bytes(b"x")
        app = App(load_config(str(roms), str(Path(tmp.name) / "data"), dry_run=True, windowed=True, profile="rg34xx-sp"),
                  headless=True)
        self.addCleanup(pygame.quit)
        self.assertIsNotNone(app.idle_light)
        self.assertEqual(app.saver.on_change, app.idle_light.on_change)
        dev = FakeDevice(70)
        app.idle_light.device = dev
        app.saver.last_input -= app.saver.minutes * 60 + 1
        app.saver.update()
        self.assertEqual(dev.level, 10)
        app.running = False
        app.run()
        self.assertEqual(dev.level, 70)


if __name__ == "__main__":
    unittest.main()
