"""PC: "Open Scrape Helper" on Art & trailers, and the setup's "add only the Scrape Helper" page (owner, 2026-11-25;
mock-up menu-mocks/open-helper). Nothing is started for real: every start goes to a fake."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from cartshelf import menus  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.pc import helper_link  # noqa: E402


class FindTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app_dir = self.root / "CartShelf-PC"
        self.app_dir.mkdir()

    def put(self, folder):
        exe = folder / "ScrapeHelper" / "ScrapeHelper.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"MZ")
        return exe

    def test_the_installers_folder_then_beside_the_zip_folder(self):
        self.assertIsNone(helper_link.find(self.app_dir))
        beside = self.put(self.root)
        self.assertEqual(helper_link.find(self.app_dir), beside)
        own = self.put(self.app_dir)
        self.assertEqual(helper_link.find(self.app_dir), own)

    def test_nowhere_else(self):
        for other in (self.root / "x" / "ScrapeHelper" / "ScrapeHelper.exe", self.app_dir / "ScrapeHelper.exe",
                      self.app_dir / "ScrapeHelper" / "scrapehelper.zip"):
            other.parent.mkdir(parents=True, exist_ok=True)
            other.write_bytes(b"MZ")
        self.assertIsNone(helper_link.find(self.app_dir))
        (self.app_dir / "ScrapeHelper" / "ScrapeHelper.exe").mkdir()        # a folder of that name is not it
        self.assertIsNone(helper_link.find(self.app_dir))

    def test_a_source_run_has_no_folder_of_its_own(self):
        with mock.patch.object(sys, "frozen", False, create=True):
            self.assertIsNone(helper_link.program_folder())
            self.assertIsNone(helper_link.find())

    def test_it_starts_in_its_own_window_without_cartshelfs_settings(self):
        exe = self.put(self.app_dir)
        calls = []
        env = {"PATH": "p", "USERPROFILE": "u", "CARTSHELF_PROFILE": "pc", "SDL_VIDEODRIVER": "windows",
               "PYGAME_HIDE_SUPPORT_PROMPT": "1", "cartshelf_x": "1"}
        with mock.patch.dict(os.environ, env, clear=True):
            ok, words = helper_link.start(exe, popen=lambda *a, **k: calls.append((a, k)))
        self.assertTrue(ok)
        (args,), kw = calls[0]
        self.assertEqual(args, [str(exe)])
        self.assertEqual(kw["cwd"], str(exe.parent))
        self.assertEqual(kw["env"], {"PATH": "p", "USERPROFILE": "u"})
        self.assertNotIn("shell", kw)
        if sys.platform == "win32":
            self.assertEqual(kw["creationflags"], helper_link.DETACHED | helper_link.NEW_GROUP)

    def test_a_start_that_fails_says_so(self):
        def broken(*a, **k):
            raise OSError(5, "Access is denied")
        self.assertEqual(helper_link.start(Path("x.exe"), popen=broken), (False, "Couldn't start the Scrape Helper"))


class RowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "nes").mkdir(parents=True)
        (roms / "nes" / "A.nes").write_bytes(b"x")
        self.roms, self.data = roms, Path(self.tmp.name) / "data"
        self.app_dir = Path(self.tmp.name) / "CartShelf-PC"
        self.app_dir.mkdir()

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def app(self, profile, dry=True):
        a = App(load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile=profile), headless=True)
        a.cfg.dry_run = dry
        return a

    def art_page(self, app):
        return next(i for i in menus.library_page(app).items if i.label == "Art & trailers").action()

    def test_on_the_pcs_art_page_after_download_art(self):
        app = self.app("pc")
        labels = [i.label for i in self.art_page(app).items]
        i = labels.index(helper_link.TITLE)
        self.assertTrue(all(lab.startswith(("Download art", "Replace all art")) for lab in labels[:i]))
        self.assertEqual(labels[i + 1], "Stream Steam trailers")
        self.assertLessEqual(len(labels), 7)                          # the menu's own rule (test_menu_layout)

    def test_not_on_the_handheld(self):
        app = self.app("rg34xx-sp")
        self.assertNotIn(helper_link.TITLE, [i[1].label for i in menus.walk_items(app)])

    def test_not_in_a_locked_kiosk(self):
        app = self.app("pc")
        app.kiosk = mock.Mock(locked=True)
        self.assertEqual(helper_link.items(app, self.app_dir), [])

    def test_found_it_starts_it_and_says_so(self):
        exe = self.app_dir / "ScrapeHelper" / "ScrapeHelper.exe"
        exe.parent.mkdir()
        exe.write_bytes(b"MZ")
        app = self.app("pc", dry=False)
        row = helper_link.items(app, self.app_dir)[0]
        self.assertEqual((row.kind, row.help), ("action", helper_link.HELP))
        with mock.patch.object(helper_link, "start", return_value=(True, "Scrape Helper opening in its own window")) as go, \
                mock.patch.object(app, "notify") as said:
            row.action()
        go.assert_called_once_with(exe)
        said.assert_called_once_with("Scrape Helper opening in its own window", 4)

    def test_a_dry_run_starts_nothing(self):
        exe = self.app_dir / "ScrapeHelper" / "ScrapeHelper.exe"
        exe.parent.mkdir()
        exe.write_bytes(b"MZ")
        app = self.app("pc")
        with mock.patch.object(helper_link, "start") as go, mock.patch.object(subprocess, "Popen") as popen:
            helper_link.items(app, self.app_dir)[0].action()
        go.assert_not_called()
        popen.assert_not_called()

    def test_not_found_says_where_it_goes_and_downloads_nothing(self):
        app = self.app("pc", dry=False)
        row = helper_link.items(app, self.app_dir)[0]
        self.assertEqual(row.kind, "submenu")
        page = row.action()
        for i in page.items:
            i.load()
        self.assertEqual([(i.label, i.value) for i in page.items],
                         [("Not found", "beside CartShelf"),
                          ("Installed CartShelf", "run its setup again, add Scrape Helper"),
                          ("Unzipped CartShelf", "unzip ScrapeHelper beside its folder")])
        with mock.patch.object(helper_link, "DOWNLOAD_PAGE", "https://example.invalid/retroshelf"):  # RENAME-STEP2
            page = helper_link.items(app, self.app_dir)[0].action()
            link = page.items[-1]
            self.assertEqual(link.label, "Open the download page")
            self.assertIn("downloads and installs nothing", link.help)
            from cartshelf import launcher
            with mock.patch.object(launcher, "open_uri", return_value=(True, "")) as opened, \
                    mock.patch.object(app, "notify"):
                link.action()
            opened.assert_called_once_with("https://example.invalid/retroshelf")  # RENAME-STEP2


class SetupTests(unittest.TestCase):
    """The installer script, read as text: no setup is built here."""

    @classmethod
    def setUpClass(cls):
        cls.iss = (ROOT / "installer" / "CartShelf-PC.iss").read_text(encoding="utf-8")

    def test_add_only_copies_only_the_helper(self):
        files = re.search(r"\n\[Files\]\n(.*?)\n\[", self.iss, re.S).group(1)
        main = [l for l in files.splitlines() if l.startswith("Source:") and "{#Src}\\*" in l]
        helper = [l for l in files.splitlines() if l.startswith("Source:") and "{#HelperDir}" in l]
        self.assertEqual(len(main), 1)
        self.assertIn("Check: not HelperOnly", main[0])
        self.assertTrue(helper and all("HelperOnly" not in l and "Components: helper" in l for l in helper))
        icons = re.search(r"\n\[Icons\]\n(.*?)\n\[", self.iss, re.S).group(1)
        for line in icons.splitlines():
            if line.startswith("Name:") and "ScrapeHelper" not in line:
                self.assertIn("Check: not HelperOnly", line)

    def test_offered_only_for_this_app_and_this_version(self):
        app_id = re.search(r"\n#else\nAppId=\{\{([0-9A-F-]+)\}", self.iss).group(1)
        self.assertIn(f"Uninstall\\\\{{{app_id}}}_is1".replace("\\\\", "\\"), self.iss)
        self.assertIn("(Version = '{#AppVersion}')", self.iss)
        self.assertIn("not FileExists(AddBackslash(InstalledDir) + 'ScrapeHelper\\ScrapeHelper.exe')", self.iss)
        self.assertRegex(self.iss, r"#if defined\(WithHelper\) && !defined\(Preview\) && !defined\(TestAppData\)\nvar Key")

    def test_add_only_skips_the_folder_components_and_options_pages(self):
        skip = re.search(r"function ShouldSkipPage.*?end;", self.iss, re.S).group(0)
        for page in ("wpSelectDir", "wpSelectComponents", "wpSelectTasks"):
            self.assertIn(page, skip)
        self.assertIn("WizardForm.DirEdit.Text := InstalledDir", self.iss)
        self.assertIn("AddHelperPage;", re.search(r"procedure InitializeWizard;.*?begin(.*?)end;", self.iss, re.S).group(1))


class RenameUpgradeTests(unittest.TestCase):
    """An install from before the rename (2026-11-28) is upgraded in place: the same AppId, its old program and shortcuts removed, only then."""

    @classmethod
    def setUpClass(cls):
        cls.iss = (ROOT / "installer" / "CartShelf-PC.iss").read_text(encoding="utf-8")

    def test_the_app_id_is_the_one_already_installed(self):
        self.assertIn("AppId={{9C1D7A42-3B5E-4F0A-8D61-7E2F4B9A1C30}", self.iss)
        self.assertIn('#define AppName "CartShelf"', self.iss)

    def test_old_things_go_only_on_an_upgrade_and_never_in_a_try_build(self):
        block = re.search(r"\n\[InstallDelete\]\n(.*?)\n\[Files\]", self.iss, re.S).group(1)
        self.assertIn("#if !defined(Preview) && !defined(TestAppData)", block)
        rows = [l for l in block.splitlines() if l.startswith("Type:")]
        self.assertEqual(len(rows), 5)
        for row in rows:
            self.assertTrue(row.startswith("Type: files;") and row.endswith("Check: UpgradingOld"), row)
            self.assertIn("RetroShelf", row)          # OLD-NAME: only what the old setup made
        self.assertIn("Result := OldFound and not HelperOnly;", self.iss)
        self.assertIn("if CurStep = ssInstall then UpgradingOld;", self.iss)

    def test_start_with_windows_follows_only_when_it_was_on(self):
        body = re.search(r"procedure MoveAutostart;.*?\nend;", self.iss, re.S).group(0)
        self.assertIn("if not UpgradingOld then Exit;", body)
        self.assertLess(body.index("RegQueryStringValue"), body.index("RegWriteStringValue"))
        self.assertIn("if Pos(Lowercase(OldExe), Lowercase(Value)) > 0 then", body)
        self.assertEqual(self.iss.count("RegWriteStringValue"), 1)


if __name__ == "__main__":
    unittest.main()
