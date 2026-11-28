"""System > Backup & restore > Share saves (its last row; share_saves.py): a list, and a page of steps for each way."""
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

from cartshelf import menu_look as ml  # noqa: E402
from cartshelf import menus, share_saves  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.scale import px as P  # noqa: E402


class ShareSavesTests(unittest.TestCase):
    def app(self, profile, **kw):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "roms" / "gba").mkdir(parents=True)
        (base / "roms" / "gba" / "A.gba").write_bytes(b"x")
        app = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1, profile=profile, **kw), headless=True)
        app.mode = "home"
        app.toast = None
        self.addCleanup(pygame.quit)
        return app

    def open(self, app):
        system = menus.system_menu(app)
        labels = [i.label for i in system.items]
        self.assertIn("Backup & restore", labels)                    # the page itself, no "Backup & saves" page (fewest clicks, 2026-11-28)
        self.assertNotIn("Backup & saves", labels)
        self.assertEqual(next(i for i in system.items if i.label == "Backup & restore").kind, "action")
        return share_saves.menu(app)                                  # (the backup page's last row opens it: test_info_stats_backup)

    def test_the_list(self):
        for profile in ("desktop-dev", "pc"):
            app = self.app(profile)
            m = self.open(app)
            self.assertEqual([i.label for i in m.items], ["Syncthing", "RetroArch Cloud Sync", "RomM", "1Retro", "Phones and private folders"])
            self.assertTrue(all(i.help for i in m.items))
            pygame.quit()

    def test_a_page_fits_and_goes_back(self):
        for profile, kw in (("desktop-dev", {}), ("pc", {})):
            app = self.app(profile, **kw)
            app.menu = lst = self.open(app).load()
            for k in range(len(lst.items)):
                lst.sel = k
                app.on_action("a")
                page = app.menu
                self.assertTrue(page.numbered)
                with mock.patch.object(share_saves, "text", wraps=share_saves.text) as drawn, mock.patch.object(ml, "draw_rows", side_effect=AssertionError):
                    app.render()
                words = " ".join(c.args[1] for c in drawn.call_args_list)
                for w in (page.steps[0], *page.steps[1], page.steps[2]):
                    for part in w.split():
                        self.assertIn(part, words, page.title)             # nothing cut off
                    self.assertNotIn("...", words.replace("Android/data/...", ""))
                foot = P(ml.HINT_Y) - P(16)                                # nothing down at the hints
                W = app.canvas.get_width()
                row = {app.canvas.get_at((x, foot))[:3] for x in range(P(40), W - P(40), 3)}
                self.assertLessEqual(max(max(v) for v in row), 60, page.title)
                app.on_action("down")
                app.render()
                app.on_action("a" if k % 2 else "b")
                self.assertIs(app.menu, lst)
            pygame.quit()

    def test_what_it_says(self):
        for profile, want, never in (("desktop-dev", "/userdata/saves", "syncthing.net"), ("pc", "syncthing.net", "/userdata")):
            app = self.app(profile)
            words = " ".join(w for way in share_saves.ways(app) for w in (*way[2], way[3]))
            self.assertIn(want, words)
            self.assertNotIn(never, words)
            for name, _, steps, note in share_saves.ways(app):
                self.assertIn("backup", note)
                self.assertLessEqual(len(steps), 4, name)
            self.assertIn("Not checked: RomM on Knulli", words)
            pygame.quit()

    def test_it_runs_and_asks_nothing(self):
        src = Path(share_saves.__file__).read_text(encoding="utf-8")
        for bad in ("subprocess", "urllib", "socket", "requests", "open(", "http://"):
            self.assertNotIn(bad, src)


if __name__ == "__main__":
    unittest.main()
