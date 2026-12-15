"""cartshelf/port_achievements.py (2026-12-01): the per-port file, add-only merge, rarity bands, StS2's own list.
Made-up data only."""
import json
import tempfile
import unittest
from pathlib import Path

from cartshelf import port_achievements as pa


class RarityTests(unittest.TestCase):
    def test_band_edges(self):
        cases = {100: "Common", 50: "Common", 49.9: "Uncommon", 25: "Uncommon", 24.9: "Rare", 15: "Rare",
                 14.9: "Rare", 10: "Rare", 9.9: "Very rare", 5: "Very rare", 4.9: "Super rare", 2: "Super rare",
                 1.9: "Super rare", 0: "Super rare"}
        for p, word in cases.items():
            self.assertEqual(pa.rarity(p)[0], word, p)

    def test_colours_follow_ra_bands_rarest_last(self):
        self.assertEqual(pa.rarity(62.4)[1], (0x4E, 0x96, 0xF5))      # blue
        self.assertEqual(pa.rarity(12.0)[1], (0xF6, 0xB2, 0x28))      # amber
        self.assertEqual(pa.rarity(3.0)[1], (0xF0, 0x48, 0x40))       # red
        self.assertEqual(pa.rarity(1.1)[1], (0xE8, 0x4A, 0xB2))       # magenta
        self.assertEqual(len({c for _, _, c in pa.RARITY}), 7)

    def test_unknown_is_silver(self):
        for v in (None, "", "x", float("nan"), -1):
            self.assertEqual(pa.rarity(v), ("", pa.UNKNOWN))


class FileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name, "game", pa.FILE)

    def test_missing_or_damaged_file_is_empty(self):
        self.assertEqual(pa.load(self.path)["earned"], {})
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(pa.load(self.path)["list"], [])

    def test_round_trip_keeps_unknown_keys_and_cleans_bad_ones(self):
        d = pa.empty("Made Up", 123)
        d["future"] = {"x": 1}
        d["earned"] = {"a": {"t": "12", "where": "moon"}, 5: {"t": 1}}
        d["list"] = [{"api": "a", "title": "A"}, {"title": "no api"}, "junk"]
        pa.save(self.path, d)
        back = pa.load(self.path)
        self.assertEqual(back["future"], {"x": 1})
        self.assertEqual(back["earned"], {"a": {"t": 12, "where": "sp"}})
        self.assertEqual([a["api"] for a in back["list"]], ["a"])
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])           # no half file left behind

    def test_add_earned_is_add_only_and_earliest_wins(self):
        d = pa.empty()
        self.assertEqual(pa.add_earned(d, {"a": 200, "b": 0}, "sp"), 2)
        self.assertEqual(pa.add_earned(d, {"a": 100, "c": 50}, "steam"), 1)    # a: earlier on Steam
        self.assertEqual(d["earned"]["a"], {"t": 100, "where": "steam"})
        pa.add_earned(d, {"a": 300}, "sp")                                       # later: ignored
        self.assertEqual(d["earned"]["a"], {"t": 100, "where": "steam"})
        pa.add_earned(d, {"b": 70}, "steam")                                     # a real time beats "unknown"
        self.assertEqual(d["earned"]["b"], {"t": 70, "where": "steam"})
        pa.add_earned(d, {}, "steam")
        self.assertEqual(set(d["earned"]), {"a", "b", "c"})                      # nothing ever removed
        with self.assertRaises(ValueError):
            pa.add_earned(d, {"x": 1}, "web")

    def test_rows_and_counts(self):
        d = pa.empty()
        pa.set_list(d, [{"api": "a", "title": "Alpha", "desc": "First"}, {"api": "b", "title": "Beta"}])
        pa.add_earned(d, {"a": 10, "zz": 20}, "sp")
        pa.set_rarity(d, {"a": 62.4, "b": 1.1}, "2026-12-01")
        r = pa.rows(d)
        self.assertEqual([x["api"] for x in r], ["a", "b", "zz"])              # game's order, unknown unlocks last
        self.assertEqual((r[0]["t"], r[0]["where"], r[0]["pct"]), (10, "sp", 62.4))
        self.assertIsNone(r[1]["t"])
        self.assertEqual(r[2]["title"], "zz")
        self.assertEqual(pa.counts(d), (2, 3))
        self.assertEqual(d["pct_date"], "2026-12-01")

    def test_new_list_and_rarity_replace_but_keep_unlocks(self):
        d = pa.empty()
        pa.add_earned(d, {"a": 10}, "sp")
        pa.set_list(d, [{"api": "a"}])
        pa.set_rarity(d, {"a": 5.0}, "2026-01-01")
        pa.set_list(d, [{"api": "b"}])
        pa.set_rarity(d, {"b": 9.0}, "2026-12-01")
        self.assertEqual(d["pct"], {"b": 9.0})
        self.assertIn("a", d["earned"])


class Sts2Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.conf = Path(tmp.name, "conf")
        self.base = self.conf / "SlayTheSpire2" / "steam" / pa.STS2_STUB_ID

    def save(self, profile, items):
        p = self.base / profile / "saves" / "progress.save"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"unlocked_achievements": items, "other": 1}), encoding="utf-8")

    def test_union_over_profiles_both_shapes(self):
        self.save("profile1", ["IRONCLAD_WIN", {"achievement": "NO_RELIC_WIN", "unlock_time": 500}])
        self.save("profile2", [{"achievement": "NO_RELIC_WIN", "unlock_time": 300}, {"id": "SILENT_WIN"}, 7])
        got = pa.sts2_unlocked(self.conf)
        self.assertEqual(got, {"IRONCLAD_WIN": 0, "NO_RELIC_WIN": 300, "SILENT_WIN": 0})

    def test_no_save_or_damaged_save(self):
        self.assertEqual(pa.sts2_unlocked(self.conf), {})
        p = self.base / "profile1" / "saves" / "progress.save"
        p.parent.mkdir(parents=True)
        p.write_text("{", encoding="utf-8")
        self.assertEqual(pa.sts2_unlocked(self.conf), {})

    def test_load_port_adds_the_games_own_list(self):
        roms = self.conf.parent / "roms"
        folder = roms / "ports" / "sts2"
        self.base =folder / "conf" / "SlayTheSpire2" / "steam" / pa.STS2_STUB_ID
        self.save("profile1", ["IRONCLAD_WIN"])
        data = pa.load_port(roms, "Slay the Spire 2.sh")
        self.assertEqual(data["earned"], {"IRONCLAD_WIN": {"t": 0, "where": "sp"}})
        self.assertIsNone(pa.load_port(roms, "Someone Else.sh"))


class NoNetworkTests(unittest.TestCase):
    def test_the_sp_module_has_no_network_code(self):
        src = Path(pa.__file__).read_text(encoding="utf-8")
        for word in ("urllib", "http", "socket", "requests"):
            self.assertNotIn("import " + word, src)
            self.assertNotIn("from " + word, src)


if __name__ == "__main__":
    unittest.main()
