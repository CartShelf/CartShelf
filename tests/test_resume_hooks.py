"""Resume / Start over wired in (resume.py by its own session; hook note resume-hook-note-for-ui-session-2026-11-22.md):
A on a game with a saved state asks first, before the insert; the answer reaches the launch command; B starts nothing;
remote launches never ask; Game Settings has the switch."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import menus, resume  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class ResumeHookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "Zelda.gba").write_bytes(b"x")
        self.data = Path(self.tmp.name) / "data"
        self.app = App(load_config(str(roms), str(self.data), dry_run=True, windowed=True, profile="desktop-dev"),
                       headless=True)
        self.app.cfg.animations = False
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("gba"))
        self.game = self.app.game
        resume.set_autosave(self.app.device.conf, True)
        state = resume.state_path(resume.saves_dir(self.app.cfg), self.game)
        state.parent.mkdir(parents=True)
        state.write_bytes(b"s" * max(resume.MIN_STATE_BYTES, 16))
        self.state = state

    def tearDown(self):
        menus.KIOSK[0] = None
        pygame.quit()
        self.tmp.cleanup()

    def launched(self):
        """Run the launch path for real (not a dry run) with a fake emulator; the command it got."""
        seen = []
        self.app.cfg.dry_run = False
        patches = (mock.patch("cartshelf.app.launcher.run", side_effect=lambda cmd: seen.append(cmd) or (True, "")),
                   mock.patch("cartshelf.app.launcher.plan", return_value=["/usr/bin/emulatorlauncher", "-system",
                                                                            "gba", "-rom", str(self.game.path)]),
                   mock.patch("cartshelf.app.pygame.display.quit"), mock.patch.object(self.app, "_open_display"))
        return seen, patches

    def test_a_asks_first_and_resume_starts_with_autosave(self):
        seen, patches = self.launched()
        with patches[0], patches[1], patches[2], patches[3]:
            self.app.on_action("a")
            self.assertIsNotNone(self.app.resume_prompt)              # asked, nothing started yet
            self.assertEqual(seen, [])
            self.app.render()
            self.app.on_action("a")                                    # Resume (the default)
        self.assertIsNone(self.app.resume_prompt)
        self.assertEqual(len(seen), 1)
        self.assertIn("-autosave", seen[0])
        self.assertTrue(self.state.exists())                           # the save stays

    def test_start_over_sets_the_save_aside(self):
        seen, patches = self.launched()
        with patches[0], patches[1], patches[2], patches[3]:
            self.app.on_action("a")
            self.app.on_action("right")
            self.app.on_action("a")                                    # Start over
        self.assertEqual(len(seen), 1)
        self.assertFalse(self.state.exists())                          # moved aside, never deleted
        self.assertTrue(any(p.name.startswith(self.state.name) for p in self.state.parent.iterdir()))

    def test_b_starts_nothing(self):
        seen, patches = self.launched()
        with patches[0], patches[1], patches[2], patches[3]:
            self.app.on_action("a")
            self.app.on_action("b")
        self.assertIsNone(self.app.resume_prompt)
        self.assertEqual(seen, [])

    def test_no_state_or_switch_off_never_asks(self):
        resume.set_autosave(self.app.device.conf, False)
        with mock.patch.object(self.app, "_begin_launch") as begin:
            self.app.on_action("a")
        begin.assert_called_once()
        self.assertIsNone(self.app.resume_prompt)

    def test_a_failed_start_over_starts_nothing(self):
        seen, patches = self.launched()
        with patches[0], patches[1], patches[2], patches[3], \
                mock.patch.object(resume, "move_aside", side_effect=OSError("read-only")):
            self.app.on_action("a")
            self.app.on_action("right")
            self.app.on_action("a")
        self.assertEqual(seen, [])
        self.assertIn("nothing was started", self.app.toast[0])

    def test_remote_launches_never_ask(self):
        with mock.patch.object(resume, "check") as check, mock.patch.object(self.app, "launch") as launch:
            self.app.launch(self.game)
        check.assert_not_called()
        launch.assert_called_once()

    def test_game_settings_switch(self):
        page = menus.game_settings(self.app)
        row = next(i for i in page.items if i.label == "Resume prompt")
        row.load()
        self.assertTrue(row.value)
        row.change(False)
        self.assertFalse(resume.autosave_on(self.app.device.conf))
        self.assertNotIn("Auto save / load", [i.label for i in page.items])

    def test_one_name_on_a_system_s_page_too(self):
        # owner's pick A, 2026-11-30 (review-resume-prompt-name-before-after.png): the same setting had two names
        page = menus.system_settings(self.app, self.game.system.id)
        row = next(i for i in page.items if i.label == "Resume prompt")
        self.assertNotIn("Auto save / load", [i.label for i in page.items])
        self.assertIn("Default: as in Game Settings", row.help)
        row.load()
        self.assertEqual(row.value, "")                                     # Default: Game Settings' switch decides
        row.change("0")
        self.assertFalse(resume.autosave_on(self.app.device.conf, self.game.system.id))
        self.assertTrue(resume.autosave_on(self.app.device.conf))           # the others still follow Game Settings


if __name__ == "__main__":
    unittest.main()
