"""The "Turning off" / "Restarting" page (power_look.py, owner 2026-12-24): up at once, turning while the slow steps run, and kept in
the framebuffer after CartShelf has closed. A made-up framebuffer file; no command really runs."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import power_look  # noqa: E402

W, H = 720, 480


def lit(s, r) -> int:
    return sum(1 for x in range(r.x, r.right, 3) for y in range(r.y, r.bottom, 3) if s.get_at((x, y))[:3] != power_look.BACK)


class PowerLook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()                    # (once: the kept fonts don't outlive a pygame.quit)
        pygame.display.set_mode((W, H))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.shown = []
        self.app = SimpleNamespace(canvas=pygame.Surface((W, H)), warmth_tint=lambda: None,
                                   present=lambda: self.shown.append(pygame.image.tostring(self.app.canvas, "RGB")))

    def test_the_page_says_what_happens_and_the_ring_turns(self):
        a, b = pygame.Surface((W, H)), pygame.Surface((W, H))
        for doing in power_look.WORDS:
            power_look.draw(a, doing, 0)
            power_look.draw(b, doing, 500)
            r = power_look.ring_rect((W, H))
            self.assertGreater(lit(a, r), 20)
            self.assertGreater(lit(a, pygame.Rect(0, r.bottom, W, H - r.bottom)), 50)       # the words
            self.assertNotEqual(pygame.image.tostring(a.subsurface(r), "RGB"), pygame.image.tostring(b.subsurface(r), "RGB"))
            c, d = a.copy(), b.copy()
            for s in (c, d):
                s.fill(power_look.BACK, r)
            self.assertEqual(pygame.image.tostring(c, "RGB"), pygame.image.tostring(d, "RGB"))   # only the ring changes

    def test_up_before_the_work_begins_and_turning_while_it_runs(self):
        seen = []

        def work():
            seen.append(len(self.shown))
            time.sleep(0.6)
            return "done"
        self.assertEqual(power_look.run(self.app, "Powering off", work), "done")
        self.assertGreaterEqual(seen[0], 1)
        self.assertGreaterEqual(len(set(self.shown)), 4)

    def test_a_broken_picture_never_stops_the_power_off_and_an_error_comes_through(self):
        self.app.present = mock.Mock(side_effect=pygame.error("made-up"))
        with self.assertLogs("cartshelf.power_look", "ERROR"):
            self.assertEqual(power_look.run(self.app, "Powering off", lambda: 5), 5)
        self.app.present = lambda: None
        with self.assertRaises(OSError):
            power_look.run(self.app, "Powering off", mock.Mock(side_effect=OSError("made-up")))

    def start(self):
        fb, flag = self.dir / "fb0", self.dir / "please"
        fb.write_bytes(bytes(W * 4 * H * 2))
        flag.touch()
        cmd = power_look.prepare(self.app, "Powering off", str(flag), geometry=(W, H, 2 * H), folder=self.dir)
        cmd[cmd.index("/dev/fb0")] = str(fb)
        p = power_look.keep(cmd)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return fb, flag, p

    def page(self, fb, n=0):
        raw = fb.read_bytes()[n * W * 4 * H:(n + 1) * W * 4 * H]
        return pygame.image.frombuffer(raw, (W, H), "BGRA").convert(24)

    def until(self, what, secs=5.0):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            if what():
                return True
            time.sleep(0.02)
        return False

    @unittest.skipIf(os.name == "nt", "the handheld's framebuffer")
    def test_kept_on_both_pages_after_cartshelf_closed_and_put_back_when_blanked(self):
        fb, flag, p = self.start()
        r = power_look.ring_rect((W, H))
        words = pygame.Rect(0, r.bottom, W, H - r.bottom)
        self.assertTrue(self.until(lambda: all(lit(self.page(fb, n), words) > 50 for n in (0, 1))))
        first = fb.read_bytes()
        self.assertTrue(self.until(lambda: fb.read_bytes() != first))                   # the ring turns
        with open(fb, "r+b") as f:                                                      # the window's closing blanks the screen
            f.write(bytes(W * 4 * H * 2))
        self.assertTrue(self.until(lambda: lit(self.page(fb), words) > 50))
        p.terminate()                                                                   # the system's first TERM: it goes on
        time.sleep(0.3)
        self.assertIsNone(p.poll())
        flag.unlink()                                                                   # called off: it ends by itself
        self.assertEqual(p.wait(5), 0)

    @unittest.skipIf(os.name == "nt", "the handheld's framebuffer")
    def test_another_picture_on_the_screen_stays(self):
        fb, _flag, p = self.start()
        self.assertTrue(self.until(lambda: any(fb.read_bytes()[:4000])))
        with open(fb, "r+b") as f:
            f.write(bytes([90, 80, 70, 255]) * (W * H * 2))
        self.assertEqual(p.wait(5), 0)

    def test_no_framebuffer_or_another_size_no_page(self):
        with mock.patch("cartshelf.fail_screen.fb_geometry", return_value=None):
            self.assertIsNone(power_look.prepare(self.app, "Restarting", "x"))
        self.assertIsNone(power_look.prepare(self.app, "Restarting", "x", geometry=(640, 480, 960)))
        self.assertIsNone(power_look.keep(None))

    @unittest.skipIf(os.name == "nt", "the handheld's framebuffer")
    def test_nothing_on_the_games_card_stays_open(self):
        _fb, _flag, p = self.start()
        time.sleep(0.4)
        root = str(Path(power_look.__file__).resolve().parent.parent)
        open_ = [os.readlink(f"/proc/{p.pid}/fd/{n}") for n in os.listdir(f"/proc/{p.pid}/fd")] if os.path.isdir("/proc/self/fd") else []
        self.assertFalse([o for o in open_ if o.startswith(root)])


if __name__ == "__main__":
    unittest.main()
