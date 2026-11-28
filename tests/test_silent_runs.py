"""Tests and renders make no sound (2026-11-22: the owner kept hearing the "select" sound; test_rom_setup
played it on the real sound device). The app itself keeps its sound."""
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SILENT = re.compile(r'SDL_AUDIODRIVER"(?:, |\] = )"dummy"|SDL_AUDIODRIVER="dummy"')
RUNNERS = ["tools/preview.py", "tools/animation_strips.py", "tools/bench_shelf.py", "tools/profile_startup.py",
           "tools/make_port.py", "tools/dev/test_brief.py"]


class SilentRunTests(unittest.TestCase):
    def test_runners_pick_the_dummy_driver_before_pygame(self):
        for name in RUNNERS:
            text = (ROOT / name).read_text(encoding="utf-8")
            m = SILENT.search(text)
            self.assertTrue(m, name)
            first = re.search(r"^ *import pygame", text, re.M)
            if first:
                at = [i.start() for i in SILENT.finditer(text)]
                app = text.find("from cartshelf.app import")
                self.assertTrue(any(a < first.start() or (app > 0 and a < app) for a in at), name)

    def test_tests_that_open_the_real_app_are_silent(self):
        # headless=False gives the app its sounds; an uncaught one also plays under plain `python -m unittest`
        found = 0
        for f in sorted((ROOT / "tests").glob("test_*.py")):
            text = f.read_text(encoding="utf-8")
            if f.name != Path(__file__).name and re.search(r"App\([^\n]*headless=False", text):
                found += 1
                self.assertRegex(text, SILENT, f.name)
        self.assertGreaterEqual(found, 4)

    def test_test_brief_silences_itself_and_its_children(self):
        env = {k: v for k, v in os.environ.items() if k != "SDL_AUDIODRIVER"}
        code = ("import sys, subprocess; sys.path.insert(0, 'tools/dev'); import test_brief; "
                "test_brief.run(['test_silent_runs.NothingTests']); "
                "print(subprocess.run([sys.executable, '-c', 'import os; print(os.environ.get(\"SDL_AUDIODRIVER\"))'],"
                " capture_output=True, text=True).stdout.strip())")
        r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.stdout.strip().splitlines()[-1:], ["dummy"], r.stderr[-500:])

    def test_the_real_app_keeps_its_sound(self):
        # main.py, the PC / demo entry points, the app and its sounds never choose the dummy driver for themselves
        for name in ("main.py", "tools/pc_main.py", "cartshelf/sounds.py"):
            self.assertNotIn("SDL_AUDIODRIVER", (ROOT / name).read_text(encoding="utf-8"), name)
        app = (ROOT / "cartshelf/app.py").read_text(encoding="utf-8")
        self.assertNotIn('environ["SDL_AUDIODRIVER"]', app)
        self.assertNotIn("setdefault(\"SDL_AUDIODRIVER\"", app)


class NothingTests(unittest.TestCase):
    def test_nothing(self):
        pass


if __name__ == "__main__":
    unittest.main()
