"""CartShelf Helper's achievements parts (2026-12-01): Steam's local stats files, rarity, pictures, saves, port
matching and the import. Every Steam file here is MADE UP by a small KeyValues writer; the account number in the
fake file names is a dummy, and the tests check it never leaves the reader."""
import builtins
import datetime
import io
import json
import logging
import os
import struct
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from cartshelf import port_achievements as pa
from scrapehelper import achicons, achimport, portmatch, rarity, saves, steamstats

ACCOUNT = "99887766"          # dummy; must never come back out
APP = 2835570


def kv(d: dict) -> bytes:
    """Binary KeyValues writer (the format Steam uses in appcache/stats)."""
    out = b""
    for k, v in d.items():
        key = str(k).encode() + b"\0"
        if isinstance(v, dict):
            out += b"\x00" + key + kv(v)
        elif isinstance(v, str):
            out += b"\x01" + key + v.encode() + b"\0"
        elif isinstance(v, float):
            out += b"\x03" + key + struct.pack("<f", v)
        else:
            out += b"\x02" + key + struct.pack("<i", v - (1 << 32) if v >= 1 << 31 else v)   # int32, as Steam stores it
    return out + b"\x08"


def ach(name, title, desc, icon="a" * 40 + ".jpg"):
    return {"name": name, "display": {"name": {"english": title, "token": "T"}, "desc": {"english": desc},
                                      "hidden": "0", "icon": icon, "icon_gray": "b" * 40 + ".jpg"}}


def make_steam(root: Path, earned_bits=(3, 5), times=None):
    stats = root / "appcache" / "stats"
    stats.mkdir(parents=True, exist_ok=True)
    schema = {str(APP): {"stats": {"1": {"type": "INT", "name": "a_stat"},       # a plain stat: skipped
                                   "2": {"type": "ACHIEVEMENTS", "bits": {
                                       "3": ach("ach1", "First", "Do one"), "4": ach("ach2", "Second", "Do two"),
                                       "5": ach("ach3", "Third", "Do three", icon="c" * 40 + ".jpg")}}},
                         "version": 4, "gamename": "Made Up Roulette"}}
    (stats / f"UserGameStatsSchema_{APP}.bin").write_bytes(kv(schema))
    bits = sum(1 << b for b in earned_bits)
    user = {"cache": {"crc": 1, "PendingChanges": 0,
                      "2": {"data": bits, "AchievementTimes": {str(b): t for b, t in (times or {3: 1000, 5: 2000}).items()}}}}
    (stats / f"UserGameStats_{ACCOUNT}_{APP}.bin").write_bytes(kv(user))
    # decoys: another game's files must never be opened
    (stats / "UserGameStatsSchema_111.bin").write_bytes(kv({"111": {"gamename": "Other Game", "stats": {}}}))
    (stats / f"UserGameStats_{ACCOUNT}_111.bin").write_bytes(b"DECOY")
    return stats


class SteamStatsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name, "Steam")
        self.stats = make_steam(self.root)

    def test_schema_in_game_order_without_plain_stats(self):
        s = steamstats.schema(self.root, APP)
        self.assertEqual(s["game"], "Made Up Roulette")
        self.assertEqual([r["api"] for r in s["list"]], ["ach1", "ach2", "ach3"])
        self.assertEqual((s["list"][0]["title"], s["list"][0]["desc"], s["list"][0]["bit"]), ("First", "Do one", 3))
        self.assertFalse(s["list"][0]["hidden"])

    def test_unlocks_from_the_bit_field_and_times(self):
        self.assertEqual(steamstats.user_unlocks(self.root, APP), {"ach1": 1000, "ach3": 2000})

    def test_negative_int32_bit_field(self):
        make_steam(self.root, earned_bits=(3, 31), times={3: 5})
        rows = [{"api": "x", "block": "2", "bit": 31}, {"api": "y", "block": "2", "bit": 3}]
        self.assertEqual(steamstats.user_unlocks(self.root, APP, rows), {"x": 0, "y": 5})

    def test_only_this_games_files_are_opened(self):
        opened = []
        real = builtins.open

        def spy(file, *a, **k):
            opened.append(str(file))
            return real(file, *a, **k)
        builtins.open = spy
        try:
            steamstats.user_unlocks(self.root, APP)
        finally:
            builtins.open = real
        self.assertTrue(opened)
        self.assertTrue(all(f"_{APP}.bin" in f for f in opened), opened)

    def test_account_number_never_leaves_the_reader(self):
        with self.assertLogs("scrapehelper.steamstats", level="INFO") as logs:
            got = steamstats.user_unlocks(self.root, APP)
            (self.stats / f"UserGameStats_{ACCOUNT}_{APP}.bin").write_bytes(b"\x00broken")
            steamstats.user_unlocks(self.root, APP)
        self.assertNotIn(ACCOUNT, repr(got))
        self.assertNotIn(ACCOUNT, "\n".join(logs.output))

    def test_newest_account_file_wins(self):
        other = self.stats / f"UserGameStats_11111111_{APP}.bin"
        other.write_bytes(kv({"cache": {"2": {"data": 1 << 4, "AchievementTimes": {"4": 77}}}}))
        future = time.time() + 100
        os.utime(other, (future, future))
        self.assertEqual(steamstats.user_unlocks(self.root, APP), {"ach2": 77})

    def test_missing_files(self):
        self.assertEqual(steamstats.schema(self.root, 5), {"game": "", "list": []})
        self.assertEqual(steamstats.user_unlocks(self.root, 5), {})
        with self.assertRaises(ValueError):
            steamstats.schema(self.root, "../x")

    def test_bad_data_is_an_error_not_a_guess(self):
        with self.assertRaises(steamstats.KVError):
            steamstats.parse_kv(b"\x09key\x00")
        with self.assertRaises(steamstats.KVError):
            steamstats.parse_kv(b"\x00a\x00\x01b\x00text")

    def test_game_names_from_schema_files_only(self):
        self.assertEqual(steamstats.game_names(self.root), {str(APP): "Made Up Roulette", "111": "Other Game"})


def fake_get(answers):
    calls = []

    def get(url, headers, timeout=30):
        calls.append(url)
        for part, ans in answers.items():
            if part in url:
                if isinstance(ans, Exception):
                    raise ans
                return ans
        return 404, b""
    get.calls = calls
    return get


def jpeg(size=(256, 256)) -> bytes:
    import pygame
    s = pygame.Surface(size, 0, 24)
    s.fill((200, 40, 40))
    fd, tmp = tempfile.mkstemp(suffix=".jpg")
    os.close(fd)
    try:
        pygame.image.save(s, tmp)
        return Path(tmp).read_bytes()
    finally:
        os.unlink(tmp)


PCT = json.dumps({"achievementpercentages": {"achievements": [
    {"name": "ach1", "percent": "62.44"}, {"name": "ach3", "percent": 1.1}, {"name": "bad", "percent": "x"},
    {"name": "big", "percent": 140}]}}).encode()


class RarityTests(unittest.TestCase):
    def test_fetch_parses_and_rounds(self):
        get = fake_get({"GetGlobalAchievementPercentagesForApp": (200, PCT)})
        self.assertEqual(rarity.fetch(APP, get=get), {"ach1": 62.4, "ach3": 1.1})
        self.assertEqual(get.calls, [rarity.URL.format(APP)])          # only the game's number goes out

    def test_failures_raise_rarity_error(self):
        for ans in ((500, b""), (200, b"<html>"), (200, b'{"x": 1}'), OSError("down")):
            with self.assertRaises(rarity.RarityError):
                rarity.fetch(APP, get=fake_get({"api.steampowered": ans}))

    def test_is_old(self):
        now = datetime.date(2026, 12, 1)
        self.assertFalse(rarity.is_old("2026-09-10", now))
        self.assertTrue(rarity.is_old("2026-08-01", now))
        self.assertTrue(rarity.is_old("", now))


class PictureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name, "achievements")

    def test_one_file_per_different_picture_shrunk_to_64(self):
        import pygame
        rows = [{"api": "a", "icon": "a" * 40 + ".jpg"}, {"api": "b", "icon": "a" * 40 + ".jpg"},
                {"api": "c", "icon": "../evil.jpg"}]
        get = fake_get({"/" + "a" * 40: (200, jpeg())})
        got = achicons.fetch(APP, rows, self.folder, get=get)
        self.assertEqual(got, {"a": "a" * 12 + ".jpg", "b": "a" * 12 + ".jpg"})
        self.assertEqual(len(get.calls), 1)
        pic = pygame.image.load(str(self.folder / ("a" * 12 + ".jpg")))
        self.assertEqual(pic.get_size(), (64, 64))
        self.assertEqual(achicons.fetch(APP, rows, self.folder, get=fake_get({})), got)   # there: not fetched again

    def test_a_failed_picture_is_skipped(self):
        rows = [{"api": "a", "icon": "a" * 40 + ".jpg"}, {"api": "c", "icon": "c" * 40 + ".jpg"}]
        get = fake_get({"/" + "a" * 40: (200, b"not a picture"), "/" + "c" * 40: (200, jpeg((64, 64)))})
        self.assertEqual(achicons.fetch(APP, rows, self.folder, get=get), {"c": "c" * 12 + ".jpg"})
        self.assertEqual(list(self.folder.glob("*.tmp")), [])


class SaveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.appdata, self.card = base / "AppData", base / "Card"
        self.pc = self.appdata / "SlayTheSpire2" / "steam" / ACCOUNT
        (self.pc / "profile1" / "saves").mkdir(parents=True)
        (self.pc / "profile.save").write_text("pc profile", encoding="utf-8")
        (self.pc / "profile1" / "saves" / "progress.save").write_text("pc progress", encoding="utf-8")
        (self.pc / "settings.save").write_text("pc screen", encoding="utf-8")       # never copied
        self.dst = self.card / "roms" / "ports" / "sts2" / "conf" / "SlayTheSpire2" / "steam" / pa.STS2_STUB_ID
        (self.dst / "profile1" / "saves").mkdir(parents=True)
        (self.dst / "profile.save").write_text("sp profile", encoding="utf-8")
        (self.dst / "profile1" / "saves" / "progress.save").write_text("sp progress", encoding="utf-8")
        (self.dst / "profile2").mkdir()
        (self.dst / "profile2" / "x").write_text("sp only", encoding="utf-8")
        (self.dst / "settings.save").write_text("sp screen", encoding="utf-8")

    def snapshot(self):
        return {str(p.relative_to(self.dst)): p.read_text(encoding="utf-8") for p in self.dst.rglob("*") if p.is_file()}

    def test_copy_backs_up_first_and_undo_restores_exactly(self):
        before = self.snapshot()
        backup = saves.copy(2868840, self.card, self.appdata, now=datetime.datetime(2026, 12, 1, 14, 2))
        self.assertEqual(backup.name, "20261201-140200")
        after = self.snapshot()
        self.assertEqual(after["profile.save"], "pc profile")
        self.assertEqual(after["settings.save"], "sp screen")              # the SP's own screen settings stay
        self.assertNotIn(os.path.join("profile2", "x"), after)
        saves.undo(2868840, self.card, backup)
        self.assertEqual(self.snapshot(), before)

    def test_two_copies_in_the_same_second_keep_both_backups(self):
        now = datetime.datetime(2026, 12, 1, 14, 2)
        a = saves.copy(2868840, self.card, self.appdata, now=now)
        b = saves.copy(2868840, self.card, self.appdata, now=now)
        self.assertNotEqual(a, b)

    def test_card_newer_is_reported(self):
        old = time.time() - 1000
        for p in self.pc.rglob("*"):
            os.utime(p, (old, old))
        st = saves.state(2868840, self.card, self.appdata)
        self.assertTrue(st["card_newer"])
        self.assertGreater(st["pc"], 0)

    def test_no_pc_save(self):
        with self.assertRaises(ValueError):
            saves.copy(2868840, self.card, self.card)
        self.assertEqual(saves.state(APP, self.card, self.appdata)["pc"], 0.0)      # Buckshot: none listed yet

    def test_account_folder_name_not_logged(self):
        with self.assertLogs("scrapehelper.saves", level="INFO") as logs:
            saves.copy(2868840, self.card, self.appdata)
        self.assertNotIn(ACCOUNT, "\n".join(logs.output))


class MatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.card = Path(tmp.name)
        self.ports = self.card / "roms" / "ports"
        self.ports.mkdir(parents=True)

    def port(self, folder, attr, items=("Game.sh",), gameinfo=None):
        d = self.ports / folder
        d.mkdir()
        (d / "port.json").write_text(json.dumps({"version": 4, "items": list(items) + [folder + "/"], "attr": attr}),
                                     encoding="utf-8")
        if gameinfo:
            (d / "gameinfo.xml").write_text(gameinfo, encoding="utf-8")
        return d

    def test_store_link(self):
        d = self.port("isaac", {"title": "Isaac", "store": [{"name": "Steam",
                                "gameurl": "https://store.steampowered.com/app/250900/The_Binding/"}]})
        self.assertEqual(portmatch.match(d, "Game.sh", {}), (250900, "store", []))

    def test_name_exact_likely_and_none(self):
        names = {"10": "Owlboy", "20": "Hades II", "21": "Hades II: Extra", "30": "The Cave", "31": "Cave"}
        d = self.port("owlboy", {"title": "owlboy"})
        self.assertEqual(portmatch.match(d, "Game.sh", names), (10, "name", []))
        d = self.port("hades", {"title": "Hades 2"})
        self.assertEqual(portmatch.match(d, "Game.sh", names), (20, "name", []))
        d = self.port("cave", {"title": "Cave (PC)"})
        self.assertEqual(portmatch.match(d, "Game.sh", names), (None, "likely", [30, 31]))
        d = self.port("nope", {"title": "Unknown Thing"})
        self.assertEqual(portmatch.match(d, "Game.sh", names), (None, "", []))

    def test_v2_port_json_and_gameinfo_title(self):
        d = self.port("old", {}, items=("Old Game.sh",),
                      gameinfo="<gameList><game><path>./Old Game.sh</path><name>Old Game Deluxe</name></game></gameList>")
        self.assertEqual(portmatch.title(d, "Old Game.sh"), "Old Game Deluxe")
        self.assertEqual(portmatch.scripts(d), ["Old Game.sh"])

    def test_saved_pick_and_known_ports_win(self):
        d = self.port("thing", {"title": "Owlboy"})
        pa.save(d / pa.FILE, dict(pa.empty(), steam_appid=777))
        self.assertEqual(portmatch.match(d, "Game.sh", {"10": "Owlboy"}), (777, "saved", []))
        (self.ports / "buckshot").mkdir()
        self.assertEqual(portmatch.match(self.ports / "buckshot", "Buckshot Roulette.sh", {}), (2835570, "known", []))

    def test_list_ports_reads_only(self):
        (self.ports / "buckshot").mkdir()
        self.port("isaac", {"title": "Isaac"}, items=("Isaac.sh",))
        (self.ports / "loose").mkdir()                                   # no port.json: not a PortMaster port
        before = sorted(p for p in self.ports.rglob("*"))
        got = portmatch.list_ports(self.card)
        self.assertEqual([(p["script"], p["folder"].name) for p in got],
                         [("Buckshot Roulette.sh", "buckshot"), ("Isaac.sh", "isaac")])
        self.assertEqual(sorted(p for p in self.ports.rglob("*")), before)


class ImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name, "Steam")
        make_steam(self.root)
        self.folder = Path(tmp.name, "roms", "ports", "buckshot")
        self.folder.mkdir(parents=True)
        self.get = fake_get({"GetGlobalAchievementPercentagesForApp": (200, PCT),
                             "/" + "a" * 40: (200, jpeg()), "/" + "c" * 40: (200, jpeg())})

    def test_import_writes_list_unlocks_rarity_pictures(self):
        pa.save(self.folder / pa.FILE, dict(pa.empty(), earned={"ach2": {"t": 9, "where": "sp"}}))
        got = achimport.import_game(self.folder, APP, self.root, get=self.get, today="2026-12-01")
        self.assertEqual(got, {"total": 3, "steam_earned": 2, "sp_earned": 1, "new": 2, "pct_date": "2026-12-01",
                               "rarity_ok": True, "pictures": 2})
        data = pa.load(self.folder / pa.FILE)
        self.assertEqual(data["game"], "Made Up Roulette")
        self.assertEqual(data["earned"]["ach2"], {"t": 9, "where": "sp"})        # the SP unlock is kept
        self.assertEqual(data["pct"], {"ach1": 62.4, "ach3": 1.1})
        self.assertEqual(data["list"][2]["icon"], "c" * 12 + ".jpg")
        self.assertNotIn(ACCOUNT, (self.folder / pa.FILE).read_text(encoding="utf-8"))

    def test_rarity_failure_keeps_the_old_snapshot(self):
        achimport.import_game(self.folder, APP, self.root, get=self.get, today="2026-09-01")
        down = fake_get({"api.steampowered": OSError("down"), "/" + "a" * 40: (500, b"")})
        got = achimport.import_game(self.folder, APP, self.root, get=down, today="2026-12-01")
        self.assertFalse(got["rarity_ok"])
        self.assertEqual(got["pct_date"], "2026-09-01")
        self.assertFalse(achimport.refresh_rarity(self.folder, APP, get=down))
        self.assertTrue(achimport.refresh_rarity(self.folder, APP, get=self.get, today="2026-12-02"))
        self.assertEqual(pa.load(self.folder / pa.FILE)["pct_date"], "2026-12-02")


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    unittest.main()
