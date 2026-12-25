"""PC display mode (Windowed / Borderless / Full screen) and "Start CartShelf when Windows starts", which must
never be on unless the user switches it on (owner, 2026-11-22). A fake registry: the real one is never touched."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import config, display_mode  # noqa: E402
from cartshelf.pc import autostart  # noqa: E402


class FakeReg:
    """Just enough of winreg for autostart.py; records every write."""
    HKEY_CURRENT_USER, KEY_SET_VALUE, REG_SZ = "HKCU", 2, 1

    def __init__(self):
        self.values, self.writes = {}, []

    class _Key:
        def __init__(self, reg, path):
            self.reg, self.path = reg, path

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def OpenKey(self, hive, path, *a):
        return self._Key(self, path)

    CreateKey = OpenKey

    def QueryValueEx(self, key, name):
        if (key.path, name) not in self.values:
            raise FileNotFoundError(name)
        return self.values[(key.path, name)], self.REG_SZ

    def SetValueEx(self, key, name, _r, _t, value):
        self.writes.append((key.path, name, value))
        self.values[(key.path, name)] = value

    def DeleteValue(self, key, name):
        if (key.path, name) not in self.values:
            raise FileNotFoundError(name)
        del self.values[(key.path, name)]


class AutostartTests(unittest.TestCase):
    def test_off_by_default_and_switches(self):
        reg = FakeReg()
        self.assertFalse(autostart.is_on(reg))
        autostart.set_on(True, reg, exe=Path(r"C:\Users\x\AppData\Local\Programs\RetroShelf\RetroShelf.exe"))  # RENAME-STEP2
        self.assertTrue(autostart.is_on(reg))
        self.assertEqual(reg.values[(autostart.RUN_KEY, autostart.VALUE)],
                         r'"C:\Users\x\AppData\Local\Programs\RetroShelf\RetroShelf.exe"')  # RENAME-STEP2
        autostart.set_on(False, reg)
        self.assertFalse(autostart.is_on(reg))
        autostart.set_on(False, reg)   # already off: fine

    def test_a_python_run_cannot_switch_it_on(self):
        reg = FakeReg()
        with self.assertRaises(ValueError):
            autostart.set_on(True, reg)          # not the frozen exe
        self.assertEqual(reg.writes, [])
        self.assertFalse(autostart.available())  # tests run from Python

    def test_nothing_writes_it_on_any_start_path(self):
        """Fresh install, an old config (migration), a config that even says it, every page of the PC menu,
        and the self-test: the Run value is never written."""
        reg = FakeReg()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name) / "data"
        data.mkdir()
        (data / "config.json").write_text(json.dumps({"fullscreen": True, "start_with_windows": True}),
                                          encoding="utf-8")
        from cartshelf import pc
        from cartshelf.app import App
        with mock.patch.object(autostart, "_winreg", lambda: reg), \
                mock.patch.object(pc, "sources", lambda: []), mock.patch.object(pc, "esde_install", lambda: None), \
                mock.patch.object(pc, "installed_launchers", lambda: set()), \
                mock.patch.object(config, "on_device", lambda: False):
            cfg = config.load_config(data=str(data), dry_run=True, windowed=True, scale=1, profile="pc")
            app = App(cfg, headless=True)
            for _ in range(5):
                app.step()
            from cartshelf import menus
            seen, todo = set(), [menus.main_menu(app).load()]
            while todo:                      # open every page the PC START menu has, read every value
                page = todo.pop()
                if id(page) in seen or page is None:
                    continue
                seen.add(id(page))
                page.load()
                for it in page.items:
                    if it.kind == "submenu" and it.action:
                        try:
                            todo.append(it.action())
                        except Exception:
                            pass
        self.assertEqual(reg.writes, [])
        self.assertFalse(autostart.is_on(reg))

    def test_the_installer_never_offers_it(self):
        iss = Path(__file__).resolve().parent.parent / "installer" / "CartShelf-PC.iss"
        if not iss.is_file():
            self.skipTest("no PC installer script")
        text = iss.read_text(encoding="utf-8").lower()
        self.assertNotIn("\\currentversion\\run", text.split("[code]")[0])   # no [Registry]/[Tasks] entry
        self.assertIn("regdeletevalue", text)                                # the uninstaller removes it


class DisplayModeTests(unittest.TestCase):
    def test_old_configs_keep_their_mode(self):
        self.assertEqual(display_mode.mode_of(SimpleNamespace(fullscreen=True)), "fullscreen")
        self.assertEqual(display_mode.mode_of(SimpleNamespace(fullscreen=False, display_mode="")), "windowed")
        self.assertEqual(display_mode.mode_of(SimpleNamespace(fullscreen=False, display_mode="borderless")),
                         "borderless")
        self.assertEqual(display_mode.mode_of(SimpleNamespace(fullscreen=True, display_mode="nonsense")),
                         "fullscreen")

    def test_f11_goes_back_to_the_last_full_kind(self):
        cfg = SimpleNamespace(fullscreen=False, display_mode="windowed", last_full_mode="borderless")
        self.assertEqual(display_mode.toggled(cfg), "borderless")
        cfg.last_full_mode = ""
        self.assertEqual(display_mode.toggled(cfg), "fullscreen")
        cfg.display_mode = "borderless"
        self.assertEqual(display_mode.toggled(cfg), "windowed")

    def test_window_args(self):
        size, flags, mouse, pos = display_mode.window_args("borderless", (852, 480), (2560, 1440))
        self.assertEqual((size, flags, mouse, pos), ((2560, 1440), pygame.NOFRAME, False, (0, 0)))
        self.assertEqual(display_mode.window_args("fullscreen", (852, 480), (2560, 1440))[:3],
                         ((0, 0), pygame.FULLSCREEN, False))
        self.assertEqual(display_mode.window_args("windowed", (1704, 960), (2560, 1440)), ((1704, 960), 0, True, None))

    def test_saved_in_config(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(config, "on_device", lambda: False):
            cfg = config.load_config(data=tmp.name)
            config.save_setting(cfg, "display_mode", "borderless")
            self.assertEqual(config.load_config(data=tmp.name).display_mode, "borderless")


if __name__ == "__main__":
    unittest.main()
