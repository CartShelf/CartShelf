"""cartshelf.log's "start-up steps" line (owner 2026-12-02, "exiting a game and returning to cartshelf still feels slow"; start_steps.py):
one line at the first frame with each start-up step's ms; after a game it starts at the game's end (python's start + the imports)."""
import json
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

from cartshelf import handoff, start_steps  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class StepsLine(unittest.TestCase):
    def test_each_step_its_ms_and_the_total(self):
        clock = Clock()
        steps = start_steps.Steps(clock)
        for dt, name in ((0.25, "screen"), (0.5, "Controllers"), (1.0, "first frame")):
            clock.t += dt
            steps.mark(name)
        clock.t += 0.125
        self.assertEqual(steps.line(), "set-up 250, screen 500, Controllers 1000, first frame 125 ms; total 1875 ms from App's start")
        steps.mark("later")                                              # after the first frame: nothing more
        self.assertNotIn("later", steps.line())

    def test_after_a_game_it_starts_at_the_games_end(self):
        clock = Clock()
        steps = start_steps.Steps(clock)
        steps.before = handoff.since_end({"result": {"end": 500.0}}, now_up=501.4)
        clock.t += 0.6
        self.assertEqual(steps.line(), "python start + imports 1400, set-up 600 ms; total 2000 ms after the game ended")
        self.assertIsNone(handoff.since_end({"result": {}}, now_up=501.4))
        with mock.patch.object(handoff, "uptime", return_value=None):                # not Linux: no uptime
            self.assertIsNone(handoff.since_end({"result": {"end": 500.0}}))


class InTheApp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name) / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "A.gb").write_bytes(b"x")
        self.data = Path(tmp.name) / "data"
        from cartshelf.config import load_config
        self.cfg = load_config(str(roms), str(self.data), dry_run=True, windowed=True)
        self.addCleanup(pygame.quit)

    def start(self, env=None):
        from cartshelf import app as app_mod
        with mock.patch.object(app_mod, "on_device", return_value=False), mock.patch.dict(os.environ, env or {}):
            a = app_mod.App(self.cfg, headless=False)
        self.addCleanup(lambda: a.renderer.art.stop(10.0))
        with self.assertLogs("cartshelf.app", "INFO") as logs:
            a.render()
        lines = [l for l in logs.output if "start-up steps:" in l]
        self.assertEqual(len(lines), 1, logs.output)
        with self.assertNoLogs("cartshelf.app", "INFO"):
            a.render()                                                   # once: the first frame only
        return lines[0].split("start-up steps: ", 1)[1]

    def names(self, line):
        return [part.rsplit(" ", 1)[0] for part in line.split(" ms;")[0].split(", ")]

    def test_a_start(self):
        line = self.start()
        self.assertEqual(self.names(line), ["set-up", "screen", "Starting", "Controllers", "Sounds and theme", "theme", "renderer",
                                            "Your games", "library",
                                            "Pictures", "Ready", "logo", "prep", "first frame"])
        self.assertTrue(line.endswith("from App's start"), line)

    def test_after_a_game(self):
        h = self.data / "handoff"
        h.mkdir(parents=True)
        (h / "place.json").write_text(json.dumps({"mode": "home", "title": "A"}))
        (h / "result").write_text("code=0 start=100 end=400\n")
        with mock.patch.object(handoff, "uptime", return_value=401.5):
            line = self.start({"CARTSHELF_AFTER_GAME": "1"})
        self.assertEqual(self.names(line), ["python start + imports", "set-up", "screen", "Starting", "Controllers", "Sounds and theme", "theme",
                                            "renderer", "Your games", "library", "back where you were", "pages", "Pictures", "Ready", "logo", "prep",
                                            "first frame"])
        self.assertTrue(line.startswith("python start + imports 1500, "), line)
        self.assertTrue(line.endswith("after the game ended"), line)

    def test_headless_writes_nothing(self):
        from cartshelf import app as app_mod
        a = app_mod.App(self.cfg, headless=True)
        self.addCleanup(lambda: a.renderer.art.stop(10.0))
        self.assertIsNone(a._steps)


if __name__ == "__main__":
    unittest.main()
