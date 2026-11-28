"""The icons of a game's own menu (hold_menu.py, the PC's card): each row has its own, and START's tiles keep theirs."""
import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import menu_look as ml  # noqa: E402

START = ("This game", "Look", "Games & Library", "Controls", "Controls & Wi-Fi", "Accounts", "System", "This shelf", "This system",
         "Game Settings", "Display & Sound", "Quit", "Favorite")


def pixels(label):
    pygame.init()
    return pygame.image.tobytes(ml.icon(ml.icon_name(label), (200, 90, 80)), "RGBA")


class GameIcons(unittest.TestCase):
    ROWS = ("Play", "Favorite", "Sort", "Info", "Cart Editor", "Folder", "Hide", "Move to trash...",
            "Uninstall in Steam...", "Remove from Puzzles")

    def test_every_row_has_its_own(self):
        got = [pixels(r) for r in self.ROWS]
        self.assertEqual(len(set(got)), len(got))
        self.assertNotIn(pixels("something new"), got)

    def test_words_that_start_alike(self):
        self.assertEqual(ml.icon_name("Move to Recycle Bin..."), ml.icon_name("Move to trash..."))
        self.assertEqual(ml.icon_name("Remove or uninstall..."), "remove")
        self.assertEqual((ml.icon_name("Open"), ml.icon_name("")), ("play", ""))

    def test_starts_tiles_keep_theirs(self):
        for label in START:
            self.assertEqual(ml.icon_name(label), ml.ICONS[label])
        new = {"play", "sort", "edit", "folder", "hide", "trash", "uninstall", "remove"}
        self.assertFalse(new & {ml.ICONS[label] for label in START})


if __name__ == "__main__":
    unittest.main()
