"""tools/ffmpeg_repin.py: the FFmpeg pin moves to a newer dated FFmpeg-Builds release, only ever to one LGPL shared win64 zip
with FFmpeg-Builds' own sha256. Made-up release data from files: no network."""
import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))

import ffmpeg_repin as rp  # noqa: E402
from cartshelf import ffmpeg_get  # noqa: E402

TAG = "autobuild-2026-11-30-12-41"
NAME = "ffmpeg-n9.0.2-75-gabcdef1234-win64-lgpl-shared-9.0.zip"
HASH = "ab" * 32


def release(names=(NAME,), tag=TAG, size=78_123_456):
    return {"tag_name": tag, "assets": [{"name": n, "size": size} for n in names]}


def sums(name=NAME, h=HASH):
    return (f"{'cd' * 32}  ffmpeg-n9.0.2-75-gabcdef1234-win64-gpl-shared-9.0.zip\n{h}  {name}\n"
            f"{'ef' * 32}  ffmpeg-master-latest-win64-lgpl-shared.zip\n")


def constants(src: str) -> dict:
    out = {}
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            try:
                out[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    return out


class PickTests(unittest.TestCase):
    def test_the_one_lgpl_shared_win64_zip(self):
        names = (NAME, NAME.replace("lgpl", "gpl"), NAME.replace("win64", "linux64").replace(".zip", ".tar.xz"),
                 "ffmpeg-master-latest-win64-lgpl-shared.zip", "ffmpeg-n9.0.2-75-gabcdef1234-win64-lgpl-9.0.zip")
        pin = rp.pick(TAG, release(names), sums())
        self.assertEqual(pin.url, f"https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/{TAG}/{NAME}")
        self.assertEqual((pin.version, pin.built, pin.size, pin.sha256, pin.commit),
                         ("n9.0.2-75-gabcdef1234", "2026-11-30", 78_123_456, HASH, "abcdef1234"))

    def test_everything_else_stops(self):
        for tag, rel, text, why in (
                ("latest", release(tag="latest"), sums(), "never 'latest'"),
                (TAG, release(tag="autobuild-2026-11-29-12-00"), sums(), "isn't this release's"),
                (TAG, release(names=()), sums(), "found 0"),
                (TAG, release(names=(NAME, NAME.replace("75", "76"))), sums(), "found 2"),
                (TAG, release(names=(NAME.replace("lgpl", "gpl"),)), sums(), "found 0"),
                (TAG, release(size=12), sums(), "believable size"),
                (TAG, release(), sums(h="xyz"), "no single sha256"),
                (TAG, release(), sums(name="other.zip"), "no single sha256"),
                (TAG, release(), sums() + f"{'aa' * 32}  {NAME}\n", "no single sha256")):
            with self.assertRaises(rp.Bad) as got:
                rp.pick(tag, rel, text)
            self.assertIn(why, str(got.exception), tag)


class SeriesTests(unittest.TestCase):
    """Since 2026-11 each release has two lines (8.1 and 9.x): --series picks one, never a guess."""
    OLD = "ffmpeg-n8.1.3-1004-g8524289d26-win64-lgpl-shared-8.1.zip"

    def test_two_lines_need_a_choice(self):
        with self.assertRaises(rp.Bad) as got:
            rp.pick(TAG, release((self.OLD, NAME)), sums())
        self.assertIn("--series", str(got.exception))

    def test_the_chosen_line_only(self):
        self.assertEqual(rp.pick(TAG, release((self.OLD, NAME)), sums(), "9.0").version, "n9.0.2-75-gabcdef1234")
        for series in ("9.1", "9", "9.0.zip", "../9.0"):
            with self.assertRaises(rp.Bad):
                rp.pick(TAG, release((self.OLD, NAME)), sums(), series)


class RewriteTests(unittest.TestCase):
    def test_todays_pin_renders_exactly_as_it_is_written(self):
        src = (ROOT / "cartshelf" / "ffmpeg_get.py").read_text(encoding="utf-8")
        today = rp.Pin(ffmpeg_get.VERSION, ffmpeg_get.BUILT, ffmpeg_get.URL, ffmpeg_get.SIZE, ffmpeg_get.SHA256,
                       ffmpeg_get.SOURCE_CODE.rsplit("/", 1)[1])
        self.assertIn(rp.render(today), src)                       # a re-pin touches these lines and nothing else
        self.assertEqual(rp.rewrite(src, rp.render(today)), src)

    def test_a_new_pin_changes_only_the_block(self):
        src = (ROOT / "cartshelf" / "ffmpeg_get.py").read_text(encoding="utf-8")
        new = rp.rewrite(src, rp.render(rp.pick(TAG, release(), sums())))
        got = constants(new)
        self.assertEqual((got["VERSION"], got["BUILT"], got["SIZE"], got["SHA256"]),
                         ("n9.0.2-75-gabcdef1234", "2026-11-30", 78_123_456, HASH))
        self.assertTrue(got["URL"].endswith(f"/{TAG}/{NAME}"))
        self.assertEqual(got["SOURCE_CODE"], "https://github.com/FFmpeg/FFmpeg/tree/abcdef1234")
        before, after = src.split(rp.START)[0], new.split(rp.START)[0]
        self.assertEqual(before, after)
        self.assertEqual(src.split(rp.END)[1], new.split(rp.END)[1])
        compile(new, "ffmpeg_get.py", "exec")

    def test_no_block_no_write(self):
        with self.assertRaises(rp.Bad):
            rp.rewrite("VERSION = 'x'\n", rp.START + rp.END)


class CommandTests(unittest.TestCase):
    def test_from_files_writes_only_with_write_and_never_asks_the_network(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            module = t / "ffmpeg_get.py"
            module.write_text((ROOT / "cartshelf" / "ffmpeg_get.py").read_text(encoding="utf-8"), encoding="utf-8")
            (t / "r.json").write_text(json.dumps(release()), encoding="utf-8")
            (t / "c.txt").write_text(sums(), encoding="utf-8")
            args = ["--tag", TAG, "--release-json", str(t / "r.json"), "--checksums", str(t / "c.txt")]
            with mock.patch.object(rp, "MODULE", module), mock.patch.object(rp, "ROOT", t), \
                    mock.patch.object(rp, "_get", side_effect=AssertionError("the network")):
                before = module.read_text(encoding="utf-8")
                self.assertEqual(rp.main(args), 0)
                self.assertEqual(module.read_text(encoding="utf-8"), before)
                self.assertEqual(rp.main(args + ["--write"]), 0)
                self.assertIn(HASH, module.read_text(encoding="utf-8"))
                (t / "c.txt").write_text("nothing useful", encoding="utf-8")
                self.assertEqual(rp.main(args + ["--write"]), 1)        # a bad answer writes nothing


if __name__ == "__main__":
    unittest.main()
