"""GPU carts on older Knulli (batocera.conf, no knulli.conf): on by default there, not on Batocera; and a handheld whose
graphics chip doesn't work gets the plain screen, drawn by the CPU, by itself."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pygame  # noqa: E402

from cartshelf import gpu_carts  # noqa: E402


class _Cfg:
    gpu_carts = None


def _no_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith("CARTSHELF_GPU_CARTS")}
    return mock.patch.dict(os.environ, env, clear=True)


class OlderKnulli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.conf, self.version, self.knulli = base / "batocera.conf", base / "batocera.version", base / "knulli.conf"
        for p in (_no_env(), mock.patch.multiple(gpu_carts, KNULLI_CONF=str(self.knulli), OLDER_CONF=str(self.conf),
                                                 OLDER_VERSION=str(self.version), REFUSED=[None])):
            p.start()
            self.addCleanup(p.stop)

    def wanted(self, version, cfg=None):
        self.conf.write_text("")
        self.version.write_text(version)
        return gpu_carts.wanted(cfg or _Cfg())

    def test_on_by_default_on_the_tested_release(self):
        for line in ("gladiator-ii 2025/09/02 10:00\n", "Knulli Gladiator II\n", "knulli-gladiator_ii-20250902\n"):
            self.assertTrue(self.wanted(line), line)

    def test_off_on_batocera_and_untested_releases(self):
        for line in ("41 2025/01/20 12:00\n", "", "firefly 2024/12/01\n", "gladiator 2025/06/01\n", "gladiator-iii\n"):
            self.assertFalse(self.wanted(line), line)

    def test_off_without_the_files(self):
        self.assertFalse(gpu_carts.wanted(_Cfg()))
        self.version.write_text("gladiator-ii")
        self.assertFalse(gpu_carts.wanted(_Cfg()))              # no batocera.conf
        self.version.unlink()
        self.conf.write_text("")
        self.assertFalse(gpu_carts.wanted(_Cfg()))              # no version line

    def test_newer_knulli_as_before(self):
        self.knulli.write_text("")
        self.assertTrue(gpu_carts.wanted(_Cfg()))

    def test_the_users_choice_wins(self):
        cfg = _Cfg()
        cfg.gpu_carts = False
        self.assertFalse(self.wanted("gladiator-ii", cfg))

    def test_refused_in_this_run_beats_everything(self):
        cfg = _Cfg()
        cfg.gpu_carts = True
        gpu_carts.REFUSED[0] = "no GPU"
        self.assertFalse(self.wanted("gladiator-ii", cfg))


class NoWorkingChip(unittest.TestCase):
    """The real App on the handheld's way of opening the screen, with SDL's software renderer: "no graphics chip"."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        (base / "roms/gba").mkdir(parents=True)
        for n in range(4):
            (base / f"roms/gba/Cart {n}.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        env = _no_env()
        env.start()
        self.addCleanup(env.stop)
        cfg = load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1, profile="rg34xx-sp")
        self.app = App(cfg, headless=True)
        self.addCleanup(pygame.quit)
        self.addCleanup(gpu_carts.GPU.lost)
        cfg.gpu_carts, cfg.fullscreen = True, True
        self.fail_file = base / "gpu_fail"
        for p in (mock.patch("cartshelf.app.on_device", return_value=True), mock.patch.object(gpu_carts, "REFUSED", [None]),
                  mock.patch.object(gpu_carts, "FAIL_FILE", str(self.fail_file)), mock.patch.object(gpu_carts.GPU, "fail", "")):
            p.start()
            self.addCleanup(p.stop)
        self.flags = []

    def open(self, wrap=None):
        real = pygame.display.set_mode

        def set_mode(size=(0, 0), flags=0, *a, **k):
            self.flags.append(bool(flags & pygame.SCALED))
            if wrap is not None:
                wrap(flags)
            return real((self.app.cfg.width, self.app.cfg.height), flags & pygame.SCALED)
        with mock.patch("pygame.display.set_mode", set_mode):
            self.app._open_display()

    def shows_the_shelf(self):
        app = self.app
        app.opening = None
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        for n in range(30):
            if n == 10:
                app.set_index(app.index + 1)
            app.update(1 / 60, n / 60)
            app.render()
            app.present()
        self.assertFalse(gpu_carts.GPU.active)
        shot = pygame.display.get_surface()
        self.assertIs(shot, app.window)
        self.assertGreater(len({tuple(shot.get_at((x, y))) for x in range(0, 700, 35) for y in range(0, 470, 47)}), 5)

    def test_no_graphics_chip_opens_the_plain_screen_once(self):
        self.open()
        self.assertEqual(self.flags, [True, False])
        self.assertIsNone(gpu_carts.GPU.ren)
        self.assertFalse(pygame.display.get_surface().get_flags() & pygame.SCALED)
        self.shows_the_shelf()
        self.open()                                  # after a game: no second try
        self.assertEqual(self.flags, [True, False, False])
        self.shows_the_shelf()

    def test_a_refused_screen_opens_the_plain_one(self):
        def refuse(flags):
            if flags & pygame.SCALED:
                raise pygame.error("no renderer")
        self.open(refuse)
        self.assertEqual(self.flags, [True, False])
        self.shows_the_shelf()
        self.open(refuse)
        self.assertEqual(self.flags, [True, False, False])

    def test_a_screen_failure_asked_for_happens_once(self):
        self.fail_file.write_text("screen\n")
        self.open()
        self.assertEqual(self.flags, [False])
        self.assertIn("a test asked for it", gpu_carts.REFUSED[0])
        self.assertFalse(self.fail_file.exists())
        self.shows_the_shelf()

    def test_a_chip_failure_asked_for_happens_once(self):
        self.fail_file.write_text("chip\n")
        with mock.patch.dict(os.environ, {"CARTSHELF_GPU_CARTS_SOFT": "1"}):
            self.open()
        self.assertEqual(self.flags, [True, False])
        self.assertFalse(self.fail_file.exists())
        self.shows_the_shelf()

    def test_no_failure_unless_asked_for(self):
        self.assertEqual(gpu_carts.forced_failure(), "")
        self.fail_file.write_text("nonsense")
        self.assertEqual(gpu_carts.forced_failure(), "")
        self.assertFalse(self.fail_file.exists())

    def test_no_sdl_calls_opens_the_plain_screen(self):
        with mock.patch.dict(os.environ, {"CARTSHELF_GPU_CARTS_SOFT": "1"}), \
                mock.patch.object(gpu_carts.GPU, "sdl", None), \
                mock.patch.object(gpu_carts, "_load_sdl", side_effect=AttributeError("SDL_RenderGeometry")):
            self.open()
        self.assertEqual(self.flags, [True, False])
        self.shows_the_shelf()

    def test_a_chip_that_stops_working_leaves_the_cpu_drawing(self):
        self.stops_working()

    def test_a_drawing_failure_asked_for(self):
        self.fail_file.write_text("draw")
        self.stops_working(asked=True)

    def stops_working(self, asked=False):
        with mock.patch.dict(os.environ, {"CARTSHELF_GPU_CARTS_SOFT": "1"}):
            self.open()
        if gpu_carts.REFUSED[0] is not None:
            self.skipTest(f"this pygame opens no SCALED screen here: {gpu_carts.REFUSED[0]}")
        self.assertEqual(self.flags, [True])
        self.assertTrue(gpu_carts.GPU.ren)
        app = self.app
        app.opening = None
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        sdl, flips, real = gpu_carts.GPU.sdl, [], pygame.display.flip

        class Broken:
            def __getattr__(self, name):
                return (lambda *a: -1) if name == "SDL_RenderCopy" else getattr(sdl, name)
        shown, off = 0, None
        with mock.patch.object(gpu_carts.GPU, "sdl", sdl), \
                mock.patch("pygame.display.flip", lambda: (flips.append(1), real())):
            for n in range(160):
                if n == 120 and not asked:           # (past the entrance, onto the shelf at rest)
                    self.assertTrue(gpu_carts.GPU.ren)
                    gpu_carts.GPU.sdl = Broken()
                if n == 125:
                    app.set_index(app.index + 1)
                app.toast = None
                app.update(1 / 60, n / 60)
                app.render()
                before = len(flips)
                app.present()
                if gpu_carts.GPU.ren is None and off is None:
                    off = n
                    self.assertGreater(len(flips), before)      # the very frame that failed is shown the plain way
                shown += off is not None and len(flips) > before
        self.assertIsNotNone(off, "the broken chip was never used")
        self.assertIn("off after an error", gpu_carts.GPU.why)
        self.assertGreater(shown, 1)


if __name__ == "__main__":
    unittest.main()
