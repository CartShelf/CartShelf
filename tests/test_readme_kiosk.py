"""README, "Stuck in kiosk mode?" (owner, 2026-11-24): its buttons, keys, menu rows and places are the program's, so the words can't go stale."""
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from cartshelf import inputs, kiosk as K, menus, profiles  # noqa: E402

README = ROOT / "README.md"


def section() -> str:
    text = README.read_text(encoding="utf-8")
    return re.search(r"^## Stuck in kiosk mode\?\n(.*?)^## ", text, re.S | re.M)[1]


def row(first: str) -> list:
    """The cells of the table row that starts with `first`."""
    line = next(ln for ln in section().splitlines() if ln.startswith(f"| {first} |"))
    return [c.strip() for c in line.strip("|").split("|")]


def bold(cell: str) -> list:
    return re.findall(r"\*\*(.+?)\*\*", cell)


def keys(words: str) -> list:
    return [pygame.key.key_code(w.strip().lower()) for w in words.split("+")]


@unittest.skipUnless(README.is_file(), "no README here")
class ReadmeKiosk(unittest.TestCase):
    def setUp(self):
        pygame.init()
        pygame.display.set_mode((8, 8))              # pygame.key.key_code asks SDL

    def test_the_controller(self):
        cells = row("A controller")
        self.assertEqual(bold(cells[1]), [K.combo_text(K.DEFAULT_COMBO)])
        self.assertEqual(bold(cells[2]), [K.BUTTON_NAMES["start"]])

    def test_the_keyboard(self):
        cells = row("A keyboard")
        self.assertEqual([inputs.KEYMAP[k] for k in keys(bold(cells[1])[0])], list(K.DEFAULT_COMBO))
        starts = [keys(w)[0] for w in bold(cells[2])]
        self.assertEqual(set(starts), {k for k, a in inputs.KEYMAP.items() if a == "start"})

    def test_they_really_unlock(self):
        held = {inputs.KEYMAP[k] for k in keys(bold(row("A keyboard")[1])[0])}
        k = K.Kiosk(True)
        self.assertFalse(k.on_start(lambda a: a in held | {"a"}))            # "a fourth button held with them doesn't unlock"
        self.assertTrue(k.on_start(lambda a: a in held))

    @unittest.skip("needs the Android files, not in this repository")
    def test_the_phone(self):
        from cartshelf.android import kiosk_corners
        cells = row("A phone's touch screen")
        self.assertIn(bold(cells[1])[0], kiosk_corners.UNLOCK)
        self.assertIn(f"{kiosk_corners.HOLD:g} seconds", cells[1])

    def test_the_places(self):
        self.assertIn(r"`%APPDATA%\CartShelf\config.json`", row("Windows")[1])
        self.assertEqual(profiles.PC.data_dir, profiles._appdata() / "CartShelf")
        with mock.patch.dict(os.environ, {"APPDATA": "C:/A"}):
            self.assertEqual(profiles._appdata(), Path("C:/A"))
        self.assertIn(f"`{profiles.RG34XX_SP.data_dir.as_posix()}/config.json`", row("RG SP")[1])
        base, name = profiles.ANDROID.data_dir.parent.as_posix(), profiles.ANDROID.data_dir.name
        self.assertIn(f"`{name}/config.json`", row("Android")[1])
        self.assertIn(f"`{base}`", row("Android")[1])
        self.assertEqual(row("From the source code")[1], f"`{profiles.DESKTOP_DEV.data_dir.name}/config.json`")

    def test_the_rows_and_the_setting(self):
        """The way through the menu, and "kiosk": false in config.json."""
        from cartshelf.app import App
        from cartshelf.config import load_config
        paths = [b.split(" > ") for b in bold(section()) if b.startswith("System >")]
        handheld_path = next(p for p in paths if "Security" in p)              # the RG SP: under Security (2026-12-08)
        pc_path = next(p for p in paths if "Security" not in p)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        for prof in ("rg34xx-sp", "pc"):
            with self.subTest(prof), tempfile.TemporaryDirectory() as tmp:
                roms = Path(tmp) / "roms"
                (roms / "gba").mkdir(parents=True)
                (roms / "gba" / "A.gba").write_bytes(b"x")

                def make():
                    with mock.patch("cartshelf.pc.sources", return_value=[]), mock.patch("cartshelf.pc.installed_launchers", lambda: set()):
                        return App(load_config(str(roms), str(Path(tmp) / "data"), dry_run=True, windowed=True, profile=prof), headless=True)
                app = make()
                app.save_kiosk(K.Kiosk(True))
                file = Path(tmp) / "data" / "config.json"
                text = file.read_text(encoding="utf-8")
                self.assertTrue(make().kiosk.locked)
                self.assertIn('"kiosk": true', text)                          # what the README says to look for
                self.assertIn('change `"kiosk": true` to `"kiosk": false`', section())
                file.write_text(text.replace('"kiosk": true', '"kiosk": false'), encoding="utf-8")
                app = make()
                self.assertFalse(app.kiosk.enabled)
                app.kiosk.set_enabled(True)
                app.kiosk.unlocked = True
                app.open_menu()
                menu = app.menu
                for name in (handheld_path if prof == "rg34xx-sp" else pc_path):
                    menu = next(i for i in menu.items if i.label == name).action()
                self.assertIn("Kiosk mode", [i.label for i in menu.items])

    def test_the_keyboard_table_it_points_to(self):
        text = README.read_text(encoding="utf-8")
        self.assertIn("## Try it on a PC", text)
        table = {m[1]: m[2] for m in re.finditer(r"^\| ([^|]+) \| ([^|]+) \|$", text, re.M)}
        for name, button in (("V", "Y"), ("1 / 2", "L2 / R2"), ("Tab / M", "START")):
            self.assertTrue(table[name].startswith(button), name)


if __name__ == "__main__":
    unittest.main()
