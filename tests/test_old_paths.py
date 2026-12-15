"""Saved paths into the settings folder of the old name (old_paths.py; SP operator, 2026-11-30): the owner's SP still has
/userdata/system/retroshelf/... picture paths in theme.json and works only while that folder is there. Read as the same file in the data
folder when it is there, else kept; once (saved back, logged); handheld, PC and Android forms. Made-up files in temporary folders only."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import old_paths  # noqa: E402


def put(path: Path, data=b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class Base(unittest.TestCase):
    OLD, NEW = "retroshelf", "cartshelf"            # the handheld's: /userdata/system/retroshelf -> cartshelf

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "system"
        self.old, self.new = self.root / self.OLD, self.root / self.NEW
        self.new.mkdir(parents=True)


class Moved(Base):
    def test_into_the_new_folder_only_when_the_file_is_there(self):
        put(self.new / "labels" / "snes" / "A.png")
        here = str(self.old / "labels" / "snes" / "A.png")
        self.assertEqual(old_paths.moved(here, self.old, self.new), str(self.new / "labels" / "snes" / "A.png"))
        gone = str(self.old / "labels" / "snes" / "B.png")
        self.assertEqual(old_paths.moved(gone, self.old, self.new), gone)       # not copied over: kept (nothing lost)

    def test_anything_else_as_it_was(self):
        put(self.new / "x.png")
        for value in ("x.png", "labels/x.png", "", None, 3, "text", str(self.root / "retroshelf2" / "x.png"),
                      str(self.new / "x.png"), str(Path(self.root.anchor) / "elsewhere" / "x.png")):
            self.assertEqual(old_paths.moved(value, self.old, self.new), value, value)

    def test_the_old_name_beside_the_data_folder(self):
        self.assertEqual(old_paths.old_folder(self.new), self.old)
        self.assertEqual(old_paths.old_folder(Path("/x") / "CartShelf"), Path("/x") / "RetroShelf")
        self.assertIsNone(old_paths.old_folder(self.root / "data"))             # (a test's or a developer's folder: nothing)

    def test_remap_walks_and_counts(self):
        put(self.new / "labels" / "a.png")
        a = str(self.old / "labels" / "a.png")
        data = {"cart_games": {"snes:A": {"label": a, "shape": "snes"}, "snes:B": {"label": "text"}}, "list": [a, 1], a: "a key"}
        got, n = old_paths.remap(data, self.new)
        self.assertEqual(n, 2)
        self.assertEqual(got["cart_games"]["snes:A"], {"label": str(self.new / "labels" / "a.png"), "shape": "snes"})
        self.assertEqual(got["list"], [str(self.new / "labels" / "a.png"), 1])
        self.assertIn(a, got)                                                   # keys are left alone
        self.assertEqual(old_paths.remap(got, self.new), (got, 0))              # again: nothing (idempotent)


class PcForm(Moved):
    OLD, NEW = "RetroShelf", "CartShelf"            # %APPDATA%\RetroShelf -> %APPDATA%\CartShelf (and Android's .../0/RetroShelf)


class AndroidForm(unittest.TestCase):
    def test_the_phone_s_shared_folder(self):
        old, new = Path("/storage/emulated/0/RetroShelf"), Path("/storage/emulated/0/CartShelf")
        self.assertEqual(old_paths.old_folder(new), old)
        there = {str(new / "labels" / "gba" / "A.png")}
        got = old_paths.moved(str(old / "labels" / "gba" / "A.png"), old, new, exists=lambda p: str(p) in there)
        self.assertEqual(got, str(new / "labels" / "gba" / "A.png"))
        self.assertEqual(old_paths.moved(str(old / "x.png"), old, new, exists=lambda p: False), str(old / "x.png"))


class Loaders(Base):
    def test_theme_json(self):
        from cartshelf.theme import Theme
        put(self.new / "labels" / "snes" / "A.png")
        a, b = str(self.old / "labels" / "snes" / "A.png"), str(self.old / "labels" / "snes" / "B.png")
        (self.new / "theme.json").write_text(json.dumps({"cart_games": {"snes:A": {"label": a}, "snes:B": {"label": b}}}), encoding="utf-8")
        with self.assertLogs("cartshelf.old_paths", "INFO") as said:
            th = Theme.load(self.new / "theme.json")
        self.assertEqual(len(said.output), 1)
        self.assertEqual(th.cart_games["snes:A"]["label"], str(self.new / "labels" / "snes" / "A.png"))
        self.assertEqual(th.cart_games["snes:B"]["label"], b)                   # its file isn't in the new folder: kept
        saved = json.loads((self.new / "theme.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["cart_games"]["snes:A"]["label"], str(self.new / "labels" / "snes" / "A.png"))   # saved: once
        with self.assertNoLogs("cartshelf.old_paths", "INFO"):
            self.assertEqual(Theme.load(self.new / "theme.json").cart_games, th.cart_games)

    def test_theme_json_with_nothing_old_is_not_written(self):
        from cartshelf.theme import Theme
        (self.new / "theme.json").write_text(json.dumps({"cart_games": {"snes:A": {"label": "text"}}}), encoding="utf-8")
        before = (self.new / "theme.json").stat().st_mtime_ns
        Theme.load(self.new / "theme.json")
        self.assertEqual((self.new / "theme.json").stat().st_mtime_ns, before)

    def test_config_json(self):
        from cartshelf.config import load_config
        put(self.new / "wallpapers" / "w.png")
        roms = self.old / "roms"                                                # the PC data move leaves the ROM folder where it is
        (self.new / "config.json").write_text(json.dumps({"roms_dir": str(roms), "launch_overrides": {"x": str(self.old / "wallpapers" / "w.png")}}),
                                              encoding="utf-8")
        cfg = load_config(None, str(self.new), dry_run=True)
        self.assertEqual(cfg.roms_dir, roms)                                    # no new/roms: kept
        self.assertEqual(cfg.launch_overrides["x"], str(self.new / "wallpapers" / "w.png"))
        saved = json.loads((self.new / "config.json").read_text(encoding="utf-8"))
        self.assertEqual((saved["roms_dir"], saved["launch_overrides"]["x"]), (str(roms), str(self.new / "wallpapers" / "w.png")))

    def test_the_pc_s_programs(self):
        from cartshelf.pc import custom
        put(self.new / "programs" / "p.png")
        pic = str(self.old / "programs" / "p.png")
        data = {"shelves": [{"id": "s1", "name": "Mine", "programs": [{"id": "p1", "target": "C:/x.exe", "picture": pic}]}]}
        custom.path_for(self.new).write_text(json.dumps(data), encoding="utf-8")
        got = custom.load(self.new)
        self.assertEqual(got["shelves"][0]["programs"][0]["picture"], str(self.new / "programs" / "p.png"))
        self.assertEqual(json.loads(custom.path_for(self.new).read_text(encoding="utf-8"))["shelves"][0]["programs"][0]["picture"],
                         str(self.new / "programs" / "p.png"))

    def test_a_folder_of_another_name_is_left_alone(self):
        from cartshelf.theme import Theme
        data = self.root / "data"
        put(data / "labels" / "a.png")
        a = str(self.root / "retroshelf" / "labels" / "a.png")
        put(data / "theme.json", json.dumps({"cart_games": {"g": {"label": a}}}).encode())
        self.assertEqual(Theme.load(data / "theme.json").cart_games["g"]["label"], a)


if __name__ == "__main__":
    unittest.main()
