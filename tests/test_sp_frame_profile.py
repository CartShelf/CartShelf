"""tools/dev/sp_frame_profile.py (2026-11-28): the SP's still frames profiled on the device by the SP operator. Here on a made-up data
folder: every scene reported, the data folder only read, the settings copy removed."""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ["CARTSHELF_DEV_NOLOG"] = "1"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "dev"))

import sp_frame_profile as sfp  # noqa: E402


class FrameProfile(unittest.TestCase):
    def test_every_scene_and_the_data_only_read(self):
        with tempfile.TemporaryDirectory() as t:
            base = Path(t)
            for sid, n in (("gba", "Amber.gba"), ("snes", "Birch.sfc")):
                (base / "roms" / sid).mkdir(parents=True)
                (base / "roms" / sid / n).write_bytes(b"x")
            data = base / "data"
            data.mkdir()
            (data / "config.json").write_text(json.dumps({"start_on": "home"}), encoding="utf-8")
            (data / "theme.json").write_text(json.dumps({"scene": "wall"}), encoding="utf-8")
            before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in data.iterdir()}
            temps = set(Path(tempfile.gettempdir()).glob("retroshelf-selftest-*"))  # RENAME-STEP2
            lines = []
            code = sfp.run(ROOT, data, base / "roms", frames=2, top=3, out=lines.append)
            text = "\n".join(lines)
            self.assertEqual(code, 0, text)
            for scene in ("== Systems page, still", "== START menu over the Systems page: its first frame", "== START menu over the Systems page, still",
                          "== shelf "):
                self.assertIn(scene, text)
            self.assertRegex(text, r"screens of pixels, [\d.]+ blended")
            self.assertNotIn("sp_frame_profile.py:", text)                      # (its own counting isn't reported)
            self.assertEqual({p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in data.iterdir()}, before)
            self.assertEqual(set(Path(tempfile.gettempdir()).glob("retroshelf-selftest-*")) - temps, set())   # the copy is gone  # RENAME-STEP2

    def test_no_settings_nothing_done(self):
        with tempfile.TemporaryDirectory() as t:
            lines = []
            self.assertEqual(sfp.run(ROOT, Path(t), None, 1, 1, out=lines.append), 2)
            self.assertIn("nothing to copy", lines[0])


if __name__ == "__main__":
    unittest.main()
