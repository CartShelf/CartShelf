"""The user's own pictures that are only in the cloud (manager, 2026-11-25): fetched on a background thread, never read on the
main thread while a frame waits; drawn without them until they're here, and the miss isn't cached. Real OFFLINE attributes on
temporary files only (Windows)."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import art, screensaver_look, shapes  # noqa: E402

WIN = sys.platform == "win32"


def set_offline(p: Path, on: bool) -> None:
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.SetFileAttributesW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
    if not k.SetFileAttributesW(str(p), 0x1000 if on else 0x80):
        raise OSError(ctypes.get_last_error(), "SetFileAttributesW")


def png(path: Path, size=(40, 30)) -> Path:
    pygame.image.save(pygame.Surface(size), str(path))
    return path


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.addCleanup(art._FETCHING.clear)
        self.addCleanup(art._FETCHED.clear)

    def wait_fetched(self, path):
        key = os.path.normcase(str(path))
        end = time.monotonic() + 5
        while key in art._FETCHING and time.monotonic() < end:
            time.sleep(0.01)
        self.assertNotIn(key, art._FETCHING)


@unittest.skipUnless(WIN, "file attributes: Windows")
class Later(Base):
    def test_a_local_picture_is_read_now(self):
        self.assertFalse(art.later(png(self.dir / "a.png")))

    def test_a_cloud_picture_is_fetched_once_in_the_background(self):
        p = png(self.dir / "c.png")
        set_offline(p, True)
        self.addCleanup(set_offline, p, False)
        started = []
        real = threading.Thread

        def count(*a, **k):
            started.append(k.get("name"))
            return real(*a, **k)
        done = threading.Event()
        with mock.patch.object(art.threading, "Thread", count):
            self.assertTrue(art.later(p, done=done.set))
            self.assertTrue(art.later(p))                       # asked again while it is on its way: no second read
            self.assertTrue(done.wait(5))
            self.wait_fetched(p)
            self.assertTrue(art.later(p))                       # (still marked as only in the cloud here: not again for RETRY_S)
        self.assertEqual(started, ["art-fetch"])
        clock = time.monotonic                                  # (art.time is the time module itself)
        with mock.patch.object(art.time, "monotonic", lambda: clock() + art.RETRY_S + 1), \
                mock.patch.object(art.threading, "Thread", count):
            self.assertTrue(art.later(p))
            self.wait_fetched(p)
        self.assertEqual(started, ["art-fetch", "art-fetch"])

    def test_a_loading_thread_reads_it_itself(self):
        p = png(self.dir / "c.png")
        set_offline(p, True)
        self.addCleanup(set_offline, p, False)
        got = []
        t = threading.Thread(target=lambda: got.append(art.later(p)))
        t.start()
        t.join(5)
        self.assertEqual(got, [False])
        self.assertEqual(art._FETCHING, {})


class Sites(Base):
    """Each place that reads the user's art on the main thread: with later() saying "not yet", nothing is loaded and nothing
    is cached; once it's here, it is read as ever."""

    def test_shape_art_size(self):
        p = png(self.dir / "s.png", (64, 32))
        shapes._sizes.clear()
        with mock.patch.object(art, "later", return_value=True), mock.patch("builtins.open", side_effect=AssertionError("read")):
            self.assertIsNone(shapes.picture_size(p))
        self.assertEqual(shapes._sizes, {})
        self.assertEqual(tuple(shapes.picture_size(p)), (64, 32))

    def test_slideshow(self):
        p = png(self.dir / "art.png", (300, 200))
        cache = screensaver_look.Cache()
        with mock.patch.object(art, "later", return_value=True),                 mock.patch.object(pygame.image, "load", side_effect=AssertionError("loaded on the main thread")):
            self.assertIsNone(cache.get(p, (100, 80)))
        self.assertEqual(dict(cache.items), {})
        self.assertIsNotNone(cache.get(p, (100, 80)))

if __name__ == "__main__":
    unittest.main()
