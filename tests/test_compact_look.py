"""compact_look.py, "cover B" (owner's pick, 2026-11-22): only canvases narrower than 3:2 use it; buttons fit; a real
App draws it with touch targets for the carts / consoles and the three buttons."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cartshelf import compact_look  # noqa: E402


class CompactRuleTests(unittest.TestCase):
    def test_sp_16x9_and_wide_canvases_never_compact(self):
        for size in ((720, 480), (1080, 720), (1280, 720), (1680, 720), (2520, 1080), (852, 480)):
            self.assertFalse(compact_look.is_compact(*size), size)

    def test_narrower_than_3x2_is_compact(self):
        for size in ((1080, 1192), (948, 1048), (960, 720), (1280, 960), (1240, 1080), (720, 720), (719, 480)):
            self.assertTrue(compact_look.is_compact(*size), size)


class LayoutTests(unittest.TestCase):
    """The owner's low shelf (2026-11-23): the buttons at the top, the shelf at the bottom, from 4:3 (540 units) to a phone held upright
    (1680). Real insets, fonts and the bar's place: test_android_low_shelf.py."""
    def test_every_compact_height_fits(self):
        from types import SimpleNamespace as NS
        from cartshelf import scale
        import pygame
        scale.set_scale(1.5)
        try:
            for hu in (540, 627, 651, 720, 796, 1080, 1680):
                h = int(round(hu * 1.5))
                for mode in ("off", "all"):
                    app = NS(canvas=pygame.Surface((1080, 8)), mode="shelf", theme=NS(bar_mode=mode, bar_style="system"), build="lite")
                    lay = compact_look.layout(h, app)
                    k = 1.5
                    self.assertGreaterEqual(lay["floor"] - lay["big"] - 16 * k, lay["row"][1], hu)
                    self.assertLessEqual(lay["floor"] + (78 + 32 + 6 + 20) * k, lay["bar_top"] + 1, hu)
                    self.assertEqual(lay["bottom"], h)
                    self.assertEqual(lay["bar_top"] < lay["bottom"], mode == "all")
                    rects = [r for r, *_ in compact_look.buttons(app, 1080, h)]
                    self.assertEqual([a for *_, a in compact_look.buttons(app, 1080, h)], ["b", "l", "start"])
                    self.assertTrue(all(0 <= r.left and r.right <= 1080 and r.top >= 0 for r in rects))
                    self.assertTrue(all(a.right < b.left for a, b in zip(rects, rects[1:])))
            self.assertEqual(compact_look.layout(2520, app)["big"], compact_look.BIG_H * 1.5)      # room: the full cart
        finally:
            scale.set_scale(1.0)


class SystemsRowTests(unittest.TestCase):
    """Systems, upright: even gaps between the consoles' real widths, also beside a narrow Wii (owner, 2026-11-23)."""
    ASPECTS = [1.87, 0.89, 0.28, 0.61, 1.32, 3.86, 0.28, 0.28, 2.3, 1.0, 0.28]

    def row(self, cam, w=1080, big=450, aspects=None):
        from types import SimpleNamespace as NS
        a = aspects or self.ASPECTS
        app = NS(shelves=[NS(id=i) for i in range(len(a))])
        r = NS(consoles=NS(aspect=lambda i: a[i]))
        return compact_look._row(app, r, big, len(a), cam, w)

    def width(self, i, d, w=1080, big=450):
        part = 1 - (1 - compact_look.NEIGHBOUR) * min(abs(d), 1.0)
        a = self.ASPECTS[i]
        return max(8, round(min(big * part, w * compact_look.WIDEST * part / a) / 4) * 4) * a

    def test_even_gaps_and_the_chosen_one_in_the_middle(self):
        from cartshelf.scale import pxf
        for w, big in ((1080, 450), (948, 400), (720, 300)):
            for k in range(len(self.ASPECTS)):
                row = self.row(float(k), w, big)
                self.assertAlmostEqual(row[k], w / 2)
                ids = list(row)
                self.assertEqual(ids, list(range(ids[0], ids[-1] + 1)))
                for i, j in zip(ids, ids[1:]):
                    gap = (row[j] - self.width(j, j - k, w, big) / 2) - (row[i] + self.width(i, i - k, w, big) / 2)
                    self.assertAlmostEqual(gap, pxf(compact_look.GAP), delta=0.01, msg=(w, k, i))
                right, left = row[ids[-1]] + self.width(ids[-1], 1, w, big) / 2, row[ids[0]] - self.width(ids[0], 1, w, big) / 2
                self.assertTrue(right > w - pxf(compact_look.GAP) - 1 or ids[-1] == len(self.ASPECTS) - 1 or ids[-1] - k == compact_look.MOST, (w, k))
                self.assertTrue(left < pxf(compact_look.GAP) + 1 or ids[0] == 0 or k - ids[0] == compact_look.MOST, (w, k))

    def test_the_way_is_smooth(self):
        last, far = None, 0.0
        for q in range(0, 100 * (len(self.ASPECTS) - 1) + 1):
            row = self.row(q / 100)
            ids = list(row)
            self.assertTrue(all(row[i] < row[j] for i, j in zip(ids, ids[1:])), q)
            for i in row:
                if last and i in last:
                    far = max(far, abs(row[i] - last[i]))
            last = row
        self.assertLess(far, 1080 * 0.72 / 100)                   # a hundredth of the way: never a jump

    def test_few_and_one(self):
        self.assertEqual(self.row(0.0, aspects=[0.3]), {0: 540.0})
        self.assertEqual(len(self.row(1.0, aspects=[0.3, 0.3])), 2)
        self.assertEqual(list(self.row(0.5, aspects=[0.3, 3.0])), [0, 1])


class RealRenderTests(unittest.TestCase):
    SCRIPT = r"""
import os, sys, time
from pathlib import Path
root, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(root))
roms = out / "roms"
(roms / "gba").mkdir(parents=True)
for t in ("Aurora Run", "Brick Garden", "Comet Kid"):
    (roms / "gba" / f"{t}.gba").write_bytes(b"\0" * 16)
from cartshelf import profiles
profiles.PROFILES["test-compact"] = profiles.Profile("test-compact", "lite", roms, out / "data", dry_run=True,
                                                     fullscreen=False, width=720, height=796, draw_scale=1.5)
os.environ["CARTSHELF_PROFILE"] = "test-compact"
from cartshelf.app import App
from cartshelf.config import load_config
from cartshelf import compact_look, pointer
app = App(load_config(str(roms), str(out / "data"), dry_run=True, windowed=True, scale=1), headless=True)
pointer.enable(True)
def settle(s):
    t = 0.0
    while t < s:
        app.update(1 / 60, time.monotonic() + t); t += 1 / 60
print("compact", compact_look.is_compact(*app.canvas.get_size()))
for label in ("home", "shelf"):
    if label == "shelf":
        app.on_action("a"); settle(1.2); app.on_action("right"); settle(0.6)
    pointer.begin_frame()
    compact_look.draw(app.renderer, app.canvas, app)
    hits = [(k, a) for r, k, a in pointer._hits]
    print(label, sorted(set(k for k, a in hits)), sorted(a for k, a in hits if k == "action"),
          sorted(a for k, a in hits if k == "item"))
"""

    def test_draws_home_and_shelf_with_touch_targets(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
            r = subprocess.run([sys.executable, "-c", self.SCRIPT, str(ROOT), d], env=env, cwd=str(ROOT),
                               capture_output=True, text=True, timeout=180)
            self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
            lines = {ln.split(" ", 1)[0]: ln for ln in r.stdout.splitlines() if ln.split(" ")[0] in
                     ("compact", "home", "shelf")}
            self.assertEqual(lines["compact"], "compact True")
            self.assertEqual(lines["home"].split(" ", 1)[1].split("]")[0] + "]", "['action', 'item']")
            self.assertIn("['l', 'r', 'start']", lines["home"])
            self.assertIn("['b', 'l', 'start']", lines["shelf"])
            self.assertIn("[0, 1, 2]", lines["shelf"])      # the selected cart and both neighbours are tappable


class HookTests(unittest.TestCase):
    """Renderer.draw's hook (ui.py): a narrow canvas gets the compact view through App.render, and the resume prompt
    (App._render_still -> renderer.draw + prompt) draws over it (functionality session's check, 2026-11-22)."""
    SCRIPT = r"""
import os, sys, time
from pathlib import Path
root, out, w, h = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
sys.path.insert(0, str(root))
roms = out / "roms"
(roms / "gba").mkdir(parents=True)
for t in ("Aurora Run", "Brick Garden", "Comet Kid"):
    (roms / "gba" / f"{t}.gba").write_bytes(b"\0" * 16)
from cartshelf import profiles
profiles.PROFILES["test-hook"] = profiles.Profile("test-hook", "lite", roms, out / "data", dry_run=True,
                                                  fullscreen=False, width=w, height=h, draw_scale=1.5)
os.environ["CARTSHELF_PROFILE"] = "test-hook"
import pygame
from cartshelf.app import App
from cartshelf.config import load_config
from cartshelf import compact_look, resume
calls = []
real = compact_look.draw
compact_look.draw = lambda *a: (calls.append(1), real(*a))[1]
app = App(load_config(str(roms), str(out / "data"), dry_run=True, windowed=True, scale=1), headless=True)
def settle(s):
    t = 0.0
    while t < s:
        app.update(1 / 60, time.monotonic() + t); t += 1 / 60
settle(1.0); app.on_action("a"); settle(1.2)
calls.clear(); app.render(); print("compact_calls", len(calls))
pygame.image.save(app.canvas, str(out / "shelf.png"))
before = app.canvas.copy()
state = resume.SavedState(out / "x.state", time.time() - 3600, 1000)
app.resume_prompt = (app.game, resume.ResumePrompt(app.game.title, state))
calls.clear(); app.render(); print("prompt_compact_calls", len(calls))
pygame.image.save(app.canvas, str(out / "prompt.png"))
diff = sum(1 for x in range(0, before.get_width(), 9) for y in range(0, before.get_height(), 9)
           if before.get_at((x, y)) != app.canvas.get_at((x, y)))
print("prompt_changed_samples", diff)
"""

    def run_case(self, w, h, d):
        env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
        r = subprocess.run([sys.executable, "-c", self.SCRIPT, str(ROOT), d, str(w), str(h)], env=env,
                           cwd=str(ROOT), capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        return dict(ln.split(" ", 1) for ln in r.stdout.splitlines() if ln.split(" ")[0].endswith(("calls", "samples")))

    def test_narrow_canvas_draws_compact_and_the_prompt_over_it(self):
        with tempfile.TemporaryDirectory() as d:
            got = self.run_case(720, 796, d)
            self.assertEqual(got["compact_calls"], "1")
            self.assertEqual(got["prompt_compact_calls"], "1")        # the still under the prompt is the compact view
            self.assertGreater(int(got["prompt_changed_samples"]), 100)  # and the prompt really draws over it

    def test_sp_and_wide_canvases_never_reach_compact(self):
        for w in (720, 852, 1120):
            with tempfile.TemporaryDirectory() as d:
                got = self.run_case(w, 480, d)
                self.assertEqual((got["compact_calls"], got["prompt_compact_calls"]), ("0", "0"), w)


if __name__ == "__main__":
    unittest.main()
