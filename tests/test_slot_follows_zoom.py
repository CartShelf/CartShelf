"""The bottom bar's slot follows the cart's width at every Games size; a disc drive's well shrinks below Normal and
stays as it is from Normal up (owner, 2026-11-25)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402


class SlotFollowsZoomTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, ext in (("snes", "sfc"), ("psx", "chd")):
            (roms / sid).mkdir(parents=True)
            for t in ("Alpha", "Beta", "Gamma"):
                (roms / sid / f"{t}.{ext}").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)
        cfg.animations = False
        self.app = App(cfg, headless=True)
        self.app.theme.bar_mode, self.app.theme.bar_style = "all", "system"

    def tearDown(self):
        from cartshelf import bars
        bars.ZOOM[0] = 1.0
        pygame.quit()
        self.tmp.cleanup()

    def _open(self, sid, zoom):
        app = self.app
        app.cfg.games_zoom = zoom
        app.mode = "home"
        app.enter_shelf(next(i for i, s in enumerate(app.shelves) if s.id == sid))
        app.set_index(1)
        r = app.renderer
        r.__dict__.pop("_bot", None)      # nothing held from the size before
        r._slot = None
        return r

    def _notch(self, sid, zoom):
        from cartshelf.bars import bar_notch
        r = self._open(sid, zoom)
        return bar_notch(self.app.theme, sid, r.bar_cart_w(self.app)), r.slot_width(self.app)

    def test_cart_slot_follows_the_cart_at_every_size(self):
        from cartshelf.bars import fitted_width
        widths = []
        for z in ("smallest", "small", "normal", "large", "largest"):
            r = self._open("snes", z)
            cart_w = r.bar_cart_w(self.app)
            self.assertEqual(r.slot_width(self.app), fitted_width("snes", cart_w))
            widths.append(fitted_width("snes", cart_w))
        self.assertEqual(widths, sorted(widths))           # grows with the cart
        self.assertLess(widths[0], widths[2])
        self.assertGreater(widths[3], widths[2])
        self.assertEqual(widths[4], widths[3])              # ... up to Large: Largest keeps Large's slot
        self.assertAlmostEqual(widths[0] / widths[2], 0.7, delta=0.06)   # (4 px steps, the snug spare)

    def test_cart_fits_its_slot_when_it_drops_in(self):
        from cartshelf import bars
        for z in ("smallest", "normal", "largest"):
            r = self._open("snes", z)
            cart_w = r.bar_cart_w(self.app)
            notch = bars.bar_notch(self.app.theme, "snes", cart_w)
            spare = bars.P(bars.slot_spare("snes"))
            from cartshelf.config import zoom_factor
            from cartshelf.ui import box_height
            shown = r.art.get(self.app.game, box_height("snes", zoom_factor(z))).get_width()   # the cart as drawn
            fit = min(0.7, (notch - spare) / shown)         # shelf_fx._cart_focus
            if z != "largest":
                self.assertAlmostEqual(fit, 0.7, delta=0.03)    # the same share of the cart: snug
            else:
                self.assertLess(fit, 0.66)                      # Large's slot: the cart shrinks a little more to fit

    def test_disc_drive_shrinks_below_normal_only(self):
        from cartshelf import bars
        full = bars.P(bars.CONSOLE_BARS["psx"]["entry"][1])
        got = {z: self._notch("psx", z)[0] for z in ("smallest", "small", "normal", "large", "largest")}
        self.assertEqual((got["normal"], got["large"], got["largest"]), (full, full, full))   # capped at Normal
        self.assertLess(got["smallest"], got["small"])
        self.assertLess(got["small"], full)
        self.assertAlmostEqual(got["smallest"] / full, 0.7, delta=0.03)
        self.assertIsNone(self._notch("psx", "smallest")[1])      # a drive has no sliding slot

    def test_bar_draws_at_every_size(self):
        for sid in ("snes", "psx"):
            for z in ("smallest", "small", "normal", "large", "largest"):
                self._open(sid, z)
                self.app.render()


if __name__ == "__main__":
    unittest.main()
