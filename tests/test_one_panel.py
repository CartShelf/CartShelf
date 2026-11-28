"""Never two menus, panels or cards open on top of each other (owner's rule, all platforms, 2026-11-23): what opens by a held button, a
finger or by itself stays away while something is open."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCRIPT = r"""
import json, os, sys, time
from pathlib import Path
out, profile = Path(sys.argv[2]), sys.argv[3]
sys.path.insert(0, sys.argv[1])
if profile == "android": os.environ["CARTSHELF_PROFILE"] = "android"
else: os.environ.pop("CARTSHELF_PROFILE", None)
import pygame
(out / "roms/gba").mkdir(parents=True)
for n in ("Aurora", "Comet", "Delta"): (out / "roms/gba" / f"{n}.gba").write_bytes(b"x")
from cartshelf.config import load_config
from cartshelf.app import App
from cartshelf import hold_menu, filters
if profile == "android":
    from cartshelf.android import launch
    launch.is_installed = lambda p, jni=None: p == "com.retroarch"
kw = {"screen_size": (1280, 720)} if profile == "android" else {}
app = App(load_config(str(out / "roms"), str(out / "data"), dry_run=True, profile=profile, **kw), headless=True)
app.saver.minutes = 0; app.cfg.animations = False
app.enter_shelf([s.id for s in app.shelves].index("gba")); app.fx.items.clear(); app.shelf_label = None
app.state.plays[app.game.key] = {"secs": 60, "last": 5, "count": 1}; app.state.recents[:] = [app.game.key]
R = {}
NAMES = ("filter_pick", "page", "search", "studio", "entry", "wizard", "desk_editor", "kiosk_screen", "combo_entry", "loading", "scanning", "resume_prompt")
def shut(): app.menu = app.switcher = app.filter_pick = None
# each opens when nothing is open
hold_menu.open_for(app, 0); R["hold"] = app.menu is not None; shut()
app.open_switcher(); R["switcher"] = app.switcher is not None; shut()
app.open_filter_pick(); R["filter"] = app.filter_pick is not None; shut()
# none over another
R["over"] = []
for n in NAMES:
    old = getattr(app, n); setattr(app, n, {"shelf": "gba", "sel": 0} if n == "filter_pick" else "wifi")
    hold_menu.open_for(app, 0); hold_menu.open_sort(app); app.open_switcher()
    if n != "filter_pick": app.open_filter_pick()
    if app.menu is not None or app.switcher is not None or n != "filter_pick" and app.filter_pick is not None: R["over"].append(n)
    setattr(app, n, old); shut()
hold_menu.open_for(app, 0); m = app.menu
app.open_filter_pick(); app.open_switcher(); hold_menu.open_sort(app); hold_menu.open_for(app, 1)
R["over a menu"] = [app.filter_pick is None, app.switcher is None, app.menu is m]; shut()
app.open_switcher(); app.open_filter_pick(); hold_menu.open_for(app, 0); hold_menu.open_sort(app)
R["over the switcher"] = [app.filter_pick is None, app.menu is None]; shut()
# R held while a finger's sheet opens
app.input.is_down = lambda b: b == "r"
app._r_at = app.t - filters.HOLD_S - 1
hold_menu.open_for(app, 0); app._r_tick(); R["R held"] = [app.filter_pick is None, app.menu is not None]; shut()
app.input.is_down = lambda b: False
if profile == "android":
    from cartshelf.android import first_run, fresh
    # a locked kiosk waits for the last save: not under a search or Jump back in
    R["wait"] = []
    started = []; app.start_launch = lambda g: started.append(g.title)
    for n in ("search", "switcher", "filter_pick", "page", "kiosk_screen", None):
        app.fresh_left = ("other", time.monotonic() - fresh.SAVE - 1); app.fresh_wait = {"game": app.game, "menu": None}
        if n: setattr(app, n, "x")
        fresh.tick(app); R["wait"].append([n, len(started), app.fresh_wait])
        if n: setattr(app, n, None)
    lib, app.library = app.library, {}
    R["first"] = []
    for n in ("kiosk_screen", "filter_pick", "combo_entry", "search", None):
        if n: setattr(app, n, "wifi")
        first_run.maybe(app); R["first"].append([n, app.menu is not None])
        if n: setattr(app, n, None)
print(json.dumps(R))
"""


class OnePanel(unittest.TestCase):
    def run_app(self, profile):
        with tempfile.TemporaryDirectory() as d:
            env = {**os.environ, "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"}
            p = subprocess.run([sys.executable, "-c", SCRIPT, str(ROOT), d, profile], capture_output=True, text=True, env=env, timeout=200)
        self.assertEqual(p.returncode, 0, p.stderr[-2500:])
        return json.loads(p.stdout.strip().splitlines()[-1])

    def test_every_build(self):
        for profile in ("rg34xx-sp", "pc"):
            with self.subTest(profile):
                r = self.run_app(profile)
                self.assertEqual((r["hold"], r["switcher"], r["filter"]), (True, True, True))
                self.assertEqual(r["over"], [])
                self.assertEqual(r["over a menu"], [True, True, True])
                self.assertEqual(r["over the switcher"], [True, True])
                self.assertEqual(r["R held"], [True, True])
                if profile == "android":
                    self.assertEqual(r["wait"], [[n, 0, None] for n in ("search", "switcher", "filter_pick", "page", "kiosk_screen")] + [[None, 1, None]])
                    self.assertEqual(r["first"], [[n, False] for n in ("kiosk_screen", "filter_pick", "combo_entry", "search")] + [[None, True]])


if __name__ == "__main__":
    unittest.main()
