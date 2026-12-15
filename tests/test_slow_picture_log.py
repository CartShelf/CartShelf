"""A picture that takes SLOW_LOAD_S or longer to load is named in cartshelf.log with its size (owner 2026-12-03: one Cart Editor frame
on the SP took 19 s in art.image_label's load, and which picture it was wasn't known)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art  # noqa: E402


class SlowPicture(unittest.TestCase):
    def setUp(self):
        pygame.init()
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "hero.png"
        pygame.image.save(pygame.Surface((64, 20)), str(self.path))

    def test_a_slow_load_is_named_with_its_size(self):
        with mock.patch.object(art, "SLOW_LOAD_S", 0.0), mock.patch.object(art.log, "info") as info:
            self.assertIsNotNone(art.image_label(self.path, 40, 30, "gba"))
        info.assert_called_once()
        self.assertIn("slow picture", info.call_args[0][0])
        self.assertEqual(info.call_args[0][1:3], (self.path, 64))
        self.assertEqual(info.call_args[0][3], 20)

    def test_a_quick_one_says_nothing(self):
        with mock.patch.object(art.log, "info") as info:
            art.image_label(self.path, 40, 30, "gba")
        info.assert_not_called()

    def test_an_unreadable_one_is_as_before(self):
        bad = self.path.with_name("bad.png")
        bad.write_bytes(b"nope")
        with mock.patch.object(art, "SLOW_LOAD_S", 0.0), mock.patch.object(art.log, "info") as info, \
                mock.patch.object(art.log, "warning") as warn:
            self.assertIsNone(art.image_label(bad, 40, 30, "gba"))
        warn.assert_called_once()
        info.assert_not_called()


if __name__ == "__main__":
    unittest.main()
