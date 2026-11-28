"""Scrape Helper: the user's own game names (CartShelf's About this game > Name, state.json "names") are what it searches
for (owner, 2026-11-25). Fake sources only; state.json is only read."""
import json
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["CARTSHELF_NO_ESDE"] = "1"

from cartshelf import scraper  # noqa: E402
from scrapehelper import cards, choose, covers, jobs, match, names  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        def refuse(*a, **k):
            raise AssertionError("a test tried the network")
        for p in (mock.patch.object(socket, "create_connection", refuse), mock.patch.object(socket.socket, "connect", refuse)):
            p.start()
            self.addCleanup(p.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"CARTSHELF_HELPER_HOME": str(self.root / "home")})
        env.start()
        self.addCleanup(env.stop)
        self.card = cards.Card(self.root / "card")
        self.card.data.mkdir(parents=True)
        for rel in ("gba/Moss Keeper (Hard Mode v2).gba", "gba/Tin Parade.gba", "ports/TMNTSR.sh"):
            p = self.card.roms / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"x")
        self.state = self.card.data / "state.json"

    def write_state(self, names_, bom=False):
        raw = json.dumps({"favorites": [], "names": names_}).encode("utf-8")
        self.state.write_bytes((b"\xef\xbb\xbf" if bom else b"") + raw)


class LoadTests(Base):
    def test_names_from_state_json_even_with_a_mark_before_the_text(self):
        self.write_state({"gba:Tin Parade.gba": "Tin Parade Deluxe", "gba:x": "", "gba:y": 5}, bom=True)
        self.assertEqual(names.load(self.card), {"gba:Tin Parade.gba": "Tin Parade Deluxe"})

    def test_no_names_when_missing_damaged_or_odd(self):
        self.assertEqual(names.load(self.card), {})
        for raw in (b"{", b"[1]", b'{"names": [1, 2]}', b'{"names": "x"}'):
            self.state.write_bytes(raw)
            self.assertEqual(names.load(self.card), {}, raw)

    def test_state_json_is_never_written(self):
        self.write_state({"gba:Tin Parade.gba": "Tin Parade Deluxe"})
        before = (self.state.read_bytes(), self.state.stat().st_mtime_ns)
        choose.rows(self.card, every=True)
        covers.games_for(self.card, ["gba"])
        jobs.port_games(self.card)
        self.assertEqual((self.state.read_bytes(), self.state.stat().st_mtime_ns), before)


class SearchTests(Base):
    def test_the_users_name_is_searched_first_and_sure_also_for_a_hack(self):
        qs = match.queries("gba", "Moss Keeper (Hard Mode v2)", named="Moss Keeper Hard")
        self.assertEqual(qs[0], match.Query("Moss Keeper Hard", "own", True))
        self.assertFalse(any(q.sure for q in qs[1:]))

    def test_every_job_sees_the_users_names(self):
        self.write_state({"gba:Tin Parade.gba": "Brass Band Parade", "ports:TMNTSR.sh": "Turtles Shredder's Revenge"})
        self.assertIn(("TMNTSR", "Turtles Shredder's Revenge"), jobs.port_games(self.card))
        titles = {g.path.name: g.title for g in covers.games_for(self.card, ["gba"])}
        self.assertEqual(titles["Tin Parade.gba"], "Brass Band Parade")
        self.assertEqual(titles["Moss Keeper (Hard Mode v2).gba"], "Moss Keeper")      # no name: CartShelf's own title
        rows = {r.game.path.name: r.title for r in choose.rows(self.card, every=True)}
        self.assertEqual(rows["Tin Parade.gba"], "Brass Band Parade")
        self.assertEqual(rows["Moss Keeper (Hard Mode v2).gba"], "Moss Keeper (Hard Mode v2)")
        self.assertEqual(jobs.search_name("TMNTSR", "Turtles Shredder's Revenge"), "Turtles Shredder's Revenge")

    def test_thegamesdb_is_asked_for_the_users_name(self):
        self.write_state({"gba:Tin Parade.gba": "Brass Band Parade"})
        asked = []

        def get(url):
            asked.append(url)
            return (200, b'{"data": {"games": []}}') if "thegamesdb" in url else (404, b"")
        job = jobs.RetroJob(self.card, scraper.Accounts(tgdb_key="k"), systems=["gba"], pause=0, get=get, ffmpeg="")
        job.run()
        tgdb = [u for u in asked if "ByGameName" in u]
        self.assertTrue(any("Brass+Band+Parade" in u or "Brass%20Band%20Parade" in u for u in tgdb), tgdb)
        self.assertFalse(any("name=Tin+Parade&" in u for u in tgdb))
        # files are still named by the ROM file, never by the user's name
        self.assertFalse(list(self.card.data.rglob("Brass*")))


if __name__ == "__main__":
    unittest.main()
