"""The user's own stickers in a backup (owner, 2026-11-28: "Yes, include them"): <data>/stickers/*.png go in as they are and come back
through the restore's normal ask; a name that isn't exactly stickers/<plain name>.png, a picture that isn't a PNG or is too big refuses
the whole backup. Made-up pictures only."""
import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from cartshelf import backup

PNG = backup.PNG + b"\x00\x00\x00\rIHDR made-up picture"


def zipped(path: Path, files: dict) -> Path:
    """A backup zip of these {name: bytes}, its manifest right (so only what is being tested is wrong)."""
    manifest = {"app": "CartShelf", "format": backup.FORMAT, "created": 1,
                "files": {n: {"sha256": hashlib.sha256(b).hexdigest(), "size": len(b)} for n, b in files.items()}}
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(backup.MANIFEST, json.dumps(manifest))
        for n, b in files.items():
            z.writestr(n, b)
    return path


class Stickers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.data = self.base / "data"
        (self.data / "stickers").mkdir(parents=True)
        (self.data / "state.json").write_text(json.dumps({"favorites": []}))

    def test_in_the_backup_as_they_are(self):
        (self.data / "stickers" / "pebble.png").write_bytes(PNG)
        (self.data / "stickers" / "notes.txt").write_text("x")              # not a sticker
        (self.data / "stickers" / "fake.png").write_bytes(b"not a png")       # left out, no error
        (self.data / "stickers" / ".hidden.png").write_bytes(PNG)
        z = backup.make_backup(self.data, self.base / "b.zip")
        with zipfile.ZipFile(z) as f:
            names = set(f.namelist())
            self.assertEqual(f.read("stickers/pebble.png"), PNG)
        self.assertEqual(names, {backup.MANIFEST, "state.json", "stickers/pebble.png"})
        self.assertEqual(backup.inspect(z)["files"]["stickers/pebble.png"], len(PNG))

    def test_stickers_alone_are_a_backup(self):
        (self.data / "state.json").unlink()
        (self.data / "stickers" / "a.png").write_bytes(PNG)
        self.assertTrue(backup.make_backup(self.data, self.base / "b.zip").is_file())

    def test_back_through_the_normal_ask(self):
        (self.data / "stickers" / "pebble.png").write_bytes(PNG)
        z = backup.make_backup(self.data, self.base / "b.zip")
        other = self.base / "other"
        other.mkdir()
        plan = backup.plan_restore(z, other)
        self.assertIn(("stickers/pebble.png", "add"), plan["items"])
        self.assertIn(("Your own stickers", "will be added", "add"), backup.confirm_view(plan)["lines"])
        with self.assertRaises(backup.BackupError):
            backup.restore(z, other)                                          # never without the yes
        self.assertFalse((other / "stickers").exists())
        backup.restore(z, other, confirmed=True)
        self.assertEqual((other / "stickers" / "pebble.png").read_bytes(), PNG)
        self.assertEqual(backup.plan_restore(z, other)["items"][-1], ("stickers/pebble.png", "same"))

    def test_a_different_one_is_replaced_and_kept_as_bak(self):
        (self.data / "stickers" / "pebble.png").write_bytes(PNG)
        z = backup.make_backup(self.data, self.base / "b.zip")
        (self.data / "stickers" / "pebble.png").write_bytes(PNG + b" changed")
        self.assertIn(("stickers/pebble.png", "replace"), backup.plan_restore(z, self.data)["items"])
        result = backup.restore(z, self.data, confirmed=True)
        self.assertEqual((self.data / "stickers" / "pebble.png").read_bytes(), PNG)
        self.assertEqual((self.data / "stickers" / "pebble.png.bak").read_bytes(), PNG + b" changed")
        self.assertIn("stickers/pebble.png", result.restored)

    def test_path_tricks_and_wrong_files_refuse_the_whole_backup(self):
        for name, raw in (("stickers/../theme.png", PNG), ("stickers/sub/a.png", PNG), ("stickers/a.txt", PNG),
                          ("stickers/.hidden.png", PNG), ("stickers\\..\\a.png", PNG), ("stickers/c:a.png", PNG),
                          ("stickers/", PNG), ("stickers/a.png", b"not a png")):
            z = zipped(self.base / "bad.zip", {"state.json": b"{}", name: raw})
            with self.assertRaises(backup.BackupError, msg=name):
                backup.inspect(z)
            with self.assertRaises(backup.BackupError, msg=name):
                backup.restore(z, self.base / "target", confirmed=True)
            self.assertFalse((self.base / "theme.png").exists())
        self.assertFalse((self.base / "target").exists())                      # nothing was written

    def test_size_and_count_caps(self):
        with mock.patch.object(backup, "STICKER_MAX", 10):
            z = zipped(self.base / "big.zip", {"stickers/a.png": PNG})
            with self.assertRaises(backup.BackupError):
                backup.inspect(z)
            (self.data / "stickers" / "big.png").write_bytes(PNG)
            self.assertNotIn("stickers/big.png", backup._sticker_members(self.data / "stickers"))
        with mock.patch.object(backup, "STICKER_MOST", 2):
            z = zipped(self.base / "many.zip", {f"stickers/{i}.png": PNG for i in range(3)})
            with self.assertRaises(backup.BackupError):
                backup.inspect(z)

    def test_the_names(self):
        self.assertTrue(backup.is_sticker("stickers/Pebble by friend.PNG"))
        for bad in ("stickers/a.png/", "a.png", "stickers/../a.png", "stickers/x/../a.png", "state.json", None):
            self.assertFalse(backup.is_sticker(bad), bad)


if __name__ == "__main__":
    unittest.main()
