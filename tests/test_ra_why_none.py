"""Why a game has no RetroAchievements: the in-game Achievements tab says so (owner 2026-12-18: Mario vs. Donkey Kong (USA) showed
"No achievements" because RA supports only the Europe file). ra_progress.why_none, the GetGameHashes names, extras._why_none."""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from cartshelf import ra_progress as ra
from cartshelf.ingame import extras, kit

KEY = "k" * 32
EUROPE = "Mario vs. Donkey Kong (Europe) (En,Fr,De,Es,It).gba"


def md5(b: bytes) -> str:
    return hashlib.md5(b).hexdigest()


class Net:
    """GetGameList for GBA (5) and GetGameHashes, as the docs show them."""

    def __init__(self, supported: bytes):
        self.calls = []
        self.list = [{"ID": 529, "Title": "Mario vs. Donkey Kong", "NumAchievements": 34, "Hashes": [md5(supported)]},
                     {"ID": 9999, "Title": "~Hack~ Mario vs. Wario", "NumAchievements": 5, "Hashes": ["0" * 32]}]

    def __call__(self, url):
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        endpoint = urlsplit(url).path.rsplit("/", 1)[-1][4:-4]
        self.calls.append(endpoint)
        if endpoint == "GetGameList":
            return 200, json.dumps(self.list if q["i"] == "5" else []).encode(), {}
        if endpoint == "GetGameHashes" and q["i"] == "529":
            return 200, json.dumps({"Results": [{"MD5": "a" * 32, "Name": EUROPE, "Labels": ["nointro"], "PatchUrl": None}]}).encode(), {}
        if endpoint == "GetUserCompletionProgress":
            return 200, json.dumps({"Count": 0, "Total": 0, "Results": []}).encode(), {}
        return 404, b"", {}


def game(key, path, sid, title):
    return SimpleNamespace(key=key, path=path, system=SimpleNamespace(id=sid), title=title)


class WhyNone(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        ra.activate(None)

    def tearDown(self):
        ra.activate(None)
        self.tmp.cleanup()

    def rom(self, name: str, data: bytes) -> Path:
        p = self.dir / name
        p.write_bytes(data)
        return p

    def run_job(self, games, net):
        progress = ra.RAProgress(ra.RAStore(self.dir), "Player1")
        client = ra.RAClient("Player1", KEY, get=net, sleep=lambda s: None, min_interval=0)
        job = ra.ProgressJob(games, progress, client, pause_s=0, file_pause_s=0)
        job.run()
        return progress, job

    def test_title_key(self):
        self.assertEqual(ra.title_key("Mario vs. Donkey Kong (USA, Australia)"), ra.title_key("Mario vs. Donkey Kong"))
        self.assertEqual(ra.title_key("Legend of Zelda, The - The Minish Cap (Europe)"),
                         ra.title_key("Legend of Zelda, The: The Minish Cap"))
        self.assertNotEqual(ra.title_key("Mario vs. Donkey Kong"), ra.title_key("Mario vs. Donkey Kong 2"))

    def test_wrong_version_names_the_supported_file(self):
        usa = self.rom("Mario vs. Donkey Kong (USA, Australia).gba", b"usa rom")
        other = self.rom("Homebrew Thing (World).gba", b"homebrew")
        net = Net(supported=b"europe rom")
        games = [game("gba:usa", usa, "gba", "Mario vs. Donkey Kong"), game("gba:hb", other, "gba", "Homebrew Thing")]
        progress, job = self.run_job(games, net)
        self.assertEqual(job.errors, [])
        self.assertEqual(net.calls.count("GetGameHashes"), 1)
        why = progress.why_none("gba:usa", "gba", usa, "Mario vs. Donkey Kong")
        self.assertEqual(why, {"status": "wrong_version", "ra_id": 529, "versions": [EUROPE[:-4]]})
        self.assertEqual(progress.why_none("gba:hb", "gba", other, "Homebrew Thing")["status"], "no_set")
        # a second run inside a week asks RA again for nothing
        net.calls.clear()
        self.run_job(games, net)
        self.assertNotIn("GetGameHashes", net.calls)

    def test_matched_pending_and_no_list(self):
        eu = self.rom(EUROPE, b"europe rom")
        progress, _ = self.run_job([game("gba:eu", eu, "gba", "Mario vs. Donkey Kong")], Net(supported=b"europe rom"))
        self.assertEqual(progress.why_none("gba:eu", "gba", eu, "x")["status"], "matched")
        self.assertEqual(progress.why_none("gba:new", "gba", eu, "x")["status"], "pending")
        nes = self.rom("Thing.nes", b"NES\x1a" + b"\0" * 12 + b"prg")
        progress, _ = self.run_job([game("nes:t", nes, "nes", "Thing")], Net(supported=b"x"))
        self.assertEqual(progress.why_none("nes:t", "nes", nes, "Thing")["status"], "no_list")   # (RA's NES list: empty here)

    def test_hash_names_answer_shapes(self):
        client = ra.RAClient("Player1", KEY, get=lambda url: (200, json.dumps({"results": [
            {"md5": "b" * 32, "name": "Game (USA).sfc"}, {"md5": "c" * 32, "name": "Game (Europe) [T-En by X v1.0]"}]}).encode(), {}),
            sleep=lambda s: None, min_interval=0)
        self.assertEqual(ra.fetch_game_hashes(client, 1), ["Game (Europe) [T-En by X v1.0]", "Game (USA)"])


class TabLine(unittest.TestCase):
    def app(self):
        return SimpleNamespace(cfg=SimpleNamespace(data_dir="/nonexistent"))

    def ach(self, why):
        active = SimpleNamespace(ra_id=lambda key: None, why_none=lambda *a: why)
        with mock.patch.object(ra, "_active", active):
            return extras.achievements(self.app(), game("gba:usa", "/r/x.gba", "gba", "X"))

    def test_lines(self):
        got = self.ach({"status": "wrong_version", "ra_id": 529, "versions": [EUROPE[:-4]]})
        self.assertEqual((got["source"], got["status"]), ("ra_why", "wrong_version"))
        self.assertTrue(got["words"].endswith("Achievements work with: " + EUROPE[:-4]))
        got = self.ach({"status": "wrong_version", "ra_id": 529, "versions": []})
        self.assertEqual(got["words"], kit.WHY_WORDS["wrong_version"])
        self.assertEqual(kit.ach_status(got), "none")                 # (no game.kit line: the old words, never a blank tab)
        self.assertEqual(self.ach({"status": "unsupported"})["words"], kit.WHY_WORDS["cant_check"])
        self.assertEqual(self.ach({"status": "pending"})["status"], "not_checked")
        self.assertEqual(self.ach({"status": "no_list"})["status"], "no_list")
        self.assertIsNone(self.ach({"status": "no_set"}))          # truly none on RA: "No achievements for this game."
        self.assertEqual(kit.ach_status(None), "none")

    def test_more_than_two_versions(self):
        words = kit.wrong_version_words(["A (Europe)", "A (Japan)", "A (Korea)"])
        self.assertTrue(words.endswith("A (Europe) or A (Japan) (and 1 more)"))

    def test_the_line_goes_into_game_kit_and_onto_the_tab(self):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame
        pygame.init()
        with tempfile.TemporaryDirectory() as d:
            ach = {"source": "ra_why", "items": [], "status": "wrong_version", "words": kit.wrong_version_words([EUROPE[:-4]])}
            kit.prepare(d, "Mario vs. Donkey Kong", "", {"ach": ach})
            gkit = kit.load(kit.file(d, kit.GAME_KIT))
            self.assertIn("ach_words", gkit)
            w, h, _ = gkit["ach_words"]
            self.assertGreater(h, 22 * 2)                              # three lines, not cut at two


if __name__ == "__main__":
    unittest.main()
