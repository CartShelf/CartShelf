"""Versions of one painting: found with the title moved and other colours, by way of a third one too; other art stays apart."""
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pygame

from cartshelf import versions


def painting(seed: int) -> pygame.Surface:
    r, s = random.Random(seed), pygame.Surface((300, 450))
    s.fill((40, 50, 90))
    for _ in range(60):
        pygame.draw.circle(s, [r.randrange(256) for _ in range(3)], (r.randrange(300), r.randrange(450)), r.randrange(12, 50))
    return s


def titled(s, y: int, dark: int = 0) -> pygame.Surface:
    s = s.copy()
    s.fill((dark, dark, 0), special_flags=pygame.BLEND_RGB_SUB)
    pygame.draw.rect(s, (255, 200, 0), (30, y, 240, 80))
    pygame.draw.rect(s, (160, 0, 0), (60, y + 25, 180, 30))
    return s


class Tests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(versions.forget)

    def test_a_moved_title_and_darker_colours(self):
        a, b = (versions._grid(titled(painting(1), y, d)) for y, d in ((20, 0), (340, 30)))
        self.assertTrue(versions.same_art(a, b))

    def test_other_art_with_the_same_title(self):
        """Now and then one is taken for another's version (it is still there, at the end of the list); hardly ever, though."""
        g = [versions._grid(titled(painting(n), 20)) for n in range(1, 9)]
        mixed = [(i, j) for i in range(8) for j in range(i) if versions.same_art(g[i], g[j]) or versions.same_art(g[j], g[i])]
        self.assertLessEqual(len(mixed), 2, mixed)              # (of 28 pairs)

    def test_a_plain_picture_is_like_nothing(self):
        plain = versions._grid(pygame.Surface((300, 450)))
        self.assertFalse(versions.same_art(plain, plain))

    def test_links_count(self):
        alike = {("a", "c"), ("b", "c"), ("d", "e")}
        with mock.patch.object(versions, "same_files", side_effect=lambda x, y, look, rest: (x, y) in alike):
            self.assertEqual(versions.groups(["a", "b", "c", "d", "e"]), [0, 0, 0, 3, 3])

    def test_only_what_is_remembered_and_stopping(self):
        with mock.patch.object(versions, "same_files", return_value=True) as asked:
            self.assertEqual(versions.groups(["a", "b", "c"], stop=lambda: asked.call_count > 0), [0, 0, 2])
        with tempfile.TemporaryDirectory() as d:
            paths = [str(Path(d) / n) for n in ("a.png", "b.png")]
            for path, y in zip(paths, (20, 340)):
                pygame.image.save(titled(painting(1), y), path)
            self.assertEqual(versions.groups(paths, look=False), [0, 1])
            self.assertFalse(versions._grids)
            self.assertEqual(versions.groups(paths), [0, 0])
            self.assertEqual(versions.groups(paths, look=False), [0, 0])

    def test_a_missing_file(self):
        self.assertFalse(versions.same_files("/no/a.png", "/no/b.png"))
