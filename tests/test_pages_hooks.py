"""Info, Play stats and Backup & restore wired in (info_page / stats_page / backup by their own session; hook note
info-stats-backup-hooks-2026-11-22.md): full-screen pages over the dimmed screen, B back to the menu they came from;
a restore asks first and reloads what the app holds in memory."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import backup, info_page, menus, motion, stats_page  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class PageHookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        for n in ("A.gba", "B.gba"):
            (roms / "gba" / n).write_bytes(b"x")
        self.data = Path(self.tmp.name) / "data"
        self.app = App(load_config(str(roms), str(self.data), dry_run=True, windowed=True, profile="rg34xx-sp"),
                       headless=True)
        self.app.cfg.animations = False
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("gba"))

    def tearDown(self):
        menus.KIOSK[0] = None
        pygame.quit()
        self.tmp.cleanup()

    def test_info_opens_from_this_game_and_b_returns(self):
        game_page = menus.this_game(self.app, self.app.game)
        self.assertEqual(game_page.items[1].label, "Info")                  # the card at once (fewest clicks, 2026-11-28)
        self.assertLessEqual(len(game_page.items), 7)
        self.app.menu = game_page.load()
        with mock.patch.object(info_page, "draw") as draw:
            game_page.items[1].action()
            self.assertIsNotNone(self.app.page)
            self.assertIsNone(self.app.menu)
            self.app.render()
        draw.assert_called_once()
        self.assertEqual(draw.call_args[0][1]["title"], self.app.game.title)
        self.app.on_action("b")
        self.assertIsNone(self.app.page)
        self.assertIs(self.app.menu, game_page)                             # B: back to This game

    def test_play_stats_from_games_and_library(self):
        self.app.state.plays[self.app.game.key] = {"n": 2, "secs": 3600}
        lib = menus.library_page(self.app)
        self.assertLessEqual(len(lib.items), 7)
        with mock.patch.object(stats_page, "draw") as draw:
            next(i for i in lib.items if i.label == "Play stats").action()
            self.app.render()
        self.assertEqual(draw.call_args[0][1], stats_page.compute(self.app.state.plays,
                                                                  {g.key: g for g in self.app.all_games()}))
        self.app.on_action("start")
        self.assertIsNone(self.app.page)

    def test_a_page_is_drawn_once_then_copied_until_it_changes(self):
        """SP 2026-11-22: redrawing the shelf under a page every frame held them at 22-29 fps."""
        drawn = []
        self.app.open_page(lambda c: drawn.append(1), lambda a: "stay")
        with mock.patch.object(self.app.renderer, "draw") as scene:
            for _ in range(5):
                self.app.render()
            self.assertEqual(len(drawn), 1)                                # once
            scene.assert_not_called()                                      # the shelf isn't drawn under it
            self.app.on_action("down")
            self.app.render()
            self.app.render()
        self.assertEqual(len(drawn), 2)                                    # again after a button

    def test_the_resume_prompt_freezes_the_shelf_under_it(self):
        from cartshelf import resume
        st = resume.SavedState(self.data / "x.state.auto", 0, 1024)
        prompt = resume.ResumePrompt("Zelda", st)
        self.app.resume_prompt = (self.app.game, prompt)
        with mock.patch.object(self.app.renderer, "draw", wraps=self.app.renderer.draw) as scene,                 mock.patch.object(prompt, "draw", wraps=prompt.draw) as card:
            for _ in range(4):
                self.app.render()
            self.assertEqual((scene.call_count, card.call_count), (1, 1))
            self.app.on_action("right")                                    # Start over: drawn again
            self.app.render()
        self.assertEqual((scene.call_count, card.call_count), (2, 2))
        self.app.resume_prompt = None

    def test_backup_then_restore_asks_and_reloads(self):
        system = menus.system_menu(self.app)
        self.assertLessEqual(len(system.items), 7)
        self.app.state.favorites[:] = ["gba:A.gba"]
        self.app.state.save()
        next(i for i in system.items if i.label == "Backup & restore").action()     # (System opens it directly, fewest clicks 2026-11-28)
        self.app.render()
        self.app.on_action("a")                                       # Back up now
        self.assertEqual(len(backup.list_backups(self.data)), 1)
        self.app.state.favorites[:] = []
        self.app.state.save()
        self.app.on_action("down")
        self.app.on_action("a")                                       # the backup -> its confirm card
        self.app.render()
        self.assertEqual(self.app.state.favorites, [])                # nothing yet: it asks first
        self.app.on_action("right")                                   # (Cancel is chosen first, and a yes at once means nothing yet: 763a27b)
        later = motion.now() + menus.ASK_REST + 0.1
        with mock.patch.object(motion, "now", return_value=later):
            self.app.on_action("a")                                   # yes
        self.assertEqual(self.app.state.favorites, ["gba:A.gba"])     # reloaded from the restored file
        self.assertEqual(json.loads((self.data / "state.json").read_text(encoding="utf-8"))["favorites"],
                         ["gba:A.gba"])
        self.app.on_action("b")
        self.assertIsNone(self.app.page)


if __name__ == "__main__":
    unittest.main()
