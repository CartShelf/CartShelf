"""X and Y on the pad whose keys are the other way round (xy_keys.py): shown as printed, everything saved stays as it was."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import game_pages as gp, shortcuts, xy_keys  # noqa: E402
from cartshelf.ingame import geom, menu as menu_mod, pad  # noqa: E402

NAME = "Anbernic RG35XX-SP Controller"
PRINTED_X, PRINTED_Y = 306, 307
ENTRY = ('<inputConfig type="joystick" deviceName="{}" deviceGUID="1">\n<input name="x" type="button" id="{}" value="1" />\n'
         '<input name="y" type="button" id="{}" value="1" />\n</inputConfig>\n')
OTHER = ENTRY.format("Anbernic RG34XX-SP Controller", 6, 5)


def on(pad_name, knulli=True):
    return mock.patch.dict(xy_keys._known, {"pad": pad_name, "knulli": knulli}, clear=True)


def ctl_menu(**ctl):
    return menu_mod.Menu(menu_mod.rows("retroarch"), tab=geom.TAB_CTL,
                         ctl={"own": False, "map": {}, "scope": "game", "key": "k", "system": "gba", **ctl})


class Known(unittest.TestCase):
    def read(self, devices, *es):
        with tempfile.TemporaryDirectory() as tmp:
            paths = [Path(tmp) / f"f{i}" for i in range(len(es) + 1)]
            for p, words in zip(paths, (devices, *es)):
                p.write_text(words)
            with mock.patch.multiple(xy_keys, DEVICES=str(paths[0]), ES_FILES=[str(p) for p in paths[1:]]), \
                    mock.patch.dict(xy_keys._known, clear=True):
                return xy_keys.turned(), xy_keys.knulli_turned()

    def test_only_that_pad(self):
        wrong = OTHER + ENTRY.format(NAME, 6, 5)
        self.assertEqual(self.read(f'N: Name="{NAME}"\n', wrong), (True, True))
        self.assertEqual(self.read('N: Name="Anbernic RG34XX-SP Controller"\n', wrong), (False, False))

    def test_an_entry_put_right(self):
        wrong, right = ENTRY.format(NAME, 6, 5), ENTRY.format(NAME, 5, 6)
        self.assertEqual(self.read(f'N: Name="{NAME}"\n', right, wrong), (True, False))        # the user's file first
        self.assertEqual(self.read(f'N: Name="{NAME}"\n', OTHER, wrong), (True, True))         # no entry there: the system's

    def test_no_files(self):
        with mock.patch.multiple(xy_keys, DEVICES="/none", ES_FILES=("/none",)), mock.patch.dict(xy_keys._known, clear=True):
            self.assertEqual((xy_keys.turned(), xy_keys.knulli_turned()), (False, False))


class Controls(unittest.TestCase):
    def test_the_pressed_button_is_the_one_shown(self):
        for name, code, saved in ((NAME, PRINTED_X, "Y"), ("", 307, "X")):
            with self.subTest(pad=name), on(name):
                m = ctl_menu()
                m.key(pad.A)
                m.key(code)                                        # A acts as the button printed X
                self.assertEqual(m.ctl["map"], {"A": saved})       # (by its key, as before)
                self.assertEqual(m.view()["ctl"]["map"], {"A": "X"})

    def test_the_cursor_goes_down_the_drawing(self):
        with on(NAME):
            m = ctl_menu(map={"Y": "A"})                           # the key 306: printed X
            m.csel, seen = "R1", []
            for _ in range(5):
                m.key(pad.DOWN)
                seen.append(m.view()["ctl"]["sel"])
            self.assertEqual(seen, ["R2", "X", "Y", "A", "B"])
            self.assertEqual(m.view()["ctl"]["help"], "none_X")

    def test_hold_rows(self):
        with on(NAME):
            v = ctl_menu(holds={"aim": "X", "other": "L2"}, hold_rows=[["aim", "Aim", "aim with", ""]]).view()["ctl"]
        self.assertEqual(v["holds"], {"aim": "Y", "other": "L2"})


class Shortcuts(unittest.TestCase):
    ROWS = [{"key": "save", "label": "Save state", "btns": ("y",), "changed": False}]

    def shown(self, ds=False):
        m = ctl_menu()
        m.sc = {"scope": "game", "short": "GBA", "rows": self.ROWS, "sel": 0, "top": 0, "capture": None, "note": "", "ds": ds}
        return next(r["btns"] for r in m.sc_view()["rows"] if r["key"] == "save")

    def test_in_the_game(self):
        for name, knulli, plain, ds in (("", False, "y", "y"), (NAME, True, "x", "x"), (NAME, False, "y", "x")):
            with self.subTest(pad=name, knulli=knulli), on(name, knulli):
                self.assertEqual((self.shown()[0], self.shown(True)[0]), (plain, ds))

    def test_the_controls_page_on_the_shelf(self):
        ctx = SimpleNamespace(game=None, system=SimpleNamespace(id="gba", name="GBA"), app=SimpleNamespace(notify=None), scope="system")
        pages = []
        for name in ("", NAME):
            ctl = {"own": False, "map": {"A": "Y"}, "scope": "system"}
            with on(name), mock.patch.multiple(gp, _ctl_data=lambda c, ctl=ctl: ctl, _change_for=lambda *a: [],
                                               _ctl_save=lambda *a: None, _mark=lambda page, c: page):
                rows = {it.label: it for it in gp.controls_page(ctx).items}
                rows["X"].set("L1")
                shown = dict(rows["A"].options)[rows["A"].get()]
                pages.append(([*rows], [w for _, w in rows["A"].options], shown, ctl["map"]))
        self.assertEqual(pages[0][:2], pages[1][:2])                       # the same page, in the same order
        self.assertEqual((pages[0][2:], pages[1][2:]), (("Y", {"A": "Y", "X": "L1"}), ("X", {"A": "Y", "Y": "L1"})))

    def test_on_the_shelf(self):
        ctx = SimpleNamespace(system=SimpleNamespace(id="gba"), game=None)
        with mock.patch.object(gp, "is_ds", lambda c: False), on(NAME):
            self.assertEqual(gp._combo_words(ctx, dict(shortcuts.DEFAULTS), "save"), ("MENU + X", ""))
            self.assertEqual(gp._combo_words(ctx, dict(shortcuts.DEFAULTS, save_state="l2"), "save"), ("MENU + L2", "MENU + X"))
        with mock.patch.object(gp, "is_ds", lambda c: False), on(""):
            self.assertEqual(gp._combo_words(ctx, dict(shortcuts.DEFAULTS), "save"), ("MENU + Y", ""))

    def test_the_line_about_saving(self):
        with on(NAME):
            self.assertEqual(xy_keys.words("While playing: MENU + Y."), "While playing: MENU + X.")
            self.assertEqual(xy_keys.words("MENU + X / MENU + Y"), "MENU + Y / MENU + X")


if __name__ == "__main__":
    unittest.main()
