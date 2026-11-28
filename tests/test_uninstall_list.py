"""The uninstaller's "Remove CartShelf's settings ...?" (installer/CartShelf-PC.iss): only files it names, never a folder as a whole. The default ROM
folder lies in the settings folder (2026-11-24: Yes deleted it). Tried for real with /DTestAppData (the head of the .iss says how)."""
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cartshelf import backup, folders, newgames, profiles, safe_fs, selftest  # noqa: E402
from cartshelf.pc import background, crash_log, custom, epic_covers, label_store, pads  # noqa: E402

ISS = ROOT / "installer" / "CartShelf-PC.iss"
USERS = {"roms", "saves", "labels", "covers", "boxart", "cartphotos", "altart", "videos", "shapes", "consoles", "carts", "wallpapers", "backups", "trash",
         "media", "moonlight", safe_fs.UNREADABLE if isinstance(getattr(safe_fs, "UNREADABLE", None), str) else "unreadable"}


@unittest.skipUnless(ISS.is_file(), "no PC installer script")
class UninstallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = ISS.read_text(encoding="utf-8")
        # without the comments
        cls.code = "\n".join(re.sub(r"(?<!:)//.*$", "", x) for x in cls.text.split("\n") if not x.lstrip().startswith(";"))

    def const(self, name) -> str:
        m = re.search(rf"\b{name} = ((?:'[^']*'[\s+]*)+);", self.code)
        return "".join(re.findall(r"'([^']*)'", m.group(1)))

    def test_nothing_deletes_a_tree(self):
        low = self.code.lower()
        for word in ("deltree", "filesandordirs", "[uninstalldelete]", "dirifempty", "rd /s", "rmdir", "remove-item"):
            self.assertNotIn(word, low)
        # [InstallDelete] (the rename, 2026-11-28): only these five single files an older setup made, and only on its upgrade
        rows = re.findall(r"(?m)^type: (.*)$", low.split("[installdelete]", 1)[1].split("[files]", 1)[0])
        self.assertEqual(rows, [f'files; name: "{path}"; check: upgradingold' for path in (
            r"{app}\retroshelf.exe", r"{autoprograms}\retroshelf.lnk", r"{autoprograms}\retroshelf readme.lnk",   # OLD-NAME
            r"{autoprograms}\retroshelf scrape helper.lnk", r"{autodesktop}\retroshelf.lnk")])                      # OLD-NAME
        self.assertEqual(low.count("[installdelete]"), 1)
        self.assertEqual(low.count("deletefile("), 1)                       # in RemoveFiles, behind its checks

    def test_the_files_are_cartshelf_s_own(self):
        names = self.const("OwnFiles").split("|")
        self.assertEqual(len(names), len(set(names)))
        for n in names:
            self.assertRegex(n, r"^[a-z_-]+\.(json|log|txt|lock)$")          # a whole name: no folder, no * and no ..
        for n in ("config.json", "theme.json", "state.json", "desk.json", folders.FILE, custom.FILE, newgames.FILE, pads.NAME, background.NAME,
                  "emulators.json", "accounts.json", selftest.REPORT, crash_log.NAME, crash_log.FAULTS, crash_log.LAST, *selftest.SETTINGS_FILES, *backup.FILES):
            self.assertIn(n, names)
        self.assertFalse(set(names) & USERS)

    def test_the_caches_are_what_the_app_makes(self):
        got = {}
        for part in self.const("OwnCaches").split("|"):
            folder, masks = part.split(":")
            got[folder] = masks.split(",")
        for folder, masks in got.items():
            self.assertIn(folder.split("\\")[0], ("cache", "achievements"))
            self.assertNotIn("..", folder)
            for m in masks:
                self.assertRegex(m, r"^(\*\.(rsc|part|png|jpg|from|json)|[a-z-]+\.json)$")
        self.assertIn(label_store.SIZES, got["cache"])
        self.assertIn(epic_covers.MISSING, got["cache\\epic_covers"])
        for sub in ("labels", "consoles", "standins", "launcher_icons", "epic_covers", "custom_labels"):
            self.assertIn("cache\\" + sub, got)

    def test_the_helper_s(self):
        self.assertEqual(self.const("HelperFiles"), "settings.json")
        for part in self.const("HelperCaches").split("|"):
            self.assertRegex(part, r"^cache\\(api|covers|animated):(\*\.[a-z0-9]+,?)+$")

    def test_links_are_left_alone(self):
        for name in ("RealFolder", "RemoveFiles"):
            i = self.code.index(name + "(")
            self.assertIn("cLink) = 0", self.code[i:i + 900], name)
        self.assertIn("cLink = $400;", self.code)
        body = self.code[self.code.index("procedure RemoveOwn"):self.code.index("function Asked")]
        self.assertIn("if not RealFolder(Root) then Exit;", body)
        self.assertIn("if RealPath(Root, Part) then", body)
        self.assertIn("if RealPath(Root, 'cache') then RemoveDir", body)

    def test_asked_no_is_the_default_and_a_silent_one_keeps_everything(self):
        body = self.code[self.code.index("function Asked"):]
        self.assertIn("Result := not UninstallSilent and (MsgBox(", body)
        self.assertIn("MB_YESNO or MB_DEFBUTTON2) = IDYES", body)
        self.assertIn("Your games, saves, pictures and backups stay", body)
        self.assertEqual(body.count("RemoveOwn(Dir, OwnFiles, OwnCaches)"), 1)

    def test_the_trial_build_can_t_be_the_real_one(self):
        self.assertNotIn("#define TestAppData", self.text)
        self.assertEqual(self.text.count("{userappdata}"), 1)               # the one place, behind #ifdef TestAppData's #else
        i = self.text.index("{userappdata}")
        self.assertLess(self.text.rindex("#else", 0, i), i)
        self.assertGreater(self.text.rindex("#else", 0, i), self.text.rindex("#ifdef TestAppData", 0, i))
        i = self.text.index("RegDeleteValue(")
        self.assertIn("#ifndef TestAppData", self.text[i - 300:i])

    def test_why(self):
        self.assertEqual(profiles.PC.roms_dir.parent, profiles.PC.data_dir)   # the default ROM folder is in there: never a whole folder


if __name__ == "__main__":
    unittest.main()
