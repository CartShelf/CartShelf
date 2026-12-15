"""cartshelf/port_readers.py (2026-12-01): the games' own achievement lists, read after a game ends. Every save here is
MADE UP (never the owner's real saves)."""
import io
import os
import struct
import tempfile
import time
import unittest
import zipfile
import zlib
from pathlib import Path

from cartshelf import port_achievements as pa
from cartshelf import port_readers as pr


class Base(unittest.TestCase):
    def setUp(self):
        pr.clear()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.roms = Path(tmp.name, "roms")

    def folder(self, name):
        d = self.roms / "ports" / name
        d.mkdir(parents=True, exist_ok=True)
        return d

    def write(self, path: Path, data) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        (path.write_bytes if isinstance(data, bytes) else lambda d: path.write_text(d, encoding="utf-8"))(data)
        return path


class DiceyTests(Base):
    def test_attribute_and_child_forms(self):
        d = self.folder("diceydungeons")
        self.write(d.joinpath(*pr.DICEY), '<?xml version="1.0"?><data>'
                   '<achievement id="challenges" achieved="true"/><achievement id="episode6" achieved="false"/>'
                   '<achievement><id>episode9</id><achieved>1</achieved></achievement></data>')
        got = pr.dicey(d)
        self.assertEqual(sorted(got), ["challenges", "episode9"])
        self.assertTrue(all(isinstance(t, int) and t > 0 for t in got.values()))

    def test_missing_or_damaged(self):
        d = self.folder("diceydungeons")
        self.assertEqual(pr.dicey(d), {})
        self.write(d.joinpath(*pr.DICEY), "<data><achievement")
        self.assertEqual(pr.dicey(d), {})


class StardewTests(Base):
    INFO = ('<?xml version="1.0" encoding="utf-8"?><Farmer xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            '<name>Made Up</name><achievements>%s</achievements><stats><x>1</x></stats></Farmer>')

    def test_ids_map_to_steam_names_union_over_farms(self):
        d = self.folder("stardewvalley")
        self.write(d / "savedata" / "Farm_1" / "SaveGameInfo", self.INFO % "<int>0</int><int>5</int>")
        self.write(d / "savedata" / "Farm_2" / "SaveGameInfo", self.INFO % "<int>5</int><int>12</int>")
        self.assertEqual(sorted(pr.stardew(d)), ["12", "5", "a0"])

    def test_no_farm(self):
        self.assertEqual(pr.stardew(self.folder("stardewvalley")), {})


def lua_settings(earned: str) -> str:
    return 'return {["GAMESPEED"]=4,["ACHIEVEMENTS_EARNED"]={%s},["profile"]=1,["nested"]={["a"]={["b"]=true,},},}' % earned


class BalatroTests(Base):
    EVENTS = ('G.ACHIEVEMENTS = {\n    ante_up = {order = 1, tier = 3, earned = false, steamid = "BAL_01"},\n'
              '    ante_upper = {order = 2, tier = 3, earned = false, steamid = "BAL_02"},\n}')

    def settings(self, d, text, how="deflate"):
        raw = text.encode()
        if how == "deflate":
            c = zlib.compressobj(1, zlib.DEFLATED, -15)
            raw = c.compress(raw) + c.flush()
        elif how == "zlib":
            raw = zlib.compress(raw)
        self.write(d.joinpath(*pr.BALATRO), raw)

    def exe(self, d):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("functions/common_events.lua", self.EVENTS)
            z.writestr("main.lua", "-- made up")
        self.write(d / "Balatro.exe", buf.getvalue())

    def test_earned_keys_mapped_with_the_games_own_table(self):
        d = self.folder("balatro")
        self.settings(d, lua_settings('["ante_up"]=true,["ante_upper"]=false,["mystery"]=true,'))
        self.exe(d)
        self.assertEqual(sorted(pr.balatro(d)), ["BAL_01", "mystery"])     # unknown keys kept as they are

    def test_without_the_game_file_keys_stay_and_other_packings_read(self):
        for how in ("deflate", "zlib", "plain"):
            pr.clear()
            d = self.folder("balatro_" + how)
            self.settings(d, lua_settings('ante_up = true, '), how)
            self.assertEqual(sorted(pr.balatro(d)), ["ante_up"], how)

    def test_nothing_earned_or_damaged(self):
        d = self.folder("balatro")
        self.settings(d, lua_settings(""))
        self.assertEqual(pr.balatro(d), {})
        pr.clear()
        self.write(d.joinpath(*pr.BALATRO), b"\x00\x01garbage")
        self.assertEqual(pr.balatro(d), {})


def ftl_profile(fmt, entries, tail=b""):
    out = struct.pack("<i", fmt) + (struct.pack("<i", 0) if fmt == 9 else b"") + struct.pack("<i", len(entries))
    for aid, diff, variants in entries:
        b = aid.encode()
        out += struct.pack("<i", len(b)) + b + struct.pack("<i", diff)
        if variants is not None:
            out += struct.pack("<3i", *variants)
    return out + tail


class FtlTests(Base):
    def test_format_9_with_victory_variants(self):
        d = self.folder("ftl")
        self.write(d.joinpath(*pr.FTL), ftl_profile(9, [("ACH_SECTOR_5", 1, None), ("ACH_VICTORY_KESTREL", 2, (-1, 0, 2)),
                                                         ("ACH_WIN_EASY", 0, None), ("ACH_LAST", 1, (1, -1, -1))],
                                                    tail=struct.pack("<4i", 1, 0, 1, 1)))
        self.assertEqual(sorted(pr.ftl(d)), ["ACH_LAST", "ACH_SECTOR_5", "ACH_VICTORY_KESTREL", "ACH_WIN_EASY"])

    def test_old_format_4(self):
        d = self.folder("ftl")
        self.write(d.joinpath(*pr.FTL), ftl_profile(4, [("ACH_SECTOR_8", 0, None), ("ACH_WIN_NORMAL", 0, None)]))
        self.assertEqual(sorted(pr.ftl(d)), ["ACH_SECTOR_8", "ACH_WIN_NORMAL"])

    def test_unknown_format_or_cut_off_file(self):
        d = self.folder("ftl")
        self.write(d.joinpath(*pr.FTL), struct.pack("<i", 7) + b"\x00" * 8)
        self.assertEqual(pr.ftl(d), {})
        pr.clear()
        self.write(d.joinpath(*pr.FTL), ftl_profile(9, [("ACH_SECTOR_5", 1, None)])[:-6])
        self.assertEqual(pr.ftl(d), {})


def isaac_save(flags, header=b"ISAACNGSAVE06R  ", chunk=1):
    count = len(flags) + 1                                   # index 0 is unused
    body = bytes([0]) + bytes(flags)
    return header + b"\x00" * 4 + struct.pack("<3i", chunk, count, count) + body + b"\x00" * 40


class IsaacTests(Base):
    def test_union_over_slots_numbers_are_steam_names(self):
        d = self.folder("tboirebirth")
        base = d.joinpath(*pr.ISAAC)
        self.write(base / "persistentgamedata1.dat", isaac_save([0] * 12 + [1, 1] + [0] * 164))   # 13, 14
        self.write(base / "persistentgamedata2.dat", isaac_save([1] + [0] * 177))                 # 1
        self.write(base / "persistentgamedata3.dat", isaac_save([0] * 178))
        self.assertEqual(sorted(pr.isaac(d), key=int), ["1", "13", "14"])

    def test_not_a_save_or_another_chunk(self):
        d = self.folder("tboirebirth")
        base = d.joinpath(*pr.ISAAC)
        self.write(base / "persistentgamedata1.dat", isaac_save([1, 1], header=b"SOMETHINGELSE   "))
        self.write(base / "persistentgamedata2.dat", isaac_save([1, 1], chunk=2))
        self.write(base / "persistentgamedata3.dat", b"ISAACNGSAVE06R  \x00\x00")
        self.assertEqual(pr.isaac(d), {})


def sonic_file(earned):
    values = [1 if i in earned else 0 for i in range(256)]
    return struct.pack("<256i", *values)


class SonicTests(Base):
    def test_one_int_per_achievement_in_steams_order(self):
        d = self.folder("sonicmania")
        self.write(d / "Achievements.bin", sonic_file({6, 17}))
        self.assertEqual(sorted(pr.sonic(d)), ["ACH_GHZ", "ACH_TMZ"])

    def test_any_other_shape_is_not_guessed(self):
        d = self.folder("sonicmania")
        self.write(d / "Achievements.bin", bytes([0] * 25 + [1] + [0] * 998))   # 1024 bytes, a 1 out of line (256)
        self.assertEqual(pr.sonic(d), {})
        pr.clear()
        self.write(d / "Achievements.bin", sonic_file({20}))                    # past the 18 achievements
        self.assertEqual(pr.sonic(d), {})
        pr.clear()
        self.write(d / "Achievements.bin", b"\x01\x00\x00")
        self.assertEqual(pr.sonic(d), {})


class CacheAndRecordTests(Base):
    def test_unchanged_save_is_not_parsed_again(self):
        d = self.folder("diceydungeons")
        p = self.write(d.joinpath(*pr.DICEY), '<data><achievement id="challenges" achieved="true"/></data>')
        calls = []
        real = pr._dicey
        pr._dicey = lambda path, t: calls.append(1) or real(path, t)
        try:
            pr.dicey(d)
            pr.dicey(d)
            self.assertEqual(len(calls), 1)
            p.write_text('<data><achievement id="episode6" achieved="true"/></data>', encoding="utf-8")
            later = time.time() + 5
            os.utime(p, (later, later))
            self.assertEqual(sorted(pr.dicey(d)), ["episode6"])
            self.assertEqual(len(calls), 2)
        finally:
            pr._dicey = real

    def test_record_after_play_writes_only_new_sp_unlocks(self):
        d = self.folder("diceydungeons")
        self.write(d.joinpath(*pr.DICEY), '<data><achievement id="challenges" achieved="true"/></data>')
        self.assertEqual(pa.record_after_play(self.roms, "Dicey Dungeons.sh"), 1)
        data = pa.load(d / pa.FILE)
        self.assertEqual(data["earned"]["challenges"]["where"], "sp")
        self.assertEqual(data["steam_appid"], 861540)
        stamp = (d / pa.FILE).stat().st_mtime_ns
        self.assertEqual(pa.record_after_play(self.roms, "Dicey Dungeons.sh"), 0)
        self.assertEqual((d / pa.FILE).stat().st_mtime_ns, stamp)                      # nothing new: not written
        self.assertEqual(pa.record_after_play(self.roms, "Buckshot Roulette.sh"), 0)    # the port records itself
        self.assertEqual(pa.record_after_play(self.roms, "Someone Else.sh"), 0)

    def test_load_port_adds_the_games_list(self):
        d = self.folder("ftl")
        self.write(d.joinpath(*pr.FTL), ftl_profile(9, [("ACH_SECTOR_5", 1, None)]))
        data = pa.load_port(self.roms, "FTL.sh")
        self.assertEqual(list(data["earned"]), ["ACH_SECTOR_5"])
        self.assertFalse((d / pa.FILE).exists())                                        # reading never writes

    def test_the_readers_have_no_network_code(self):
        src = Path(pr.__file__).read_text(encoding="utf-8")
        for word in ("urllib", "http", "socket", "requests"):
            self.assertNotIn("import " + word, src)


if __name__ == "__main__":
    unittest.main()
