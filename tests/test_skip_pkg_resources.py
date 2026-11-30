"""The handheld's start skips pkg_resources (SP 2026-11-29: 1.4 s of importing CartShelf's 3.9 s, all of it from pygame.pkgdata, which
falls back to plain file paths without it). Only on a Knulli card, never when it is already loaded, and nothing in CartShelf needs it."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class Skip(unittest.TestCase):
    def setUp(self):
        import main
        self.main = main
        self.saved = sys.modules.get("pkg_resources", "absent")
        self.addCleanup(self.restore)

    def restore(self):
        if self.saved == "absent":
            sys.modules.pop("pkg_resources", None)
        else:
            sys.modules["pkg_resources"] = self.saved

    def test_only_on_the_handheld(self):
        sys.modules.pop("pkg_resources", None)
        with tempfile.TemporaryDirectory() as card:
            self.assertFalse(self.main.skip_pkg_resources(os.path.join(card, "missing")))
            self.assertNotIn("pkg_resources", sys.modules)
            self.assertTrue(self.main.skip_pkg_resources(card))
            self.assertIsNone(sys.modules["pkg_resources"])
            with self.assertRaises(ImportError):
                import pkg_resources  # noqa: F401
            sys.modules["pkg_resources"] = loaded = mock.Mock()
            self.assertFalse(self.main.skip_pkg_resources(card))   # already loaded: left alone
            self.assertIs(sys.modules["pkg_resources"], loaded)

    def test_pygame_and_cartshelf_start_without_it(self):
        code = ("import sys; sys.modules['pkg_resources'] = None; import os; os.environ['SDL_VIDEODRIVER'] = 'dummy'; "
                "import pygame, pygame.pkgdata; import cartshelf.app; pygame.init(); pygame.font.Font(None, 20).render('x', True, (0, 0, 0)); "
                "print('ok', pygame.pkgdata.resource_exists('pygame', 'x'))")
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr[-1500:])
        self.assertIn("ok False", out.stdout)

    def test_nothing_in_cartshelf_uses_it(self):
        found = []
        for path in list((ROOT / "cartshelf").rglob("*.py")) + [ROOT / "main.py"]:
            text = path.read_text(encoding="utf-8", errors="replace")
            for n, line in enumerate(text.splitlines(), 1):
                if re.search(r"^\s*(import pkg_resources|from pkg_resources)", line):
                    found.append(f"{path.relative_to(ROOT)}:{n}")
        self.assertEqual(found, [])

    def test_it_runs_before_pygame_is_imported(self):
        src = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertLess(src.index("\nskip_pkg_resources()"), src.index("from cartshelf"))


if __name__ == "__main__":
    unittest.main()
