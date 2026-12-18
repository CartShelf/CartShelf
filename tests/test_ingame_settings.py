"""The in-game menu's Settings and Shortcuts tabs (owner 2026-12-18: the This game panel's tabs in the game too): their keys, what
they write to knulli.conf, the set kit CartShelf draws before the game, and the watcher's pasted pages against the pygame ones."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cartshelf import emu_rows, shortcuts  # noqa: E402
from cartshelf.ingame import geom, kit, menu as menu_mod, pad  # noqa: E402


class Conf(dict):
    def get(self, key, default=""):
        return dict.get(self, key, default)

    def set(self, key, value):
        if value in (None, ""):
            self.pop(key, None)
        else:
            self[key] = value
        return True


SETTINGS = {"sid": "psx", "short": "PS1", "file": "FF7.cue", "ra": True,
            "rows": emu_rows.spec(Conf(), {"psx": [("libretro", "pcsx_rearmed")]}, "psx", "FF7.cue"),
            "sys_rows": emu_rows.spec(Conf(), {"psx": [("libretro", "pcsx_rearmed")]}, "psx", "")}


def set_menu(conf=None, scope="game"):
    m = menu_mod.Menu(menu_mod.rows("retroarch"), tab=geom.TAB_SET)
    m.tabs = menu_mod.BASE_TABS + (geom.TAB_SET, geom.TAB_SC)
    file = "FF7.cue" if scope == "game" else ""
    m.sets = {"scope": scope, "short": "PS1", "sel": 0, "top": 0,
              "rows": emu_rows.values(SETTINGS["rows"], conf or Conf(), "psx", "PS1", file)}
    return m


def sc_menu(conf=None):
    from types import SimpleNamespace
    m = menu_mod.Menu(menu_mod.rows("retroarch"), tab=geom.TAB_SC)
    m.tabs = menu_mod.BASE_TABS + (geom.TAB_SET, geom.TAB_SC)
    g = SimpleNamespace(system=SimpleNamespace(id="psx"), path=SimpleNamespace(name="FF7.cue"))
    b = shortcuts.effective(conf or Conf(), "game", g, "psx")
    m.sc = {"scope": "game", "short": "PS1", "sel": 0, "top": 0, "capture": None, "note": "",
            "rows": [{"key": k, "label": label, "btns": shortcuts.row_buttons(b, k), "changed": shortcuts.changed(b, k)}
                     for k, label, _ in shortcuts.ROWS]}
    return m


class Keys(unittest.TestCase):
    def test_tabs_walk_through_settings_and_shortcuts(self):
        m = set_menu()
        m.tab = geom.TAB_CTL
        self.assertEqual(m.key(pad.R1), ("tab", geom.TAB_SET))
        self.assertEqual(m.key(pad.R1), ("tab", geom.TAB_SC))
        self.assertEqual(m.key(pad.R1), ("tab", geom.TAB_MENU))
        plain = menu_mod.Menu(menu_mod.rows("retroarch"), tab=geom.TAB_CTL)       # a port: the three tabs as before
        self.assertEqual(plain.key(pad.R1), ("tab", geom.TAB_MENU))

    def test_change_for_and_a_value(self):
        m = set_menu()
        self.assertEqual(m.key(pad.RIGHT), ("set_scope", "system"))
        m.key(pad.DOWN)                                                            # Aspect ratio
        self.assertEqual(m.key(pad.RIGHT), ("conf", 'psx["FF7.cue"].ratio', "auto"))
        self.assertEqual(m.view()["set"]["rows"][1]["words"], "Auto")
        self.assertTrue(m.view()["set"]["rows"][1]["dot"])
        self.assertEqual(m.key(pad.LEFT), ("conf", 'psx["FF7.cue"].ratio', ""))     # back to the system's
        self.assertEqual(m.view()["set"]["rows"][1]["words"], "PS1: Default")

    def test_scrolls(self):
        m = set_menu()
        for _ in range(len(m.sets["rows"])):
            m.key(pad.DOWN)
        self.assertEqual(m.sets["sel"], len(m.sets["rows"]))
        self.assertEqual(m.sets["top"], m.sets["sel"] - geom.SET_ROWS + 1)
        m.key(pad.DOWN)
        self.assertEqual((m.sets["sel"], m.sets["top"]), (0, 0))

    def test_shortcut_needs_menu_held_never_menu(self):
        m = sc_menu()
        m.key(pad.DOWN)                                                            # Save state
        self.assertIsNone(m.key(pad.A))
        self.assertEqual(m.sc["capture"], "save")
        self.assertEqual(m.view()["sc"]["help"], "sc_wait")
        self.assertIsNone(m.key(pad.L2))                                           # MENU not held: nothing
        self.assertIsNone(m.key(pad.MENU, held=True))                              # MENU itself is never the button
        self.assertEqual(m.key(pad.L2, held=True), ("sc_assign", "save", "l2"))
        self.assertIsNone(m.sc["capture"])

    def test_b_alone_gives_up_and_slot_takes_a_pair(self):
        m = sc_menu()
        m.key(pad.DOWN)
        m.key(pad.A)
        self.assertIsNone(m.key(pad.B))
        self.assertIsNone(m.sc["capture"])
        m.key(pad.DOWN)
        m.key(pad.DOWN)                                                            # Change slot
        m.key(pad.A)
        self.assertIsNone(m.key(pad.A, held=True))                                 # not a pair
        self.assertEqual(m.view()["sc"]["help"], "sc_pair")
        self.assertEqual(m.key(pad.L1, held=True), ("sc_assign", "slot", ("pageup", "pagedown")))

    def test_reset_row(self):
        m = sc_menu()
        for _ in range(len(shortcuts.ROWS) + 1):
            m.key(pad.DOWN)
        self.assertEqual(m.view()["sc"]["help"], "sc_reset")
        self.assertEqual(m.key(pad.A), ("sc_reset",))


class Watcher(unittest.TestCase):
    def setUp(self):
        from cartshelf.ingame import watcher
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.conf = self.tmp / "knulli.conf"
        self.conf.write_text("# Knulli\npsx.ratio=4/3\n")
        self.w = watcher.Watcher(self.tmp, pad=object(), conf_path=str(self.conf))

    def test_tabs_and_writes(self):
        m = menu_mod.Menu(menu_mod.rows("retroarch"))
        self.w.more_tabs(m, {"settings": SETTINGS, "set_kit": "set-x.kit"}, "retroarch", {})
        self.assertEqual(m.tabs, menu_mod.BASE_TABS + (geom.TAB_SET, geom.TAB_SC))
        m.tab = geom.TAB_SET
        self.w.fill_sets(m)
        self.assertEqual(m.sets["rows"][0]["inherit"], "PS1: 4:3")
        m.key(pad.DOWN)
        self.w.sets_changed(m, m.key(pad.RIGHT))
        self.assertIn('psx["FF7.cue"].ratio=auto', self.conf.read_text())
        self.w.sets_changed(m, m.key(pad.UP) or m.key(pad.RIGHT))                 # Change for: every PS1 game
        self.assertEqual(m.sets["scope"], "system")
        self.assertEqual(m.sets["rows"][0]["value"], "4/3")
        m.tab = geom.TAB_SC
        self.w.fill_sets(m)
        m.key(pad.DOWN)
        m.key(pad.A)
        self.w.sets_changed(m, m.key(pad.L2, held=True))
        self.assertIn('psx["FF7.cue"].hotkey_y=l2', self.conf.read_text())
        self.assertEqual(m.sc["rows"][0]["btns"], ("l2",))
        self.assertTrue(m.sc["rows"][0]["changed"])

    def test_ports_and_other_emulators(self):
        m = menu_mod.Menu(menu_mod.rows("other"))
        self.w.more_tabs(m, {}, "port", {})
        self.assertEqual(m.tabs, menu_mod.BASE_TABS)
        self.w.more_tabs(m, {"settings": {**SETTINGS, "ra": False}, "set_kit": "s.kit"}, "other", {})
        self.assertEqual(m.tabs, menu_mod.BASE_TABS + (geom.TAB_SET,))          # DraStic / PPSSPP: no Shortcuts


class Pages(unittest.TestCase):
    def setUp(self):
        import pygame
        pygame.init()
        pygame.display.set_mode((1, 1))
        from cartshelf import art, menu_look
        art.reset_fonts()
        menu_look.clear()
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.data, True)

    def test_prepare_writes_the_set_kit_once(self):
        kit.prepare(self.data, "Final Fantasy VII", "", {"key": "psx:FF7.cue", "settings": SETTINGS})
        info = json.loads((kit.folder(self.data) / kit.GAME).read_text())
        name = info["set_kit"]
        path = kit.folder(self.data) / name
        self.assertTrue(path.exists())
        self.assertLess(path.stat().st_size, 1_500_000)
        before = path.stat().st_mtime_ns
        kit.prepare(self.data, "Final Fantasy VII", "", {"key": "psx:FF7.cue", "settings": SETTINGS})
        self.assertEqual(path.stat().st_mtime_ns, before)                         # drawn once per system's rows

    def test_pages_against_pygame(self):
        import test_ingame_watcher as tw
        from cartshelf.ingame import draw
        W, H, S = tw.W, tw.H, tw.STRIDE
        kit.prepare(self.data, "Final Fantasy VII", "", {"key": "psx:FF7.cue", "settings": SETTINGS})
        pieces, meta = kit.load_kit(kit.folder(self.data) / kit.BASE)
        gkit = kit.load(kit.folder(self.data) / kit.GAME_KIT)
        sets = kit.load_kit(kit.folder(self.data) / kit.game_info(self.data)["set_kit"])
        self.assertTrue(sets[0])
        page = bytes([200, 150, 100, 0]) * (W * H)
        info = {"stride": S, "xres": W, "yres": H}
        conf = Conf({"psx.ratio": "4/3", 'psx["FF7.cue"].smooth': "1"})
        cases = []
        m = set_menu(conf)
        cases.append(("set top", m.view()))
        m.key(pad.DOWN)
        cases.append(("set ratio", m.view()))
        for _ in range(9):
            m.key(pad.DOWN)
        cases.append(("set scrolled", m.view()))
        cases.append(("set system", set_menu(conf, "system").view()))
        s = sc_menu(shortcuts_conf := Conf({'psx["FF7.cue"].hotkey_y': "l2"}))
        del shortcuts_conf
        cases.append(("sc top", s.view()))
        s.key(pad.DOWN)
        s.key(pad.A)
        cases.append(("sc wait", s.view()))
        for name, view in cases:
            with self.subTest(case=name):
                view = {**view, "title": "Final Fantasy VII"}
                ours = kit.compose(kit.frame_base(page, info, pieces, gkit.get("header")), S, view, "retroarch", pieces, meta,
                                   sets=sets)
                theirs = draw.bgrx(draw.compose(draw._surface_from(page, W, H, S), view))
                diff = sum(1 for i in range(0, len(ours), 4) if abs(ours[i] - theirs[i]) + abs(ours[i + 1] - theirs[i + 1])
                           + abs(ours[i + 2] - theirs[i + 2]) > 24)
                self.assertLess(diff, W * H // 300)


class DrasticTab(unittest.TestCase):
    """DS games: the Shortcuts tab shows DraStic's MENU-combos (drastic_keys), one set for every DS game, kept until DraStic closes."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cfg = self.dir / "drastic.cfg"
        shutil.copy(Path(__file__).resolve().parent / "data" / "drastic-sp4.cfg", self.cfg)

    def test_rows_assign_and_wait(self):
        from types import SimpleNamespace
        from unittest import mock
        from cartshelf import drastic_keys as dk
        from cartshelf.ingame import watcher
        st = {"sid": "nds", "short": "DS", "file": "AC.nds", "ra": False, "ds": True, "rows": [], "sys_rows": []}
        self.assertEqual([k for k, _ in kit.set_words_for(st)["sc_rows"]], [k for k, _, _ in dk.ROWS])
        me = SimpleNamespace(knulli_conf=lambda: Conf(), data=self.dir)
        me.fill_sets = lambda m: watcher.Watcher.fill_sets(me, m)
        m = menu_mod.Menu(menu_mod.rows("retroarch"), tab=geom.TAB_SC)
        m._settings, m.sc = st, None
        with mock.patch.object(dk, "CFG", self.cfg), mock.patch.object(dk, "drastic_running", lambda: True):
            watcher.Watcher.fill_sets(me, m)
            self.assertEqual(m.sc["scope"], "system")
            self.assertEqual(m.sc["rows"][0]["btns"], ("y",))
            watcher.Watcher.sets_changed(me, m, ("sc_scope", "game"))
            self.assertEqual(m.sc["scope"], "system")                       # DraStic: one set for all DS games
            watcher.Watcher.sets_changed(me, m, ("sc_assign", "cursor", "select"))
            self.assertEqual(next(r for r in m.sc["rows"] if r["key"] == "cursor")["btns"], ("select",))
            self.assertEqual(dk.buttons(dk.read(self.cfg))["cursor"], None)  # DraStic still runs: the file waits
            watcher.Watcher.sets_changed(me, m, ("sc_assign", "save", "x"))
            self.assertEqual(m.sc["note"], "sc_taken")
        with mock.patch.object(dk, "CFG", self.cfg):
            self.assertTrue(dk.apply(self.dir, running=lambda: False))       # CartShelf, after the game
            self.assertEqual(dk.buttons(dk.read(self.cfg))["cursor"], "select")


if __name__ == "__main__":
    unittest.main()
