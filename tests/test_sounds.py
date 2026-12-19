"""Interface sounds: made in code, quiet, and fully off when switched off."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import sounds  # noqa: E402


class SoundTests(unittest.TestCase):
    def test_every_sound_is_short_and_quiet(self):
        made = sounds._designs(22050)
        self.assertEqual(set(made), sounds.MENU_SOUNDS | {"nav", "nav_home"})
        self.assertLess(len(made["nav"]) / 22050, 0.03)   # D-pad held: ~14 a second
        for name, wave in made.items():
            self.assertLess(len(wave) / 22050, 0.35, name)                    # short
            self.assertLess(max(abs(v) for v in wave) * sounds.VOLUME, 0.2, name)  # subtle

    def test_off_never_opens_the_sound_device(self):
        import pygame
        pygame.mixer.quit()     # other tests' pygame.init() may have opened it
        s = sounds.Sounds("off")
        self.assertFalse(s.ok)
        s.play("move")          # does nothing, no error
        self.assertFalse(pygame.mixer.get_init())


class KeptSounds(unittest.TestCase):
    """The made sounds kept on the card (owner 2026-12-03: making them is pure Python maths beside every start-up on the SP)."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.addCleanup(sounds.CACHE.__setitem__, 0, sounds.CACHE[0])
        sounds.CACHE[0] = self.dir
        self.fmt = (22050, -16, 2)

    def made(self, fmt=None):
        s = sounds.Sounds("off")
        s._make(fmt or self.fmt)
        s._keep_made()
        return s._raw

    def test_kept_by_the_main_thread_at_the_next_sound_never_by_the_maker(self):
        """test_welcome 2026-12-03: the maker thread's write landed while a test's temp data folder was being removed."""
        import threading
        s = sounds.Sounds("off")
        maker = threading.Thread(target=s._make, args=(self.fmt,))
        maker.start()
        maker.join(30)
        self.assertEqual(list(self.dir.glob("sounds-*.bin")), [])              # the maker wrote nothing
        writers = []
        real = sounds.save
        with mock.patch.object(sounds, "save", lambda fmt, raw: (writers.append(threading.current_thread()), real(fmt, raw))):
            s._sound(next(iter(s._raw)))                                    # (no mixer here: nothing is heard)
            s._sound(next(iter(s._raw)))
        self.assertEqual(writers, [threading.current_thread()])             # once, on this thread
        self.assertEqual(sounds.load(self.fmt), s._raw)

    def test_a_headless_app_keeps_nothing(self):
        from cartshelf.app import App
        from cartshelf.config import load_config
        roms = self.dir / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "A.gb").write_bytes(b"x")
        App(load_config(str(roms), str(self.dir / "data"), dry_run=True, windowed=True), headless=True).renderer.art.stop(10.0)
        self.assertIsNone(sounds.CACHE[0])

    def test_made_once_then_read_back_the_same(self):
        raw = self.made()
        self.assertEqual(len(list(self.dir.glob("sounds-*.bin"))), 1)
        self.assertEqual(sounds.load(self.fmt), raw)

    def test_a_start_with_them_kept_makes_nothing(self):
        import pygame
        raw = self.made()
        with mock.patch.object(pygame.mixer, "get_init", return_value=self.fmt), \
                mock.patch("threading.Thread", side_effect=AssertionError("made again")):
            s = sounds.Sounds("all")
        self.assertTrue(s.ok)
        self.assertEqual(s._raw, raw)

    def test_another_format_volume_or_sounds_file_makes_them_again(self):
        self.made()
        self.assertIsNone(sounds.load((44100, -16, 2)))
        with mock.patch.object(sounds, "VOLUME", 0.4):
            self.assertIsNone(sounds.load(self.fmt))
        with mock.patch.object(Path, "read_bytes", lambda p, real=Path.read_bytes: real(p) + b"#" if p.suffix == ".py" else real(p)):
            self.assertIsNone(sounds.load(self.fmt))
        self.made((44100, -16, 2))                                          # a new one: the old file goes
        self.assertEqual(len(list(self.dir.glob("sounds-*.bin"))), 1)

    def test_a_damaged_or_missing_file_is_no_problem(self):
        self.assertIsNone(sounds.load(self.fmt))
        self.made()
        path = next(self.dir.glob("sounds-*.bin"))
        path.write_bytes(path.read_bytes()[:-5])                            # cut short
        self.assertIsNone(sounds.load(self.fmt))
        path.write_bytes(b"nonsense")
        self.assertIsNone(sounds.load(self.fmt))
        sounds.CACHE[0] = None                                              # nowhere to keep them: as before
        self.assertIsNone(sounds.load(self.fmt))
        sounds.save(self.fmt, {"move": b"xx"})
        sounds.CACHE[0] = self.dir / "file.txt"
        (self.dir / "file.txt").write_text("x")                             # a folder that can't be made
        with self.assertLogs(sounds.log, "WARNING"):
            sounds.save(self.fmt, {"move": b"xx"})


class StuckClose(unittest.TestCase):
    """SP 4 2026-12-19 (0.9.15 rc3): a game started outside CartShelf as it went to rest left SDL's audio thread stuck writing to
    ALSA; pygame.mixer.quit() on the main thread waited for it for good. The close now runs on a thread, waited for a while."""

    def _sounds(self):
        s = sounds.Sounds("off")
        s.mode, s.ok = "all", True
        return s

    def test_a_stuck_close_never_holds_the_caller(self):
        import threading
        import time
        release = threading.Event()
        self.addCleanup(release.set)
        s = self._sounds()
        with mock.patch.object(sounds.pygame.mixer, "get_init", return_value=(44100, -16, 2)), \
                mock.patch.object(sounds.pygame.mixer, "quit", side_effect=lambda: release.wait(5)) as quit_:
            t0 = time.monotonic()
            s.suspend(0.2)
            self.assertLess(time.monotonic() - t0, 1.0)
            self.assertTrue(s.closing())
            self.assertFalse(s.ok)
            s.suspend(0.1)                       # a second suspend waits on the same close, no second quit
            self.assertEqual(quit_.call_count, 1)
            with mock.patch.object(sounds.pygame.mixer, "init") as init:
                s.resume()                       # nothing opened while it still closes
                s.play("move")
                init.assert_not_called()
            self.assertFalse(s.ok)
            release.set()
            s._closer.join(2)
        self.assertFalse(s.closing())
        with mock.patch.object(sounds.pygame.mixer, "get_init", return_value=False), \
                mock.patch.object(sounds.pygame.mixer, "init") as init:
            s._open = mock.Mock(wraps=s._open)
            s.play("move")                       # the skipped open is tried again at the next sound
            s._open.assert_called_once()

    def test_a_normal_close_is_done_when_suspend_returns(self):
        s = self._sounds()
        with mock.patch.object(sounds.pygame.mixer, "get_init", return_value=(44100, -16, 2)), \
                mock.patch.object(sounds.pygame.mixer, "quit") as quit_:
            s.suspend()
            quit_.assert_called_once()
        self.assertFalse(s.closing())


if __name__ == "__main__":
    unittest.main()
