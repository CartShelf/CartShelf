"""Shell Studio (tools/shellstudio): spec -> cart picture + label rect as CartShelf reads them, and the
headless measure / compare / preview helpers the sessions use instead of looking at pictures."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from shellstudio import compare, measure, preview, render  # noqa: E402

GB = ROOT / "assets" / "shells" / "gb.json"
PLAIN = {"recess": {"rect": []}, "label": {"rect": [0, 0, 1, 1]},
         "corners": {c: {"type": "round", "r": 0} for c in render.CORNERS}}


def alpha(surf, x, y):
    return surf.get_at((x, y))[3]


def small(**kw):
    spec = dict(PLAIN, size_mm=[40, 40], px_per_mm=4)
    spec.update(kw)
    return render.normalise(spec)


class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        cls.spec = render.load(GB)
        cls.img = render.render(cls.spec)

    def test_gb_is_todays_cart_size_with_the_step_cut_out(self):
        self.assertEqual(self.img.get_size(), (456, 520))
        self.assertEqual(alpha(self.img, 450, 6), 0)            # the top-right step
        self.assertEqual(alpha(self.img, 450, 27), 255)         # just under it
        self.assertEqual(alpha(self.img, 1, 300), 0)            # sides step in below the waist
        self.assertEqual(alpha(self.img, 228, 260), 255)
        self.assertEqual(alpha(self.img, 0, 0), 0)              # rounded corner

    def test_gb_matches_the_approved_option_c_drawing(self):
        try:
            import draw_gb
        except ImportError:
            self.skipTest("tools/draw_gb.py not here")
        old = render.WORDING                 # the owner's approved wording (2026-11-22) came after option C:
        try:                                 # the shell itself must still match option C exactly
            render.WORDING = "off"
            shell = render.render(self.spec)
        finally:
            render.WORDING = old
        r = compare.compare(draw_gb.draw_real(), shell, draw_gb.label_fractions("real"),
                            render.label_fractions(self.spec))
        self.assertEqual(r["iou"], 1.0)
        self.assertLess(r["mean_pixel_diff"], 1.0)
        self.assertEqual(r["big_diff_px"], 0)
        self.assertEqual(r["label_error_px"], [0, 0, 0, 0])

    def test_label_fractions_are_the_label_rect_over_the_size(self):
        spec = render.normalise({"size_mm": [50, 100], "label": {"rect": [5, 10, 40, 50]}})
        self.assertEqual(render.label_fractions(spec), [0.1, 0.1, 0.8, 0.5])

    def test_normalise_fills_defaults_and_leaves_the_input_alone(self):
        given = {"colour": "#ff0000", "shading": {"strength": 0.5}}
        spec = render.normalise(given)
        self.assertEqual(given, {"colour": "#ff0000", "shading": {"strength": 0.5}})
        self.assertEqual(spec["shading"]["strength"], 0.5)
        self.assertEqual(spec["shading"]["light"], render.DEFAULTS["shading"]["light"])
        self.assertEqual((spec["shape"], spec["mode"]), ("rect", "rect"))

    def test_corner_cuts_notches_and_holes_go_through(self):
        img = render.render(small(
            corners={"tl": {"type": "cut", "size": 8}, "tr": {"type": "round", "r": 0},
                     "bl": {"type": "step", "w": 6, "h": 6, "r": 1}, "br": {"type": "round", "r": 0}},
            marks=[{"type": "notch", "rect": [38, 18, 2, 4]}, {"type": "hole", "x": 20, "y": 30, "r": 2, "through": True}]))
        self.assertEqual(img.get_size(), (160, 160))
        self.assertEqual(alpha(img, 3, 3), 0)                   # cut corner
        self.assertEqual(alpha(img, 159, 0), 255)               # square corner
        self.assertEqual(alpha(img, 5, 155), 0)                 # bottom-left step
        self.assertEqual(alpha(img, 158, 80), 0)                # notch
        self.assertEqual(alpha(img, 80, 120), 0)                # hole
        self.assertEqual(alpha(img, 80, 60), 255)

    def test_top_arc_curves_the_top_edge_like_an_n64_cart(self):
        img = render.render(small(top_arc=4, corners={c: {"type": "round", "r": 0} for c in ("tl", "tr", "bl", "br")}))
        self.assertEqual(alpha(img, 80, 1), 255)                # middle of the top: full height
        self.assertEqual(alpha(img, 1, 8), 0)                   # sides: 4 mm (16 px) lower
        self.assertEqual(alpha(img, 158, 8), 0)
        self.assertEqual(alpha(img, 1, 20), 255)
        self.assertEqual(alpha(img, 80, 158), 255)              # bottom untouched

    def test_wording_is_a_layer_that_can_be_turned_off(self):
        spec = small(recess={}, wording=[{"text": "RETRO", "x": 20, "y": 10, "size": 4, "font": "pixel",
                                          "colour": "#ffffff"},
                                         {"text": "SHELF", "x": 20, "y": 25, "size": 4, "bold": True,
                                          "colour": "#ffffff"}])
        old = render.WORDING
        try:
            render.WORDING = "on"
            with_words = render.render(spec)
            render.WORDING = "off"
            without = render.render(spec)
        finally:
            render.WORDING = old

        def bright(img, y0, y1):
            return sum(1 for x in range(160) for y in range(y0, y1) if img.get_at((x, y))[0] > 200)
        self.assertGreater(bright(with_words, 30, 50), 50)        # pixel-font line
        self.assertGreater(bright(with_words, 90, 110), 50)       # plain-font line
        self.assertEqual(bright(without, 30, 50) + bright(without, 90, 110), 0)
        self.assertNotIn("wording", render.carts_entry(render.normalise(small()))["source"])

    def test_no_brand_wording_in_any_spec(self):
        # owner, 2026-11-22, console icons: no real console / brand names. Carts: CartWordsTests (2026-12-22)
        self.assertEqual(render.brand_words("RetroShelf"), [])
        for text in ("Nintendo", "GAME BOY", "PlayStation 2", "Nintendo Switch", "commodore 64", "Xbox"):
            self.assertNotEqual(render.brand_words(text), [], text)       # the blocklist still knows them
        specs = sorted((ROOT / "assets" / "shells").glob("*.json")) +             sorted((ROOT / "assets" / "console_shells").glob("*.json"))
        self.assertGreater(len(specs), 35)                       # carts + discs + console icons (no cases)
        specs = [p for p in specs if not p.name.endswith(".logo.json")]   # the real carts' words: CartWordsTests
        for path in specs:
            spec = json.loads(path.read_text(encoding="utf-8"))
            self.assertNotIn("wording_public", spec, path.name)          # one layer only
            for line in spec.get("wording") or []:
                self.assertEqual(render.brand_words(line["text"]), [], (path.name, line["text"]))
        # a brand line slipped into a spec is refused in every build, never drawn
        leaky = small(recess={}, wording=[{"text": "SUPER NINTENDO", "x": 20, "y": 20, "size": 6,
                                           "colour": "#ffffff"}])
        self.assertEqual(render.wording_lines(render.normalise(leaky)), [])
        self.assertEqual(pygame.image.tobytes(render.render(leaky), "RGBA"),
                         pygame.image.tobytes(render.render(small(recess={})), "RGBA"))

    def test_body_points_draw_a_measured_outline(self):
        img = render.render(small(recess={}, body_points=[[0, 40], [20, 0], [40, 40]]))   # a triangle
        self.assertEqual(alpha(img, 80, 150), 255)
        self.assertEqual(alpha(img, 5, 5), 0)
        self.assertEqual(alpha(img, 155, 5), 0)

    def test_a_round_body_with_a_hole_like_a_disc(self):
        img = render.render(small(shape="circle", mode="ring",
                                  marks=[{"type": "hole", "x": 20, "y": 20, "r": 2, "through": True}]))
        self.assertEqual(alpha(img, 1, 1), 0)
        self.assertEqual(alpha(img, 80, 80), 0)                 # centre hole
        self.assertEqual(alpha(img, 80, 30), 255)
        self.assertEqual(alpha(img, 2, 80), 255)
        self.assertEqual(render.carts_entry(small(mode="ring"))["mode"], "ring")

    def test_flat_style_has_a_darker_outline_and_no_bevel(self):
        img = render.render(small(style="flat", colour="#808080", outline={"width": 0.5, "k": 0.5}))
        self.assertLess(img.get_at((80, 0))[0], 80)
        self.assertEqual(tuple(img.get_at((80, 80)))[:3], (128, 128, 128))

    def test_shading_strength_zero_is_one_flat_colour(self):
        img = render.render(small(size_mm=[30, 30], colour="#646464", shading={"strength": 0},
                                  grips=[{"x0": 2, "x1": 20, "y": 5, "count": 3}],
                                  panels=[{"rect": [5, 15, 20, 8], "r": 2}]))
        colours = {tuple(img.get_at((x, y))) for x in range(0, 120, 3) for y in range(0, 120, 3)}
        self.assertEqual(colours, {(100, 100, 100, 255)})

    def test_every_mark_type_draws_something(self):
        marks = [{"type": "arrow", "x": 20, "y": 10, "w": 8, "h": 6, "dir": d} for d in ("down", "up", "left", "right")]
        marks += [{"type": "line", "x0": 4, "y0": 30, "x1": 36, "y1": 30},
                  {"type": "dimples", "x": 5, "y": 5, "count": 4, "spacing": 3, "r": 1},
                  {"type": "grill", "rect": [5, 20, 30, 6], "cols": 4, "rows": 2, "gap": 1},
                  {"type": "window", "rect": [10, 15, 20, 10], "r": 1},
                  {"type": "pins", "rect": [5, 34, 30, 4], "count": 12},
                  {"type": "grid", "rect": [4, 2, 32, 6], "cols": 8, "rows": 2},
                  {"type": "ring", "x": 20, "y": 20, "r": 6, "width": 0.5},
                  {"type": "arc", "x": 20, "y": 20, "r": 8, "start": 0.8, "stop": 2.34, "width": 0.6}]
        plain = pygame.image.tobytes(render.render(small()), "RGBA")
        for mk in marks:
            img = render.render(small(marks=[mk]))
            self.assertNotEqual(pygame.image.tobytes(img, "RGBA"), plain, mk["type"] + mk.get("dir", ""))


class CartWordsTests(unittest.TestCase):
    """Owner, 2026-12-22: no "CartShelf" on any cart; words only where the real one has them (checked on photos), the
    real words, in our own type. Everything else is blank plastic."""
    REAL = {"gb": ["GAME BOY"], "gbc": ["GAME BOY COLOR"], "gba": ["GAME BOY ADVANCE"], "md": ["GENESIS"],
            "s32x": ["32X"], "sms": ["SEGA"], "ngpc": ["SNK", "NEOGEO POCKET"], "wsc": ["WonderSwan"],
            "switchcard": ["NINTENDO", "SWITCH"], "pico8": ["PICO-8", "PICO-8 CARTRIDGE"]}
    SHELLS = ROOT / "assets" / "shells"

    def test_only_these_carts_carry_words(self):
        files = {p.name[:-len(".logo.json")]: json.loads(p.read_text(encoding="utf-8"))
                 for p in self.SHELLS.glob("*.logo.json")}
        self.assertEqual({m: [w["text"] for w in d["wording"]] for m, d in files.items()}, self.REAL)
        for media, d in files.items():
            self.assertTrue((self.SHELLS / f"{media}.json").is_file(), media)
            self.assertIn("own type", d["_note"], media)

    def test_no_cart_spec_carries_wording(self):
        for path in self.SHELLS.glob("*.json"):
            if not path.name.endswith(".logo.json"):
                self.assertFalse(json.loads(path.read_text(encoding="utf-8")).get("wording"), path.name)

    def test_carts_json_says_which_carts_have_words(self):
        carts = json.loads((ROOT / "assets" / "carts" / "carts.json").read_text(encoding="utf-8"))
        self.assertEqual({m for m, e in carts.items() if "the real cart's words" in e["source"]}, set(self.REAL))
        self.assertFalse([m for m, e in carts.items() if "wording" in e["source"]])


class ExportTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def carts(self, data):
        (self.dir / "carts.json").write_bytes(render.dump_carts(data))

    def test_export_replaces_only_its_own_entry_byte_for_byte(self):
        self.carts({"gba": {"label": [0.1, 0.1, 0.5, 0.5], "mode": "rect", "source": "Ünïcode ok"},
                    "gb": {"label": [0, 0, 1, 1], "mode": "rect", "note": "kept"},
                    "nes": {"label": [0.2, 0.2, 0.6, 0.6], "mode": "rect"}})
        before = (self.dir / "carts.json").read_bytes()
        spec = render.load(GB)
        png, entry = render.export(spec, self.dir, spec_name="gb.json")
        after = (self.dir / "carts.json").read_bytes()
        self.assertIn(b"\r\n", after)
        self.assertFalse(after.endswith(b"\n"))
        data = json.loads(after)
        self.assertEqual(list(data), ["gba", "gb", "nes"])
        for key in ("gba", "nes"):                              # other entries unchanged, byte for byte
            self.assertIn(render.dump_carts({key: data[key]})[3:-3], before)
            self.assertIn(render.dump_carts({key: data[key]})[3:-3], after)
        self.assertEqual(data["gb"]["label"], render.label_fractions(spec))
        self.assertEqual(data["gb"]["note"], "kept")
        self.assertIn("Shell Studio", data["gb"]["source"])
        self.assertEqual(pygame.image.load(str(png)).get_size(), (456, 520))

    def test_the_real_carts_json_is_in_the_format_export_keeps(self):
        real = ROOT / "assets" / "carts" / "carts.json"
        if not real.is_file():
            self.skipTest("no assets/carts/carts.json")
        raw = real.read_bytes()
        self.assertEqual(render.dump_carts(json.loads(raw)), raw)

    def test_export_refuses_a_carts_json_it_would_reformat(self):
        (self.dir / "carts.json").write_text('{"nes": {"label": [0, 0, 1, 1]}}\n', encoding="utf-8")
        with self.assertRaises(ValueError):
            render.export(render.load(GB), self.dir)
        self.assertFalse((self.dir / "gb.png").exists())        # nothing written

    def test_cartshelf_reads_the_export(self):
        from cartshelf import art
        render.export(render.load(GB), self.dir)
        old = list(art._cart_dirs)
        try:
            art.set_cart_dirs([self.dir])
            img, label, mode = art.template("gb")
            self.assertEqual(img.get_size(), (456, 520))
            self.assertEqual(list(label), render.label_fractions(render.load(GB)))
            self.assertEqual(mode, "rect")
        finally:
            art.set_cart_dirs(old)

    def test_save_round_trips(self):
        spec = render.load(GB)
        render.save(spec, self.dir / "x.json")
        self.assertEqual(render.load(self.dir / "x.json"), spec)


class MeasureCompareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        cls.spec = render.load(GB)
        cls.img = render.render(cls.spec)

    def test_measuring_the_gb_render_gives_back_its_spec(self):
        m = measure.measure(self.img, 57)
        self.assertEqual(m["size_mm"], [57.0, 65.0])
        self.assertEqual(m["plastic"], self.spec["colour"])
        tr = m["corners"]["tr"]
        self.assertEqual((tr["type"], tr["w"], tr["h"]), ("step", 41, 26))
        self.assertEqual(m["side_steps"][0]["inset"], 4)
        sides = dict(m["grips"])
        self.assertEqual(sides["left"]["ys"], [42, 57, 74, 90, 106])
        self.assertEqual(sides["right"]["x_span"], [408, 450])
        x, y, w, h = m["label_area"]
        self.assertLessEqual(abs(x - 51) + abs(y - 144), 3)    # the recess rect
        draft = measure.draft_spec(m, "gb")
        self.assertEqual(draft["corners"]["tr"]["type"], "step")
        r = compare.compare(self.img, render.render(draft))
        self.assertGreater(r["iou"], 0.99)
        self.assertIn("corner tr: step 41 x 26 px", measure.report(m))

    def test_measure_works_on_a_plain_opaque_background(self):
        back = pygame.Surface((560, 620))
        back.fill((250, 250, 250))
        back.blit(self.img, (50, 50))
        m = measure.measure(back, 57)
        self.assertEqual(m["box_in_photo"], [50, 50, 456, 520])

    def test_compare_finds_where_outlines_differ(self):
        same = compare.compare(self.img, self.img.copy())
        self.assertEqual((same["iou"], same["mean_pixel_diff"]), (1.0, 0))
        moved = render.render(dict(self.spec, corners=dict(self.spec["corners"], tr={"type": "round", "r": 0.75})))
        r = compare.compare(self.img, moved)
        self.assertLess(r["iou"], 1.0)
        self.assertEqual(r["b_extra"][0]["rect"][:2], [415, 0])  # the step filled in
        self.assertIn("B extra", compare.report(r))
        line = compare.summary(r)                              # the default output: one line, still actionable
        self.assertNotIn("\n", line)
        self.assertIn("IoU", line)
        self.assertIn("outline off most: B extra", line)
        self.assertIn("[415, 0,", line)

    def test_measure_is_short_by_default_and_full_with_verbose(self):
        m = measure.measure(self.img, 57)
        short, full = measure.report(m), measure.report(m, True)
        self.assertIn("corner tr: step 41 x 26 px", short)     # what a draft needs stays in the short one
        self.assertIn("label/recess area", short)
        self.assertNotIn("edges down the centre:", short)
        self.assertIn("edges down the centre:", full)
        self.assertLess(len(short), len(full))

    def test_previews_never_change_the_shell(self):
        before = pygame.image.tobytes(render.render(self.spec), "RGBA")
        photo = pygame.Surface((100, 120))
        photo.fill((255, 0, 0))
        self.assertEqual(preview.shelf(self.spec, photo).get_size(), (720, 280))
        self.assertEqual(preview.overlay(self.img, photo, 255).get_at((228, 300))[:3], (255, 0, 0))
        self.assertEqual(preview.sheet([self.img, photo], 100).get_height(), 124)
        self.assertEqual(pygame.image.tobytes(render.render(self.spec), "RGBA"), before)


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        from shellstudio.__main__ import main
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(list(args)), 0)
        return out.getvalue()

    def test_render_export_and_check_from_the_command_line(self):
        with tempfile.TemporaryDirectory() as d:
            text = self.run_cli("render", "gb", str(Path(d) / "gb.png"))
            self.assertIn("456 x 520", text)
            text = self.run_cli("export", "gb", "--dest", d)
            self.assertIn("sha256", text)
            self.assertTrue((Path(d) / "carts.json").read_bytes().startswith(b"{\r\n"))
            text = self.run_cli("export", "gb", "--dest", d, "--check")
            self.assertIn("IoU 1.0, mean diff 0", text)
            self.assertEqual(len(text.strip().splitlines()), 1)
            text = self.run_cli("export", "gb", "--dest", d, "--check", "-v")
            self.assertIn("silhouette IoU 1.0", text)
            text = self.run_cli("compare", "gb", str(Path(d) / "gb.png"))
            self.assertEqual(len(text.strip().splitlines()), 1)


class ConsoleIconTests(unittest.TestCase):
    def test_every_system_has_a_console_spec_and_exports_at_the_limits(self):
        from shellstudio import consoles
        sys.path.insert(0, str(ROOT))
        from cartshelf import systems
        from cartshelf.consoles import ICON_OF, SHARED, STAND_IN
        handheld = {s.id for s in systems.SYSTEMS}
        known = handheld | {s.id for s in systems.PC_EMU_SYSTEMS}
        # every handheld system has an icon: a spec, a shared drawing, or a stand-in (another system's) until its own is drawn
        self.assertLessEqual(handheld - set(ICON_OF), set(consoles.CONSOLE_IDS))
        self.assertFalse(set(ICON_OF) & set(consoles.CONSOLE_IDS))    # a system with its own spec needs neither
        self.assertFalse(set(SHARED) & set(STAND_IN))
        self.assertLessEqual(set(consoles.CONSOLE_IDS), known)        # and every icon is a real system
        for name in consoles.CONSOLE_IDS.values():
            self.assertTrue((consoles.SPECS / f"{name}.json").is_file(), name)
        pygame.init()
        with tempfile.TemporaryDirectory() as tmp:
            out = consoles.export_consoles(tmp, only=["gb", "ports"], max_w=200, max_h=120)
            for path, digest in out:
                w, h = pygame.image.load(str(path)).get_size()
                self.assertTrue(w <= 200 and h <= 120 and (w == 200 or h == 120), (path.name, w, h))
                self.assertEqual(len(digest), 64)


if __name__ == "__main__":
    unittest.main()
