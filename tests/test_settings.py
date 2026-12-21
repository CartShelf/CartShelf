"""Settings tests: batocera.conf editing, core lists, menu items, interface prefs."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf.config import load_config, save_setting  # noqa: E402
from cartshelf.device import BatoceraConf, parse_es_cores  # noqa: E402
from cartshelf.menus import ON_OFF, RATIOS, Item  # noqa: E402

CONF = """# Knulli settings
audio.volume=80
#global.ratio=4/3
global.shaderset=retro
wifi.ssid=Home
"""

ES = """<?xml version="1.0"?>
<systemList>
  <system>
    <name>gba</name>
    <emulators>
      <emulator name="libretro">
        <cores><core>gpsp</core><core default="true">mgba</core></cores>
      </emulator>
      <emulator name="mgba"/>
    </emulators>
  </system>
</systemList>
"""


class ConfTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "batocera.conf"
        self.path.write_text(CONF, encoding="utf-8")
        self.conf = BatoceraConf(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_get_ignores_comments(self):
        self.assertEqual(self.conf.get("audio.volume"), "80")
        self.assertEqual(self.conf.get("global.ratio"), "")
        self.assertEqual(self.conf.get("missing", "x"), "x")

    def test_set_replaces_in_place_and_keeps_other_lines(self):
        self.conf.set("audio.volume", 55)
        text = self.path.read_text()
        self.assertIn("audio.volume=55", text)
        self.assertIn("# Knulli settings", text)
        self.assertIn("wifi.ssid=Home", text)
        self.assertEqual(text.count("audio.volume"), 1)

    def test_set_uncomments_a_commented_key(self):
        self.conf.set("global.ratio", "16/9")
        lines = self.path.read_text().splitlines()
        self.assertIn("global.ratio=16/9", lines)
        self.assertNotIn("#global.ratio=4/3", lines)

    def test_default_removes_the_key(self):
        self.conf.set("global.shaderset", "")
        self.assertEqual(self.conf.get("global.shaderset"), "")
        self.assertNotIn("global.shaderset", self.path.read_text())

    def test_new_key_is_appended(self):
        self.conf.set("gba.core", "mgba")
        self.assertEqual(self.conf.get("gba.core"), "mgba")

    def test_missing_file(self):
        conf = BatoceraConf(Path(self.tmp.name) / "new" / "batocera.conf")
        self.assertEqual(conf.get("a"), "")
        conf.set("a", "1")
        self.assertEqual(conf.get("a"), "1")

    def broken(self, how):
        real = Path.read_text
        if how == "read":
            def read(path, *a, **k):
                if path == self.path:
                    raise OSError(5, "Input/output error")
                return real(path, *a, **k)
            return mock.patch.object(Path, "read_text", read)
        return mock.patch.object(Path, "write_text", side_effect=OSError(28, "No space left on device")) if how == "write" else \
            mock.patch("os.replace", side_effect=OSError(30, "Read-only file system"))

    def test_a_file_that_cant_be_read_or_written_stays_and_ends_nothing(self):
        from cartshelf import safe_fs
        before = self.path.read_bytes()
        self.addCleanup(safe_fs._failing.clear)
        for how in ("read", "write", "replace"):
            safe_fs._failing.clear()
            safe_fs.TELL[0] = False
            with self.broken(how):
                self.assertIs(self.conf.set("audio.volume", "33"), False)
                self.assertEqual(self.conf.get("audio.volume", "none"), "none" if how == "read" else "80")
            self.assertEqual(self.path.read_bytes(), before)
            self.assertTrue(safe_fs.tell_once())
        self.assertIs(self.conf.set("audio.volume", "33"), True)
        self.assertEqual(self.conf.get("audio.volume"), "33")

    def test_a_game_that_was_renamed_keeps_its_line_when_the_new_one_isnt_saved(self):
        from types import SimpleNamespace
        from cartshelf import key_migrate, safe_fs
        self.addCleanup(safe_fs._failing.clear)
        self.conf.set('n64["A.7z"].core', "one")
        app = SimpleNamespace(cfg=SimpleNamespace(profile="rg34xx-sp"), library={}, device=SimpleNamespace(conf=self.conf))
        real, calls = self.conf._set, []

        def first_fails(key, value):
            calls.append(key)
            if len(calls) == 1:
                raise OSError(28, "No space left on device")
            real(key, value)
        with mock.patch.object(self.conf, "_set", first_fails):
            key_migrate._move_conf(app, {"n64:A.7z": "n64:A.z64"})
        self.assertEqual(self.conf.get('n64["A.7z"].core'), "one")

    def test_es_cores_default_first(self):
        path = Path(self.tmp.name) / "es_systems.cfg"
        path.write_text(ES, encoding="utf-8")
        self.assertEqual(parse_es_cores(path)["gba"],
                         [("libretro", "mgba"), ("libretro", "gpsp"), ("mgba", "")])


class MenuItemTests(unittest.TestCase):
    def test_choice_cycles_and_wraps(self):
        seen = []
        item = Item("Ratio", "choice", options=RATIOS, get=lambda: "", set=seen.append)
        item.load()
        item.cycle(-1)
        self.assertEqual(seen[-1], "full")
        item.cycle(1)
        self.assertEqual(seen[-1], "")
        self.assertEqual(item.shown(), "Default")

    def test_unknown_value_shows_as_is(self):
        item = Item("Shader", "choice", options=ON_OFF, get=lambda: "custom")
        item.load()
        self.assertEqual(item.shown(), "custom")

    def test_slider_clamps(self):
        item = Item("Volume", "slider", lo=0, hi=100, step=5, get=lambda: 98)
        item.load()
        item.cycle(1)
        self.assertEqual(item.value, 100)

    def test_secret_text_is_hidden(self):
        item = Item("Password", "text", secret=True, get=lambda: "hunter2")
        item.load()
        self.assertEqual(item.shown(), "set")


class PrefTests(unittest.TestCase):
    def test_save_setting_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(tmp, tmp)
            save_setting(cfg, "clock_24h", False)
            self.assertFalse(cfg.clock_24h)
            self.assertEqual(json.loads((Path(tmp) / "config.json").read_text())["clock_24h"], False)
            self.assertFalse(load_config(tmp, tmp).clock_24h)
            with self.assertRaises(KeyError):
                save_setting(cfg, "not_a_setting", 1)


class BootTests(unittest.TestCase):
    def test_power_on_switch_and_script_detection(self):
        from cartshelf.device import boot_enabled, boot_script_installed, set_boot_enabled
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            self.assertTrue(boot_enabled(data))
            set_boot_enabled(data, False)
            self.assertTrue((data / "disable").exists())
            self.assertFalse(boot_enabled(data))
            set_boot_enabled(data, True)
            self.assertTrue(boot_enabled(data))
            script = data / "custom.sh"
            self.assertFalse(boot_script_installed(script))
            script.write_text((Path(__file__).resolve().parent.parent / "device" / "knulli" / "custom.sh")
                              .read_text(encoding="utf-8"), encoding="utf-8")
            self.assertTrue(boot_script_installed(script))

    def test_boot_script_is_unix_and_fail_safe(self):
        raw = (Path(__file__).resolve().parent.parent / "device" / "knulli" / "custom.sh").read_bytes()
        self.assertNotIn(bytes([13]), raw)                  # Windows line endings break bash
        text = raw.decode()
        self.assertIn('[ -f "$DATA/disable" ] && { es_at_boot; start_es; exit 0; }', text)
        self.assertIn('import pygame', text)
        self.assertIn('emulationstation-standalone', text)   # menu always comes back
        # every way out starts EmulationStation: fall-backs, the disable file, CartShelf closing
        self.assertGreaterEqual(text.count("start_es") - text.count("start_es()"), 3)
        self.assertIn('fall_back "python3 or pygame missing"', text)
        self.assertIn("system.es.atstartup 1", text)          # turned off: ES at boot again


class DiagnosticsMenuTests(unittest.TestCase):
    """2026-11-19: "Run diagnostics" was added to the Network menu by mistake (both menus
    end with an IP address line); the owner looked for it under System Information."""

    def _app(self):
        from types import SimpleNamespace
        dev = SimpleNamespace(os_version=lambda: "x", free_space=lambda p: "1 GB", ip_address=lambda: "-",
                              conf=SimpleNamespace(get=lambda k, d=None: d))
        return SimpleNamespace(device=dev, renderer=SimpleNamespace(battery=lambda: 50), library={},
                               cfg=SimpleNamespace(roms_dir=Path(".")), run_diagnostics=lambda: None,
                               run_selftest=lambda: None, quit=lambda: None, reboot=lambda: None,
                               power_off=lambda: None, open_backup=lambda: None, open_retroarch=lambda: None)

    def test_run_diagnostics_is_in_system_information(self):
        from cartshelf.menus import system_menu
        app = self._app()
        app.cfg.profile = "rg34xx-sp"
        labels = [i.label for i in system_menu(app).items]   # START > System (layout "A", 2026-11-21; the handheld's 12 tiles, 2026-12-18)
        self.assertEqual(labels, ["Advanced", "Checks", "Backup & restore"])
        with mock.patch("cartshelf.menus.knulli_build", return_value=False):
            self.assertIn("System Information", [i.label for i in system_menu(app).items])
        checks = next(i for i in system_menu(app).items if i.label == "Checks").action()   # joined 2026-11-22
        self.assertEqual([i.label for i in checks.items], ["Run diagnostics", "Run settings self-test", "Game logs"])   # (gamelog.py)
        with mock.patch.object(sys, "frozen", True, create=True):       # the built PC program can't start it
            checks = next(i for i in system_menu(app).items if i.label == "Checks").action()
        self.assertEqual([i.label for i in checks.items], ["Run settings self-test", "Game logs"])
        self.assertIn("system/cartshelf/selftest.txt", checks.items[0].help)   # (the real data folder's name, 2026-12-18)
        app.cfg.data_dir = Path("/userdata/system/retroshelf")                 # a card not moved yet: its own name
        checks = next(i for i in system_menu(app).items if i.label == "Checks").action()
        self.assertIn("system/retroshelf/diagnostics.txt", checks.items[0].help)
        with mock.patch("cartshelf.menus.pc_build", return_value=True):
            checks = next(i for i in system_menu(app).items if i.label == "Checks").action()
        self.assertIn("%APPDATA%\\CartShelf", next(i for i in checks.items if i.label == "Run settings self-test").help)


class KeyConfTests(unittest.TestCase):
    """MENU + volume = brightness only (2026-11-20): CartShelf's copy of Knulli's key file."""

    def test_key_files_are_unix_and_only_the_volume_presses_change(self):
        knulli = Path(__file__).resolve().parent.parent / "device" / "knulli"
        for name in ("volume-key.sh", "multimedia_keys.conf"):
            self.assertNotIn(bytes([13]), (knulli / name).read_bytes(), name)
        conf = (knulli / "multimedia_keys.conf").read_text()
        rules = [l for l in conf.splitlines() if l and not l.startswith("#")]
        routed = [l for l in rules if "volume-key.sh" in l]
        self.assertEqual(len(routed), 8)                     # the four presses and their four releases (2026-11-28)
        self.assertEqual(len([l for l in routed if "volume-key.sh release" in l]), 4)
        for l in routed:   # each falls back to Knulli's own script if CartShelf is gone
            self.assertIn("else exec /usr/bin/volume-button", l)
        power = next(l for l in rules if l.startswith("KEY_POWER 1 "))      # (2026-12-10: through power-key.sh, Knulli's without it)
        self.assertIn("power-key.sh", power)
        self.assertIn("else exec /usr/bin/power-button", power)
        self.assertIn("KEY_POWER 0                  /usr/bin/power-button-release", conf)


class PowerTests(unittest.TestCase):
    """2026-11-20: Power off did nothing on the device, silently."""

    def _app(self, codes):
        from types import SimpleNamespace
        from unittest import mock
        from cartshelf import app as app_mod
        notes, calls = [], []
        fake = SimpleNamespace(state=SimpleNamespace(save=lambda: None), cfg=SimpleNamespace(dry_run=False,
                               poweroff_command=["poweroff"]), canvas=mock.MagicMock(),
                               renderer=mock.MagicMock(), present=lambda: None,
                               notify=lambda t, s=0: notes.append(t))
        def call(c):
            calls.append(c)
            if c == ["sync"]:
                return 0
            code = codes.pop(0)
            if isinstance(code, Exception):
                raise code
            return code
        return fake, notes, calls, mock.patch.object(app_mod.subprocess, "call", call), app_mod

    def test_falls_back_to_shutdown_and_says_when_nothing_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            flag = str(Path(tmp) / "shutdown.please")
            fake, notes, calls, patch, app_mod = self._app([1, FileNotFoundError("shutdown")])
            with patch:
                app_mod.App._system(fake, ["poweroff"], ["shutdown", "-h", "now"], flag, "Powering off")
            self.assertIn(["shutdown", "-h", "now"], calls)
            self.assertTrue(notes and "didn't work" in notes[-1])
            self.assertFalse(Path(flag).exists())      # no stale flag: ES may come back later

    def test_closes_itself_once_the_shutdown_is_asked_for(self):
        with tempfile.TemporaryDirectory() as tmp:
            flag = Path(tmp) / "shutdown.please"
            fake, notes, calls, patch, app_mod = self._app([0])
            fake.running = True
            with patch:
                app_mod.App._system(fake, ["poweroff"], ["shutdown", "-h", "now"], str(flag), "Powering off")
            self.assertFalse(fake.running)
            self.assertTrue(flag.exists())
            self.assertNotIn(["shutdown", "-h", "now"], calls)

    def test_boot_script_does_not_start_es_while_powering_off(self):
        text = (Path(__file__).resolve().parent.parent / "device" / "knulli" / "custom.sh").read_text()
        self.assertIn("T=${CARTSHELF_TMP:-/tmp}", text)                     # Knulli's flag files live in /tmp
        self.assertIn('"$T/shutdown.please"', text)

    def test_cartshelf_is_not_on_its_own_ports_shelf(self):
        from cartshelf.library import SYSTEMS, _accepts
        ports = next(s for s in SYSTEMS if s.id == "ports")
        self.assertFalse(_accepts(ports, Path("CartShelf.sh")))
        self.assertFalse(_accepts(ports, Path("CartShelf Diagnostics.sh")))
        self.assertFalse(_accepts(ports, Path("RetroShelf.sh")))  # OLD-NAME: still hidden on a card from before the rename
        self.assertFalse(_accepts(ports, Path("RetroShelf Diagnostics.sh")))  # OLD-NAME
        self.assertTrue(_accepts(ports, Path("Example Port.sh")))


class PictureSettingsTests(unittest.TestCase):
    """2026-11-20: Interface > Cart pictures and Console pictures are separate settings."""

    def test_own_pictures_say_when_there_are_none(self):
        """2026-11-22: the SP had no consoles folder, so "Your own pictures" silently kept the badges."""
        import pygame
        from cartshelf.app import App
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp) / "roms"
            (roms / "gba").mkdir(parents=True)
            (roms / "gba" / "A.gba").write_bytes(b"x")
            cfg = load_config(str(roms), str(Path(tmp) / "data"), dry_run=True, windowed=True)
            app = App(cfg, headless=True)
            try:
                app.set_console_art("own")
                self.assertIn("No pictures", app.toast[0])
                folder = Path(tmp) / "data" / "consoles"
                folder.mkdir(parents=True)
                img = pygame.Surface((30, 20))
                pygame.image.save(img, str(folder / "gba.png"))
                app.set_console_art("own")
                self.assertEqual(app.toast[0], "Own pictures: 1 of 1 systems")
            finally:
                pygame.quit()

    def test_console_pictures_choose_the_folders(self):
        from types import SimpleNamespace
        from cartshelf.ui import Renderer
        with tempfile.TemporaryDirectory() as tmp:
            r = SimpleNamespace(cfg=SimpleNamespace(data_dir=Path(tmp), console_art="cartshelf"))
            dirs = Renderer.console_dirs(r)
            self.assertEqual([d.name for d in dirs], ["consoles_drawn"])     # one "CartShelf" set (2026-11-22)
            self.assertNotIn(Path(tmp) / "consoles", dirs)
            r.cfg.console_art = "own"
            self.assertEqual(Renderer.console_dirs(r)[0], Path(tmp) / "consoles")

    def test_both_settings_are_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(tmp, tmp)
            self.assertEqual((cfg.cart_art, cfg.console_art), ("skraper", "cartshelf"))
            save_setting(cfg, "cart_art", "cartshelf")
            save_setting(cfg, "console_art", "own")
            again = load_config(tmp, tmp)
            self.assertEqual((again.cart_art, again.console_art), ("cartshelf", "own"))


class PixelArtTests(unittest.TestCase):
    """badges.py's pixel art outlived the AI badges (removed 2026-11-21): desk stickers and the rescan
    screen still use it."""

    def test_icons_are_rectangular_and_every_system_has_a_colour(self):
        from cartshelf import badges
        from cartshelf.systems import SYSTEMS
        for name, rows in badges.ICONS.items():
            self.assertTrue(all(len(r) == len(rows[0]) for r in rows), name)
        for sys_ in SYSTEMS:
            self.assertIn(sys_.id, badges.COLOURS)

    def test_old_badge_settings_still_load(self):
        """A config.json from before the removal keeps loading (graceful migration)."""
        import json
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "config.json").write_text(json.dumps(
                {"system_icons": {"nes": "rocket"}, "system_icon_colours": {"nes": "#1e1e22"},
                 "console_art": "retroshelf"}), encoding="utf-8")  # OLD-NAME: saved before the rename
            cfg = load_config(tmp, tmp)
            self.assertEqual(cfg.console_art, "cartshelf")                          # (saved before the rename: read as today's value)
            self.assertEqual(cfg.backdrop, "walnut")


class BadgeEditorRemovedTests(unittest.TestCase):
    """Owner, 2026-11-21: no badges any more, so Y on the Systems page and Interface > System icons
    are gone."""

    def test_y_on_the_systems_page_does_nothing_and_no_system_icons_menu(self):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame
        from cartshelf import menus, ui
        from cartshelf.app import App
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp) / "roms"
            (roms / "nes").mkdir(parents=True)
            (roms / "nes" / "Test Game.nes").write_bytes(bytes(16))
            app = App(load_config(str(roms), tmp, True, True, 1, False), headless=True)
            try:
                app.mode = "home"
                app.home_i = 0
                app.on_action("y")
                self.assertFalse(hasattr(app, "badge_studio"))
                self.assertEqual((app.mode, app.menu, app.studio), ("home", None, None))
                app.render()
                labels = [it.label for _, it in menus.walk_items(app)]
                self.assertNotIn("System icons", labels)
                self.assertIn("Video snaps", labels)
                self.assertNotIn("Y", [k for k, _ in ui.HOME_HINTS])
            finally:
                pygame.quit()


if __name__ == "__main__":
    unittest.main()
