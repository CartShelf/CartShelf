"""Display & Sound > Text size (PC, owner's pick b, 2026-11-25): the letters of every page from 80 to 120 %; printed labels,
badges and a cart's or console's own letters never change. The handheld (owner 2026-12-18): Look > Text size, four steps."""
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


class TextSizeTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        from cartshelf import art
        art._fonts.clear()                                      # fonts made before an earlier pygame.quit() don't work any more
        art.set_text_scale(100)
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        for t in ("Amber Gate", "Brook Lantern", "Cedar Path"):
            (roms / "gba" / f"{t}.gba").write_bytes(b"x")
        self.roms, self.data = roms, Path(self.tmp.name) / "data"

    def tearDown(self):
        from cartshelf import art, menu_look
        from cartshelf.ingame import look
        art.set_text_scale(100)
        menu_look.clear()                                       # (pieces drawn at another size must not reach the next module)
        look._HOLD_LAYOUT.clear()
        pygame.quit()
        self.tmp.cleanup()

    def _app(self, profile=None, text_size=None):
        from cartshelf.app import App
        from cartshelf.config import load_config
        if text_size is not None:
            self.data.mkdir(parents=True, exist_ok=True)
            (self.data / "config.json").write_text(json.dumps({"text_size": text_size}), encoding="utf-8")
        env = {"CARTSHELF_PROFILE": profile} if profile else {}
        with mock.patch.dict(os.environ, env):
            cfg = load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile=profile)
        cfg.animations = False
        return App(cfg, headless=True)

    def test_font_follows_the_size_printed_letters_dont(self):
        from cartshelf import art
        art.set_text_scale(100)
        plain = art.font(20).get_height()
        art.set_text_scale(120)
        self.assertGreater(art.font(20).get_height(), plain)
        self.assertEqual(art.font(20, True).get_height(), plain)
        self.assertGreater(art.text(20, "Menu", (255, 255, 255)).get_height(), art.text(20, "Menu", (255, 255, 255), printed=True).get_height())
        art.set_text_scale(80)
        self.assertLess(art.font(20).get_height(), plain)

    def test_printed_labels_are_the_same_at_every_size(self):
        from cartshelf import art
        def pixels(pct):
            art.set_text_scale(pct)
            return [pygame.image.tobytes(f("Brook Lantern", "GBA", 200, 160, 0.3), "RGB")
                    for f in (art.generated_label, art.disc_label)] + [repr(art.fit_text("Brook Lantern", 120, 40))]
        self.assertEqual(pixels(100), pixels(120))
        self.assertEqual(pixels(100), pixels(80))

    def test_pc_has_the_slider_and_keeps_its_choice(self):
        from cartshelf import art
        from cartshelf.menus import display_sound
        app = self._app("pc", text_size=110)
        self.assertEqual(art.TEXT_SCALE[0], 1.1)
        row = next(i for i in display_sound(app).items if i.label == "Text size")
        self.assertEqual((row.kind, row.lo, row.hi, row.step), ("slider", 80, 140, 10))
        app.set_text_size(160)                                  # never past the ends
        self.assertEqual((app.cfg.text_size, art.TEXT_SCALE[0]), (140, 1.4))
        saved = json.loads((self.data / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["text_size"], 140)
        app.render()                                            # draws at the new size without errors
        ev = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_0, mod=pygame.KMOD_LCTRL, unicode="0", scancode=0)
        with mock.patch.object(app, "_wait", return_value=[ev]), mock.patch.object(app, "present"):
            app.step()
        self.assertEqual((app.cfg.text_size, art.TEXT_SCALE[0]), (100, 1.0))   # Ctrl + 0

    def test_handheld_has_four_steps_on_look(self):
        """Owner 2026-12-18 ("like phones have"): Look > Text size, Small 90 / Medium 100 / Large 110 / Largest 120;
        not on Display & Sound (that is the PC's slider)."""
        from cartshelf import art
        from cartshelf.menus import display_sound, look
        app = self._app(None, text_size=120)
        self.assertEqual(art.TEXT_SCALE[0], 1.2)
        self.assertNotIn("Text size", [i.label for i in display_sound(app).items])
        page = look(app)
        page.load()                                             # (values are read when a page opens)
        self.assertLessEqual(len(page.items), 7)                # nothing scrolls (layout A)
        row = next(i for i in page.items if i.label == "Text size")
        self.assertEqual(row.kind, "choice")
        self.assertEqual(row.options, [(90, "Small"), (100, "Medium"), (110, "Large"), (120, "Largest")])
        self.assertEqual(row.value, 120)
        row.cycle(1)                                            # wraps to Small
        self.assertEqual((app.cfg.text_size, art.TEXT_SCALE[0]), (90, 0.9))
        saved = json.loads((self.data / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["text_size"], 90)
        app.render()

    def test_handheld_snaps_a_stray_value_onto_a_step(self):
        from cartshelf import art
        from cartshelf.menus import handheld_text_size
        self.assertEqual([handheld_text_size(v) for v in (None, 0, 80, 95, 100, 104, 115, 140, "x")],
                         [100, 100, 90, 90, 100, 100, 110, 120, 100])
        self._app(None, text_size=140)                          # the PC's 140 % copied over: Largest
        self.assertEqual(art.TEXT_SCALE[0], 1.2)

    @staticmethod
    def _key_size(r, c, hints):
        """The letters' size on the keys of a bottom hint row (what hint_keys.key is given)."""
        from cartshelf import hint_keys
        got = []
        real = hint_keys.key
        with mock.patch.object(hint_keys, "key", side_effect=lambda *a, **kw: got.append(a[4]) or real(*a, **kw)):
            r._hints(c, hints, record=False)
        return min(got)

    def test_hint_row_never_reaches_the_clock_or_battery(self):
        """Owner's pick A (2026-12-18): at Large / Largest the bottom hints grow only as far as their line has room; at
        Medium the row is exactly as before."""
        from cartshelf import art, ui
        app = self._app(None)
        r = app.renderer
        c = pygame.Surface((r.w, r.h))
        with mock.patch.object(r, "battery", return_value=59):
            art.set_text_scale(100)
            medium_size = self._key_size(r, c, ui.SHELF_HINTS)
            for pct in (110, 120):
                art.set_text_scale(pct)
                left, right = r._status_edges()
                for hints in (ui.SHELF_HINTS, ui.HOME_HINTS, ui.HOME_COLOUR_HINTS):
                    boxes = [b for b, _ in r._hints(c, hints, record=False)]
                    with self.subTest(pct=pct, n=len(hints)):
                        self.assertGreaterEqual(boxes[0].x, left)
                        self.assertLessEqual(boxes[-1].right, right)
                self.assertGreaterEqual(self._key_size(r, c, ui.SHELF_HINTS), medium_size)   # never smaller than Medium (720)

    def test_640_shelf_hints_never_smaller_than_medium(self):
        """SP 5 (2026-12-18): at Largest on 640 the shelf's hints went tiny beside a Largest clock; now the hints keep Medium's
        size first and the clock / battery grow only with what is left. Long help gets a third line; the bottom-right status
        keeps its room from a screen's hints."""
        from cartshelf import art, menu_look, ui
        with mock.patch.dict(os.environ, {"CARTSHELF_SCREEN": "640x480"}):
            app = self._app("rg34xx-sp")
        r = app.renderer
        c = pygame.Surface((r.w, r.h))
        with mock.patch.object(r, "battery", return_value=59):
            art.set_text_scale(100)
            r._fm = {}
            medium = self._key_size(r, c, ui.SHELF_HINTS)
            art.set_text_scale(120)
            r._fm = {}
            big = self._key_size(r, c, ui.SHELF_HINTS)
            r._fm = None
        self.assertEqual(r.w, 640)
        self.assertGreaterEqual(big, medium)
        lines, pitch = menu_look._help_lines(c, "word " * 60)
        self.assertEqual(len(lines), 3)                                 # Largest: three lines before the "..."
        art.set_text_scale(100)
        self.assertEqual(len(menu_look._help_lines(c, "word " * 60)[0]), 2)   # Medium: as before

    def test_in_game_kits_know_the_text_size(self):
        from cartshelf import art
        from cartshelf.ingame import kit
        art.set_text_scale(100)
        self.assertEqual(kit.text_look(), "")                   # kits drawn before stay good at Medium
        ach = {"source": "port", "items": [{"id": "1", "title": "A"}]}
        plain = kit.ach_hash(ach)
        self.assertEqual(kit.ach_hash({**ach, "text": 100}), plain)
        self.assertNotEqual(kit.ach_hash({**ach, "text": 120}), plain)
        art.set_text_scale(120)
        self.assertEqual(kit.text_look(), "-t120")
        kit.prepare(self.data, "Amber Gate", "", {})
        game = json.loads((kit.folder(self.data) / kit.GAME).read_text(encoding="utf-8"))
        self.assertEqual(game["text"], 120)                     # the drawing children read it (draw.py, the achievements kit)
        pieces, meta = kit.load_kit(kit.folder(self.data) / kit.BASE)
        self.assertTrue(meta.get("look", "").endswith("-t120"))
        kit.use_text(None)
        self.assertEqual(art.TEXT_SCALE[0], 1.0)

    def test_buttons_follow_the_text_size_and_never_touch(self):
        """Owner 2026-12-18: the button chips and hint keys grow with the Text size; ringed chips never collide."""
        from cartshelf import art, hint_keys, menu_look
        from cartshelf.ingame import controls, geom, look
        canvas = pygame.Surface((400, 40), pygame.SRCALPHA)
        widths = {}
        for pct in (100, 120):
            art.set_text_scale(pct)
            menu_look.clear()
            widths[pct] = hint_keys.key(canvas, 0, 20, "SELECT", 13, (0, 0, 0), (255, 255, 255), 20, 12, 20)
        self.assertGreater(widths[120], widths[100])
        self.assertEqual(hint_keys.fit_k(lambda k: 999, 100), 1.0)        # no room: Medium's size, never smaller
        self.assertEqual(hint_keys.fit_k(lambda k: 10, 100), 1.2)         # room: the full Largest
        for pct in (90, 100, 110, 120):                                    # (Medium too: Galaxy + SELECT covered its words)
            art.set_text_scale(pct)
            menu_look.clear()
            look._HOLD_LAYOUT.clear()
            dev, at, anchors = look.ctl_device()                          # the pad picture: every chip ringed, none overlap
            rects = []
            for n, (x, y, side) in anchors.items():
                p = look.ctl_chip(max(("SELECT", "START", "D-pad", n), key=len), "rs")
                rects.append(pygame.Rect(x if side == "l" else x - p.get_width(), y - p.get_height() // 2, *p.get_size()))
            for i, a in enumerate(rects):
                for b in rects[i + 1:]:
                    if a.colliderect(b):
                        self.fail(f"{pct}%: chips at {a} and {b} overlap")
            from cartshelf.ingame import kit
            widest = max(look.ctl_chip(label, "rs").get_width() for label in kit.ctl_labels())
            for game, rows in controls.HOLD_ROWS.items():                  # the hold rows: name | hold [chip] words, all in the row
                chip_x, words_x, size, with_hold, two = look.hold_layout(game)
                name = max(art.font(menu_look.Px(20)).size(r[1])[0] for r in rows) + menu_look.Px(20)
                hold = art.text(size, "hold", (0, 0, 0), True).get_width() + 6 if with_hold else 0
                self.assertGreaterEqual(chip_x - hold, name, f"{game} {pct}%")
                self.assertGreaterEqual(words_x, chip_x + widest, f"{game} {pct}%")
                for _, _, verb, pointer in rows:
                    self.assertLessEqual(words_x + look._words_w(verb, pointer, size, two), 430 - 48, f"{game} {pct}%")
                self.assertGreaterEqual(size, round(13 * min(1, pct / 100)), f"{game} {pct}%")   # never smaller than its size's words


    def test_hold_page_at_largest_in_the_watcher_needs_no_pygame(self):
        """SP 4 2026-12-19: the watcher (python3 -S, no pygame) crashed on the Hold buttons page: geom imported look. The kit's
        meta carries the Text size's chip place; the watcher's frame matches pygame's at Largest, in a process without pygame."""
        import subprocess
        from cartshelf import art, menu_look
        from cartshelf.ingame import draw, kit
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_ingame_controls as tc
        import test_ingame_watcher as tw
        pygame.display.set_mode((1, 1))
        art.set_text_scale(120)
        menu_look.clear()
        W, H, S = tw.W, tw.H, tw.STRIDE
        kit.prepare(self.data, "Crowd Game", "", {"key": "ports:c", "controls": tc.port_menu().ctl})
        hold_x = json.loads((kit.folder(self.data) / kit.GAME).read_text())["controls"]["hold_x"]
        ctl = kit.load_kit(kit.folder(self.data) / kit.CTL_KIT)
        pieces, meta = kit.load_kit(kit.folder(self.data) / kit.BASE)
        gkit = kit.load(kit.folder(self.data) / kit.GAME_KIT)
        ctl = ({**ctl[0], **{k: v for k, v in gkit.items() if k.startswith("ctl_")}}, ctl[1])      # (as watcher.ctl_pieces)
        self.assertIn("galaxy", ctl[1].get("hold_x", {}))
        page = bytes([200, 150, 100, 0]) * (W * H)
        info = {"stride": S, "xres": W, "yres": H}
        for game, menu in (("port", lambda: tc.port_menu(hold_x=hold_x)), ("galaxy", tc.galaxy_menu)):
            m = menu()
            m.csel = "hold:" + m.ctl["hold_rows"][-1][0]
            view = {**m.view(), "title": "Crowd Game"}
            ours = kit.compose(kit.frame_base(page, info, pieces, gkit.get("header")), S, view, "retroarch", pieces, meta, ctl=ctl)
            theirs = draw.bgrx(draw.compose(draw._surface_from(page, W, H, S), view))
            diff = sum(1 for i in range(0, len(ours), 4) if abs(ours[i] - theirs[i]) + abs(ours[i + 1] - theirs[i + 1])
                       + abs(ours[i + 2] - theirs[i + 2]) > 24)
            self.assertLess(diff, W * H // 300, game)
            view_file = Path(self.tmp.name) / f"view-{game}.json"
            view_file.write_text(json.dumps(view))
            code = ("import sys, json; sys.modules['pygame'] = None; sys.path.insert(0, sys.argv[1])\n"
                    "from cartshelf.ingame import kit\n"
                    "from pathlib import Path\n"
                    "d = kit.folder(Path(sys.argv[2])); ctl = kit.load_kit(d / kit.CTL_KIT); p, m = kit.load_kit(d / kit.BASE)\n"
                    "g = kit.load(d / kit.GAME_KIT); W, H, S = int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6])\n"
                    "info = {'stride': S, 'xres': W, 'yres': H}\n"
                    "buf = kit.compose(kit.frame_base(bytes(4 * W * H), info, p, g.get('header')), S, json.loads(Path(sys.argv[3]).read_text()),"
                    " 'retroarch', p, m, ctl=ctl)\n"
                    "assert 'cartshelf.ingame.look' not in sys.modules; print(len(buf))\n")
            run = subprocess.run([sys.executable, "-c", code, str(Path(__file__).resolve().parent.parent), str(self.data),
                                  str(view_file), str(W), str(H), str(S)], capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr[-1500:])


if __name__ == "__main__":
    unittest.main()
