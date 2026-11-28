"""Cart colour sliders read back exactly what was set (2026-11-21: the settings self-test found
Hue 175 -> 174, because the colour is saved as #rrggbb); the sliders' own numbers are saved too."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import menus  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.shells import hsv_to_hex  # noqa: E402
from cartshelf.theme import Theme  # noqa: E402


class CartHsvTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "nes").mkdir(parents=True)
        (roms / "nes" / "A.nes").write_bytes(b"x")
        self.app = App(load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True),
                       headless=True)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def sliders(self, **kw):
        page = menus.cart_colour_menu(self.app, **kw)
        return {it.label: it for it in page.items}

    def test_every_hue_reads_back_exactly_for_systems_and_games(self):
        for kw in ({"system_id": "nes"}, {"game": self.app.library["nes"][0]}):
            items = self.sliders(**kw)
            items["Colour"].change("#3355aa")
            for label, values in (("Hue", range(0, 360, 5)), ("Richness", range(0, 101, 5)),
                                  ("Brightness", range(0, 101, 5))):
                for v in values:
                    items[label].change(v)
                    self.assertEqual(items[label].get(), v, (kw, label, v))
            items["Hue"].change(175)
            items["Richness"].change(40)
            items["Brightness"].change(60)
            again = self.sliders(**kw)                  # a fresh page, from the saved theme
            self.assertEqual([again[k].get() for k in ("Hue", "Richness", "Brightness")], [175, 40, 60])
            saved = Theme.load(self.app.cfg.data_dir / "theme.json")
            store = saved.cart_systems if "system_id" in kw else saved.cart_games
            entry = next(iter(store.values()))
            self.assertEqual(entry["colour"], hsv_to_hex(175, 40, 60))   # the colour itself is unchanged
            self.assertEqual(entry["hsv"], [175, 40, 60])

    def test_a_colour_changed_elsewhere_wins_over_old_slider_numbers(self):
        items = self.sliders(system_id="nes")
        items["Hue"].change(175)
        items["Colour"].change("#cc3030")              # a palette colour: the old numbers don't fit it
        self.assertNotEqual(items["Hue"].get(), 175)
        self.assertEqual(items["Hue"].get(), 0)


PLAIN_REPLACE = __import__("re").compile(r"\bos\.replace\(|\b(tmp|part|new)\.replace\([^,()]*\)")   # a rename: one argument


class ReplaceRetryTests(unittest.TestCase):
    """safe_fs.replace (2026-11-21): Windows can refuse to replace a file for a moment ("Access is
    denied" while a scanner holds it); the settings self-test saw theme saves lost that way."""

    def test_a_brief_refusal_is_retried_and_the_file_lands(self):
        from unittest import mock
        from cartshelf import safe_fs
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "a.tmp", Path(tmp) / "a.json"
            src.write_text("new", encoding="utf-8")
            dst.write_text("old", encoding="utf-8")
            real = os.replace
            calls = []

            def flaky(a, b):
                calls.append(1)
                if len(calls) < 3:
                    raise PermissionError(5, "Access is denied")
                return real(a, b)
            with mock.patch("os.replace", flaky), mock.patch("time.sleep"):
                safe_fs.replace(src, dst)
            self.assertEqual(dst.read_text(encoding="utf-8"), "new")
            self.assertEqual(len(calls), 3)

    def test_a_lasting_refusal_still_raises(self):
        from unittest import mock
        from cartshelf import safe_fs
        with mock.patch("os.replace", side_effect=PermissionError(5, "denied")), mock.patch("time.sleep"):
            with self.assertRaises(PermissionError):
                safe_fs.replace("a", "b")

    def test_theme_config_and_state_saves_use_it(self):
        root = Path(__file__).resolve().parent.parent / "cartshelf"
        for name in ("theme.py", "config.py", "state.py"):
            code = (root / name).read_text(encoding="utf-8")
            self.assertIn("safe_fs.replace(", code, name)
            self.assertNotIn("os.replace(", code, name)

    def test_every_atomic_save_in_the_app_uses_it(self):
        """Manager, 2026-11-22: desk.json, the library cache, accounts.json and every other save too; and the
        PC tools that ship with it (Scrape Helper, ROM Tools)."""
        project = Path(__file__).resolve().parent.parent
        bad = []
        for root in (project / "cartshelf", project / "scrapehelper", project / "romtools"):
            for py in root.rglob("*.py"):
                rel = py.relative_to(project).as_posix()
                if rel == "cartshelf/safe_fs.py":
                    continue
                bad += [f"{rel}:{n}: {line.strip()}"
                        for n, line in enumerate(py.read_text(encoding="utf-8").splitlines(), 1)
                        if PLAIN_REPLACE.search(line)]
        self.assertEqual(bad, [])

    def test_the_scan_catches_a_plain_replace(self):
        """2026-11-22: the first version of the scan never matched anything (a stray backspace in its
        pattern), so prove it bites."""
        for line in ("os.replace(tmp, path)", "    tmp.replace(out)", "part.replace(dst)  # x"):
            self.assertIsNotNone(PLAIN_REPLACE.search(line), line)
        for line in ("safe_fs.replace(tmp, path)", "name.replace('a', 'b')", "part = part.replace(token, value)"):
            self.assertIsNone(PLAIN_REPLACE.search(line), line)


if __name__ == "__main__":
    unittest.main()
