"""Interface sounds: made in code, quiet, and fully off when switched off."""
import sys
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
