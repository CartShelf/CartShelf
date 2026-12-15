"""A game's own achievement list from its Godot pack (scrapehelper/godotpck.py + achimport.own_list, 2026-12-05) and
CartShelf's loose id matching (port_achievements.canon). MADE-UP packs and files only."""
import io
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import port_achievements as pa  # noqa: E402
from scrapehelper import achimport, gamedata, godotpck  # noqa: E402

APP = 2868840


def png(size=(20, 20), colour=(200, 40, 40)) -> bytes:
    s = pygame.Surface(size, 0, 24)
    s.fill(colour)
    buf = io.BytesIO()
    pygame.image.save(s, buf, "x.png")
    return buf.getvalue()


def ctex(image: bytes, data_format=1) -> bytes:
    head = b"GST2" + struct.pack("<8I", 1, 20, 20, 0, 0xFFFFFFFF, 0, 0, 0)          # 36 bytes
    return head + struct.pack("<IHHII", data_format, 20, 20, 0, 5) + struct.pack("<I", len(image)) + image


def write_pack(path: Path, files: dict, fmt=3, flags=0) -> None:
    """A Godot 4 pack (format 2 / 3) holding `files` {res path: bytes}."""
    header = b"GDPC" + struct.pack("<4I", fmt, 4, 5, 1)
    base = len(header) + 12 + (8 if fmt == 3 else 0) + (0 if fmt == 3 else 64)
    blob, offs = b"", {}
    for name, data in files.items():
        offs[name] = len(blob)
        blob += data
    entries = b""
    for name, data in files.items():
        raw = name.encode()
        raw += b"\0" * (-len(raw) % 4)
        entries += struct.pack("<I", len(raw)) + raw + struct.pack("<QQ", offs[name], len(data)) + b"\0" * 16 + \
            struct.pack("<I", 0)
    directory = struct.pack("<I", len(files)) + entries
    if fmt == 3:
        out = header + struct.pack("<IQ", flags, base) + struct.pack("<Q", base + len(blob)) + blob + directory
    else:
        out = header + struct.pack("<IQ", flags, base) + b"\0" * 64 + directory
        base2 = len(out)
        out = header + struct.pack("<IQ", flags, base2) + b"\0" * 64 + directory + blob
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out)


def game_files() -> dict:
    text = {"ALPHA_ONE.title": "Made Up One", "ALPHA_ONE.description": "Do a made-up thing.",
            "BETA_TWO.title": "Made Up Two", "BETA_TWO.description": "Another made-up thing.", "OTHER.key": "x"}
    return {"localization/eng/achievements.json": json.dumps(text).encode(),
            "images/packed/achievements/unlocked/alpha_one.png.import":
                b'[remap]\nimporter="texture"\npath="res://.godot/imported/alpha_one.png-abc.ctex"\n',
            ".godot/imported/alpha_one.png-abc.ctex": ctex(png())}


class PackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_reads_files_and_a_texture_both_formats(self):
        for fmt in (3, 2):
            p = self.dir / f"g{fmt}.pck"
            write_pack(p, game_files(), fmt=fmt)
            pack = godotpck.Pack(p)
            self.assertIn("Made Up One", pack.read("res://localization/eng/achievements.json").decode())
            pic = pack.texture("images/packed/achievements/unlocked/alpha_one.png")
            self.assertEqual(pic[:8], b"\x89PNG\r\n\x1a\n")
            self.assertIsNone(pack.texture("images/missing.png"))
            self.assertIsNone(pack.read("nothing.json"))

    def test_refuses_what_it_cant_read(self):
        bad = self.dir / "bad.pck"
        bad.write_bytes(b"NOPE" + b"\0" * 64)
        with self.assertRaises(godotpck.PackError):
            godotpck.Pack(bad)
        enc = self.dir / "enc.pck"
        write_pack(enc, game_files(), flags=1)
        with self.assertRaises(godotpck.PackError):
            godotpck.Pack(enc)
        self.assertIsNone(godotpck.ctex_image(ctex(png(), data_format=3)))      # a GPU format: not read
        self.assertIsNone(godotpck.ctex_image(b"GST2" + b"\0" * 10))


class OwnListTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.game = base / "common" / "Made Up Spire"
        write_pack(self.game / "SlayTheSpire2.pck", game_files())
        self.port = base / "roms" / "ports" / "sts2"
        self.port.mkdir(parents=True)
        self.steam = base / "Steam"
        (self.steam / "appcache" / "stats").mkdir(parents=True)              # no Steam schema for the game
        p = mock.patch.object(achimport, "game_dir", return_value=self.game)
        p.start()
        self.addCleanup(p.stop)

    def test_own_list_from_the_pack(self):
        rows = achimport.own_list(self.steam, APP)
        self.assertEqual([(r["api"], r["title"], r["desc"]) for r in rows],
                         [("ALPHA_ONE", "Made Up One", "Do a made-up thing."), ("BETA_TWO", "Made Up Two", "Another made-up thing.")])
        self.assertTrue(rows[0]["picture"].startswith(b"\x89PNG"))
        self.assertIsNone(rows[1]["picture"])
        self.assertEqual(achimport.own_list(self.steam, 12345), [])                # not a game with its own list

    def test_import_writes_the_list_and_64px_pictures(self):
        got = achimport.import_game(self.port, APP, self.steam, today="2026-12-05", rarity_on=False)
        self.assertEqual(got["total"], 2)
        data = pa.load(self.port / pa.FILE)
        self.assertEqual([a["icon"] for a in data["list"]], ["alpha_one.jpg", ""])
        pic = pygame.image.load(str(self.port / pa.ICONS / "alpha_one.jpg"))
        self.assertEqual(pic.get_size(), (64, 64))
        self.assertEqual(data["pct"], {})                                         # no Steam %: none asked

    def test_saves_tab_row_says_the_own_list(self):
        row = gamedata.Row("Slay the Spire 2.sh", self.port, "Slay the Spire 2", APP, "known")
        with mock.patch.object(gamedata.saves, "state", return_value={"pc": 0.0, "card": 0.0, "card_newer": False}):
            gamedata._fill(row, self.port.parent.parent.parent, self.steam, None, None)
        self.assertTrue(row.own_list)
        self.assertEqual(row.total, 2)
        self.assertIn("2 in the game's own list", gamedata.achievement_words(row))


class CanonTests(unittest.TestCase):
    def test_spellings_match_the_list(self):
        d = pa.empty()
        pa.set_list(d, [{"api": "ALL_CARDS_UPGRADED", "title": "All"}, {"api": "IRONCLAD_WIN", "title": "Win"}])
        pa.add_earned(d, {"all_cards_upgraded": 50, "AllCardsUpgraded": 40, "IroncladWin": 0}, "sp")
        r = {x["api"]: x for x in pa.rows(d)}
        self.assertEqual(sorted(r), ["ALL_CARDS_UPGRADED", "IRONCLAD_WIN"])        # no extra "unknown" rows
        self.assertEqual(r["ALL_CARDS_UPGRADED"]["t"], 40)                          # the earliest of two spellings
        self.assertEqual(r["IRONCLAD_WIN"]["t"], 0)
        self.assertEqual(pa.counts(d), (2, 2))
        self.assertEqual(pa.canon("All_Cards-Upgraded "), "allcardsupgraded")


if __name__ == "__main__":
    unittest.main()
