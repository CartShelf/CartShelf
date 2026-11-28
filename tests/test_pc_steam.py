"""pc/steam.py (PC/Lite split step 4, 2026-11-22): made-up Steam folders, no real files."""
import tempfile
import unittest
from pathlib import Path

from cartshelf import launcher
from cartshelf.pc import steam

LIBS = r'''"libraryfolders"
{
	"0"
	{
		"path"		"%s"
		"apps" { "70" "1" }
	}
	"1"
	{
		"path"		"%s"
	}
	"2" { "path" "Z:\\gone" }
}
'''


def acf(appid, name, flags=4, installdir="Dir"):
    return ('"AppState"\n{\n\t"appid"\t\t"%s"\n\t"name"\t\t"%s"\n\t"StateFlags"\t\t"%d"\n'
            '\t"installdir"\t\t"%s"\n\t"LastPlayed"\t\t"1767288808"\n}\n' % (appid, name, flags, installdir))


class SteamTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name, "Steam")
        self.lib2 = Path(tmp.name, "Games2")
        for d in (self.root, self.lib2):
            (d / "steamapps").mkdir(parents=True)
        esc = lambda p: str(p).replace("\\", "\\\\")   # noqa: E731
        (self.root / "steamapps" / "libraryfolders.vdf").write_text(
            LIBS % (esc(self.root), esc(self.lib2)), encoding="utf-8")
        apps = self.root / "steamapps"
        apps.joinpath("appmanifest_70.acf").write_text(acf(70, "Half-Life"), encoding="utf-8")
        apps.joinpath("appmanifest_228980.acf").write_text(acf(228980, "Steamworks Common Redistributables"), encoding="utf-8")
        apps.joinpath("appmanifest_5.acf").write_text(acf(5, "Half Downloaded", flags=1026), encoding="utf-8")
        self.lib2.joinpath("steamapps", "appmanifest_9.acf").write_text(
            acf(9, "I Love You, Colonel Sanders! A Finger Lickin\u2019 Good"), encoding="utf-8")
        cache = self.root / "appcache" / "librarycache"
        (cache / "70").mkdir(parents=True)
        (cache / "70" / "library_600x900.jpg").write_bytes(b"x")
        (cache / "9" / "abc123").mkdir(parents=True)
        (cache / "9" / "abc123" / "library_capsule.jpg").write_bytes(b"x")

    def test_vdf_parser(self):
        d = steam.parse_vdf('// c\n"a" { "b" "x\\"y" "c" { "d" "1" } }\n"e" "f"')
        self.assertEqual(d, {"a": {"b": 'x"y', "c": {"d": "1"}}, "e": "f"})

    def test_libraries_deduped_and_missing_skipped(self):
        self.assertEqual(steam.library_paths(self.root), [self.root, self.lib2])

    def test_installed_skips_tools_and_partial(self):
        names = [g["name"] for g in steam.installed(self.root)]
        self.assertEqual(names, ["Half-Life", "I Love You, Colonel Sanders! A Finger Lickin\u2019 Good"])

    def test_covers(self):
        self.assertEqual(steam.cover(self.root, "70").name, "library_600x900.jpg")
        self.assertEqual(steam.cover(self.root, "9").name, "library_capsule.jpg")
        self.assertIsNone(steam.cover(self.root, "12345"))

    def test_games_are_link_games(self):
        g = steam.games(self.root)["steam"][0]
        self.assertEqual((g.key, g.uri, g.system.id), ("steam:70", "steam://rungameid/70", "steam"))
        self.assertEqual(launcher.plan(None, g), [launcher.OPEN_URI, "steam://rungameid/70"])

    def test_no_steam(self):
        self.assertEqual(steam.find_root("linux", Path(self.root.parent, "nohome")), None)
        self.assertEqual(steam.candidates("darwin", Path("/h"))[0], Path("/h/Library/Application Support/Steam"))


if __name__ == "__main__":
    unittest.main()
