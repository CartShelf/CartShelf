"""pc/riot.py (owner, 2026-11-25): Riot's games from two of its files, made up here; nothing of this PC, no process, no window of Riot's is looked at."""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import launcher, pc, romdelete, shapes, systems
from cartshelf.pc import riot


class Riot(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        p = mock.patch.dict(os.environ, {"ProgramData": str(self.base / "pd"), "APPDATA": str(self.base / "ad")})
        p.start()
        self.addCleanup(p.stop)
        self.root = self.base / "pd" / "Riot Games"

    def put(self, rel, text="") -> Path:
        p = self.base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def client(self):
        exe = self.put("C/Riot Games/Riot Client/RiotClientServices.exe")
        self.put("pd/Riot Games/RiotClientInstalls.json", json.dumps({"associated_client": {}, "rc_default": str(exe), "rc_live": str(exe)}))
        return exe

    def game(self, product="valorant", patch="live", name="VALORANT", shortcut=True, extra=""):
        where = self.base / "C" / "Riot Games" / product / patch
        where.mkdir(parents=True, exist_ok=True)
        self.put(f"pd/Riot Games/Metadata/{product}.{patch}/{product}.{patch}.product_settings.yaml",
                 f'locale_data:\n  available_locales:\n  - en_US\nproduct_install_full_path: "{where.as_posix()}"\nproduct_install_root: "C:/Riot Games"\n'
                 f'shortcut_name: {name}.lnk\nshould_repair: false\n{extra}')
        if shortcut:
            self.put(f"pd/Microsoft/Windows/Start Menu/Programs/Riot Games/{name}.lnk")
        return where

    def test_none_without_the_client(self):
        self.game()
        self.assertEqual((riot.games(), riot.launcher_installed()), ({}, False))
        notes = self.put("x/notes.txt")
        for odd in ("{", "[]", '{"rc_live": 7}', '{"rc_live": "D:/gone/RiotClientServices.exe"}', json.dumps({"rc_live": str(notes)})):
            self.put("pd/Riot Games/RiotClientInstalls.json", odd)
            self.assertIsNone(riot.client(), odd)

    def test_the_live_client_first(self):
        old, live = self.put("old/RiotClientServices.exe"), self.put("new/RiotClientServices.exe")
        self.put("pd/Riot Games/RiotClientInstalls.json", json.dumps({"rc_default": str(old), "rc_live": str(live)}))
        self.assertEqual(riot.client(), live)
        self.put("pd/Riot Games/RiotClientInstalls.json", json.dumps({"rc_default": str(old), "rc_live": str(self.base / "gone.exe")}))
        self.assertEqual(riot.client(), old)
        other = self.put("new/cmd.exe")
        for odd in (str(other), str(live) + ".exe", str(live).replace("RiotClientServices", "RiotClientServices2")):
            self.put("pd/Riot Games/RiotClientInstalls.json", json.dumps({"rc_live": odd}))
            self.assertIsNone(riot.client(), odd)
        self.put("pd/Riot Games/RiotClientInstalls.json", json.dumps({"rc_live": str(live).replace("RiotClientServices", "riotclientservices")}))
        self.assertIsNotNone(riot.client())                                                # (Windows' names: any case)

    def test_its_games(self):
        self.client()
        where = self.game()
        self.put("pd/Riot Games/Metadata/Riot Client/x.txt")                     # the client itself: no settings file
        self.game("league_of_legends", "live", "League of Legends", shortcut=False)
        self.put("pd/Riot Games/Metadata/bacon.live/bacon.live.product_settings.yaml", 'product_install_full_path: "D:/gone"\n')
        self.put("pd/Riot Games/Metadata/odd name/odd name.product_settings.yaml", 'product_install_full_path: "C:/"\n')
        self.put("pd/Riot Games/Metadata/riot_client.live/riot_client.live.product_settings.yaml", "shortcut_name: Riot Client.lnk\n")
        self.put("pd/Microsoft/Windows/Start Menu/Programs/Riot Games/Riot Client.lnk")
        league = self.base / "C" / "Riot Games" / "league_of_legends" / "live"
        self.assertEqual([(g["product"], g["patchline"], g["name"], g["dir"]) for g in riot.installed()],
                         [("league_of_legends", "live", "League of Legends", league), ("valorant", "live", "VALORANT", where)])
        got = riot.games()["riot"]
        self.assertEqual([(g.title, g.key, g.path, g.uri) for g in got], [("VALORANT", "riot:valorant.live", where, "riot:valorant.live")])
        self.assertTrue(riot.launcher_installed())
        self.assertEqual(launcher.link_owner(got[0].uri), "the Riot Client")

    def test_a_shortcut_name_is_only_a_name(self):
        self.client()
        self.put("pd/Microsoft/Windows/Start Menu/Programs/Riot Games/VALORANT.lnk")
        self.put("elsewhere.lnk")
        self.put("pd/Microsoft/Windows/Start Menu/Programs/sub/x.lnk")
        for bad in ("..\\..\\..\\..\\..\\elsewhere", "../../../../../elsewhere", "sub\\x", "sub/x", "C:x", "..", ".", "a\tb", "a\x00b", "VALORANT ", "VALORANT.",
                    "a|b", "a*", "x" * 121, ""):
            self.assertEqual(riot.plain_name(bad), "", bad)
            self.assertIsNone(riot.shortcut(bad), bad)
        for good in ("VALORANT", "League of Legends", "Legends of Runeterra", "2XKO", "Spiele Ü"):
            self.assertEqual(riot.plain_name(good), good)
        self.assertTrue(riot.shortcut("VALORANT"))
        (self.base / "pd/Microsoft/Windows/Start Menu/Programs/Riot Games/VALORANT.lnk").unlink()
        where = self.game(name="../../../../../../elsewhere", shortcut=False)
        self.assertEqual([g["name"] for g in riot.installed()], ["Valorant"])            # the folder's own name instead
        self.assertEqual(riot.games(), {})                                                # and no shortcut of that name: not listed
        self.assertTrue(where.is_dir())

    @unittest.skipUnless(os.name == "nt", "a junction: Windows")
    def test_a_riot_games_folder_that_leads_out(self):
        import _winapi
        self.client()
        self.game(shortcut=False)
        self.put("outside/VALORANT.lnk")
        (self.base / "pd/Microsoft/Windows/Start Menu/Programs").mkdir(parents=True)
        _winapi.CreateJunction(str(self.base / "outside"), str(self.base / "pd/Microsoft/Windows/Start Menu/Programs/Riot Games"))
        self.assertIsNone(riot.shortcut("VALORANT"))
        self.assertEqual(riot.games(), {})

    def test_only_two_lines_are_kept(self):
        self.client()
        self.game(extra="secret_token: abc\nproduct_install_full_path: \"D:/elsewhere\"\n")
        p = self.root / "Metadata" / "valorant.live" / "valorant.live.product_settings.yaml"
        got = riot._settings(p)
        self.assertEqual(sorted(got), ["product_install_full_path", "shortcut_name"])
        self.assertNotIn("elsewhere", got["product_install_full_path"])                  # the first one counts
        self.assertEqual(riot._settings(self.base / "none.yaml"), {})

    def test_nothing_else_is_opened(self):
        self.client()
        self.game()
        self.put("pd/Riot Games/Metadata/valorant.live/valorant.live.db", "x")
        self.put("pd/Riot Games/machine.cfg", "x")
        opened, real = [], open
        me = threading.get_ident()           # this test's own opens (another test's leftover thread may read meanwhile: 2026-12-02)

        def watch(f, *a, **k):
            if threading.get_ident() == me:
                opened.append(Path(f).name)
            return real(f, *a, **k)

        def read_text(p, *a, **k):
            if threading.get_ident() == me:
                opened.append(p.name)
            with real(p, encoding="utf-8") as fh:
                return fh.read()
        with mock.patch("builtins.open", watch), mock.patch.object(Path, "read_text", read_text):
            riot.games()
        self.assertEqual(sorted(set(opened)), ["RiotClientInstalls.json", "valorant.live.product_settings.yaml"])

    def test_a_shelf_like_epic_s(self):
        sysm = next(s for s in systems.PC_SYSTEMS if s.id == "riot")
        self.assertEqual((sysm.extensions, sysm.media), ((), "port"))
        self.assertIn("riot", shapes.FLEXIBLE)
        self.assertIn("riot", romdelete.NO_ROMS)
        self.assertNotIn("riot", [s.id for s in systems.SYSTEMS])                # never on the handheld
        self.assertNotIn("riot", [s.id for s in systems.for_build("android")])
        with mock.patch.object(riot, "launcher_installed", return_value=False):
            self.assertNotIn("riot", pc.installed_launchers())
        with mock.patch.object(pc, "_DATA", [None]), mock.patch.object(pc, "_CFG", [None], create=True):
            self.assertIn(riot.games, pc.sources())

    def test_started_as_the_client_with_its_two_arguments(self):
        """UI's review: never the shortcut (one of the same name could point anywhere), always the client from RiotClientInstalls.json."""
        exe = self.client()
        self.game()
        g = riot.games()["riot"][0]
        self.assertEqual(launcher.plan(None, g), [launcher.OPEN_URI, g.uri])
        with mock.patch("os.startfile", create=True) as opened, mock.patch("subprocess.Popen", side_effect=AssertionError("a process")):
            self.assertEqual(launcher.open_uri(g.uri, platform="win32"), (True, ""))
        opened.assert_called_once_with(str(exe), "open", "--launch-product=valorant --launch-patchline=live", str(exe.parent))
        self.assertNotIn(".lnk", repr(opened.call_args))

    def test_not_started_when_anything_is_off(self):
        self.client()
        for uri in ("riot:valorant", "riot:val orant.live", "riot:valorant.live --x", "riot:a.b.c", "riot:", "riot:valorant.live\n"):
            with mock.patch("os.startfile", create=True) as opened:
                self.assertFalse(launcher.open_uri(uri, platform="win32")[0], uri)
            opened.assert_not_called()
        (self.root / "RiotClientInstalls.json").unlink()                                     # the client went away since the scan
        with mock.patch("os.startfile", create=True) as opened:
            self.assertEqual(launcher.open_uri("riot:valorant.live", platform="win32"), (False, "Couldn't start it: is the Riot Client still installed?"))
        opened.assert_not_called()
        self.client()
        with mock.patch("os.startfile", create=True, side_effect=OSError("no")):
            self.assertEqual(launcher.open_uri("riot:valorant.live", platform="win32"), (False, "Couldn't start the Riot Client: is it still installed?"))
        self.assertIsNone(riot.command("steam://rungameid/1"))
        self.assertIsNone(riot.command("epic:valorant.live"))
        self.assertEqual(riot.command("RIOT:Valorant.Live")[1], "--launch-product=valorant --launch-patchline=live")


if __name__ == "__main__":
    unittest.main()
