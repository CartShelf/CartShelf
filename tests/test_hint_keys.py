"""Hints follow the last input (2026-11-22, owner): keyboard -> square keycaps with the real keys,
controller -> round button badges."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class HintKeysTests(unittest.TestCase):
    def setUp(self):
        import pygame
        from cartshelf import art, hint_keys
        pygame.init()
        if hasattr(art, "reset_fonts"):
            art.reset_fonts()
        hint_keys.DEVICE[0] = "pad"

    def tearDown(self):
        from cartshelf import hint_keys
        hint_keys.DEVICE[0] = "pad"

    def test_names_follow_the_device(self):
        from cartshelf import hint_keys
        self.assertEqual(hint_keys.name("A"), "A")
        hint_keys.DEVICE[0] = "keyboard"
        self.assertEqual([hint_keys.name(k) for k in ("A", "B", "Y", "L / R", "SELECT", "START")],
                         ["Enter", "Esc", "V", "Q / W", "Space", "Tab"])

    def test_keyboard_names_match_the_key_map(self):
        import pygame
        from cartshelf import hint_keys, inputs
        by_action = {}
        for k, action in inputs.KEYMAP.items():
            by_action.setdefault(action, set()).add(pygame.key.name(k).lower())
        for label, action in (("A", "a"), ("B", "b"), ("X", "x"), ("Y", "y"), ("L", "l"), ("R", "r"),
                              ("SELECT", "select"), ("START", "start")):
            shown = hint_keys.KEYBOARD[label].lower()
            shown = {"enter": "return", "esc": "escape"}.get(shown, shown)   # pygame's own key names
            self.assertIn(shown, by_action[action], label)

    def test_input_remembers_the_last_device(self):
        import pygame
        from cartshelf.inputs import Input
        inp = Input({"b0": "a"})
        self.assertEqual(inp.last_device, "pad")
        inp.actions(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0, unicode="\r",
                                       scancode=0), 0.0)
        self.assertEqual(inp.last_device, "keyboard")
        inp.actions(pygame.event.Event(pygame.JOYBUTTONDOWN, button=0, joy=0, instance_id=0), 0.1)
        self.assertEqual(inp.last_device, "pad")

    def test_keyboard_keycaps_are_square(self):
        import pygame
        from cartshelf import hint_keys
        c = pygame.Surface((200, 40))
        c.fill((0, 0, 0))
        hint_keys.key(c, 10, 20, "A", 13, (20, 20, 24), (240, 236, 226), 20, 12, 20)
        round_corner = c.get_at((10, 10))[:3]
        c.fill((0, 0, 0))
        hint_keys.DEVICE[0] = "keyboard"
        hint_keys.key(c, 10, 20, "A", 13, (20, 20, 24), (240, 236, 226), 20, 12, 20)
        square_corner = c.get_at((11, 11))[:3]
        self.assertEqual(round_corner, (0, 0, 0))          # a round badge leaves its corner empty
        self.assertNotEqual(square_corner, (0, 0, 0))      # a keycap fills nearly to the corner


if __name__ == "__main__":
    unittest.main()
