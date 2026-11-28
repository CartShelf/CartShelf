"""pc/epic.py and pc/minecraft.py (PC/Lite split steps 6-7, 2026-11-22): made-up files only."""
import json
import tempfile
import unittest
from pathlib import Path

from cartshelf import launcher
from cartshelf.pc import epic, minecraft


class EpicTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.app_data = self.base / "eglv2"
        self.app_data.mkdir()
        lines = [{"version": 1, "entries": 3},
                 {"installationId": "a", "complete": False, "dir": str(self.base / "Golf"),
                  "namespace": "ns1", "itemId": "it1", "artifactId": "Stork"},
                 {"installationId": "a", "complete": True, "dir": str(self.base / "Golf"),
                  "namespace": "ns1", "itemId": "it1", "artifactId": "Stork"},
                 {"installationId": "b", "complete": False, "dir": str(self.base / "Half"),
                  "namespace": "ns2", "itemId": "it2", "artifactId": "Half"}]
        (self.app_data / "installations.jsonl").write_text(
            "\n".join(json.dumps(x) for x in lines) + "\nnot json\n", encoding="utf-8")
        # files the scanner must never need: make them unreadable garbage
        (self.app_data / "auth").mkdir()
        (self.app_data / "device.json").write_text("{secret", encoding="utf-8")
        self.manifests = self.base / "Manifests"
        self.manifests.mkdir()
        (self.manifests / "x.item").write_text(json.dumps(
            {"DisplayName": "Old Game", "AppName": "Oldie", "InstallLocation": str(self.base / "Old"),
             "bIsIncompleteInstall": False}), encoding="utf-8")
        (self.manifests / "y.item").write_text(json.dumps(
            {"DisplayName": "Partial", "AppName": "Part", "bIsIncompleteInstall": True}), encoding="utf-8")

    def scan(self, names=None):
        return epic.games(app_data=self.app_data, manifests=[self.manifests], names=names or {})["epic"]

    def test_both_layouts_last_complete_line_wins(self):
        games = self.scan({epic._norm(self.base / "Golf"): "WHAT THE GOLF?"})
        self.assertEqual([g.title for g in games], ["Old Game", "WHAT THE GOLF?"])

    def test_name_falls_back_to_folder(self):
        self.assertIn("Golf", [g.title for g in self.scan()])

    def test_launch_uris(self):
        by_key = {g.key: g for g in self.scan()}
        self.assertEqual(by_key["epic:Stork"].uri,
                         "com.epicgames.launcher://apps/ns1%3Ait1%3AStork?action=launch&silent=true")
        self.assertEqual(by_key["epic:Oldie"].uri,
                         "com.epicgames.launcher://apps/Oldie?action=launch&silent=true")
        self.assertTrue(launcher.is_uri(launcher.plan(None, by_key["epic:Stork"])))

    def test_uninstall_string_pattern(self):
        s = ('"C:\\Epic\\EpicGamesLauncher.exe" "com.epicgames.launcher://apps/'
             'ns:it:Coley?action=uninstall"')
        self.assertEqual(epic.URI_IDS.search(s).group(1), "ns:it:Coley")

    def test_nothing_installed(self):
        self.assertEqual(epic.games(app_data=self.base / "none", manifests=[], names={}), {})


class MinecraftTests(unittest.TestCase):
    def test_store_package_first(self):
        self.assertEqual(minecraft.find("win32", store=lambda: True), minecraft.AUMID)
        self.assertTrue(minecraft.AUMID.endswith("Microsoft.4297127D64EC6_8wekyb3d8bbwe!Minecraft"))

    def test_xbox_folder_then_none(self):
        xbox = minecraft.exe_candidates()[0]
        self.assertEqual(minecraft.find("win32", store=lambda: False, exists=lambda p: p == xbox), str(xbox))
        self.assertIsNone(minecraft.find("win32", store=lambda: False, exists=lambda p: False))
        self.assertIsNone(minecraft.find("linux"))

    def test_one_shelf_item(self):
        g = minecraft.games(platform="win32", store=lambda: True)["minecraft"][0]
        self.assertEqual((g.title, g.uri), ("Minecraft", minecraft.AUMID))


if __name__ == "__main__":
    unittest.main()
