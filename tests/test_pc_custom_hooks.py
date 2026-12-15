"""The PC build's own shelves and programs (PC/Lite session's cartshelf/pc/custom*.py) hooked into the
functionality session's files (2026-11-21): app.build_shelves / home_action, menus (START, layout "A"),
ui (the Systems page line). The handheld never imports cartshelf.pc."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from cartshelf import menus  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf import record  # noqa: E402
from cartshelf.systems import BY_ID  # noqa: E402


class PcHookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.roms = Path(self.tmp.name) / "roms"
        (self.roms / "nes").mkdir(parents=True)
        (self.roms / "nes" / "A.nes").write_bytes(b"x")

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def app(self, profile="pc"):
        cfg = load_config(str(self.roms), str(Path(self.tmp.name) / f"data-{profile}"), dry_run=True,
                          windowed=True, profile=profile)
        return App(cfg, headless=True)

    def with_shelves(self, app, *extra):
        """Add (empty) shelves the way pc/custom.py's systems would."""
        app.systems = tuple(app.systems) + tuple(
            record.replace(BY_ID["ports"], id=sid, name=name) for sid, name in extra)
        app.build_shelves()

    def test_add_bay_stays_even_when_empty(self):
        app = self.app()
        self.assertIsNotNone(app.pc_menus)
        self.assertFalse(app.cfg.show_empty_systems)
        self.with_shelves(app, ("user-u1", "My tools"), ("add", "Add"), ("snes", "Super Nintendo"))
        ids = [s.id for s in app.shelves]
        self.assertNotIn("user-u1", ids)              # programs show through folders now (owner, 2026-11-22)
        self.assertIn("add", ids)
        self.assertNotIn("snes", ids)                 # an ordinary empty system still follows the setting

    def test_a_on_the_add_bay_opens_the_add_page(self):
        app = self.app()
        self.with_shelves(app, ("add", "Add"))
        app.mode = "home"
        app.home_i = [s.id for s in app.shelves].index("add")
        app.on_action("a")
        self.assertEqual(app.mode, "home")
        self.assertEqual(app.menu.title, "Add")
        self.assertEqual([i.label for i in app.menu.items], ["Add a program", "New custom folder", "Add a system"])

    def test_a_user_program_gets_its_own_items_not_cart_colour_or_emulator(self):
        app = self.app()
        system = record.replace(BY_ID["ports"], id="user-u1", name="My tools")
        game = mock.Mock(system=system, key="user-u1:p1", title="Notepad", demo=False)
        with mock.patch.object(app.pc_menus, "game_items", return_value=[menus.info("Rename", lambda: "")]) as gi:
            page = menus.this_game(app, game)
        gi.assert_called_once_with(app, game)
        self.assertEqual([i.label for i in page.items], ["Favorite", "Rename", "New folder...", "Hide this program",
                                                       "Remove or uninstall..."])   # + folders, Hide (item 4), uninstall

    def test_the_add_bay_says_what_it_is_for(self):
        app = self.app()
        self.with_shelves(app, ("add", "Add"))
        app.mode = "home"
        app.home_i = [s.id for s in app.shelves].index("add")
        seen = []
        real = app.renderer._centered

        def spy(c, text, *a, **k):
            seen.append(text)
            return real(c, text, *a, **k)
        with mock.patch.object(app.renderer, "_centered", spy):
            app.render()
        self.assertIn("programs, folders, systems", seen)
        self.assertNotIn("0 games", seen)

    def test_handheld_never_imports_the_pc_package(self):
        code = ("import os, sys; os.environ['SDL_VIDEODRIVER'] = 'dummy'; sys.path.insert(0, r'%s');"
                "from cartshelf.app import App; from cartshelf.config import load_config; from cartshelf import menus;"
                "a = App(load_config(r'%s', r'%s', dry_run=True, windowed=True, profile='rg34xx-sp'), headless=True);"
                "a.mode = 'home'; a.enter_shelf(0); a.home_action('a') if False else None;"
                "[0 for _ in menus.walk_items(a)]; a.render();"
                "print('pc' if any(m.startswith('cartshelf.pc') for m in sys.modules) else 'clean', a.pc_menus)"
                % (ROOT, self.roms, Path(self.tmp.name) / "data-sp"))
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
        self.assertEqual(out.stdout.strip().splitlines()[-1], "clean None", out.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
