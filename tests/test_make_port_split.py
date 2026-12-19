"""The handheld zip leaves the PC build's store scanners out (PC/Lite split step 9, 2026-11-22)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import make_port  # noqa: E402


class PortSplitTests(unittest.TestCase):
    def test_pc_package_left_out(self):
        self.assertTrue(make_port.skipped(Path("cartshelf/pc/steam.py")))
        self.assertTrue(make_port.skipped(Path("cartshelf/pc/__init__.py")))

    def test_android_package_left_out(self):
        self.assertTrue(make_port.skipped(Path("cartshelf/android/screen.py")))
        self.assertTrue(make_port.skipped(Path("cartshelf/android/__init__.py")))
        self.assertFalse(make_port.skipped(Path("retroshelf/androidish.py")))   # only the package folder  # RENAME-STEP2

    def test_the_demo_games_labels_left_out(self):
        self.assertTrue(make_port.skipped(Path("assets/demo_labels/rocket-orchard--disc.png")))
        self.assertFalse(make_port.skipped(Path("assets/carts/gb.png")))

    def test_shared_code_kept(self):
        for rel in ("cartshelf/profiles.py", "cartshelf/launcher.py", "main.py", "assets/carts/gb.png"):
            self.assertFalse(make_port.skipped(Path(rel)), rel)

    def test_old_skips_still_apply(self):
        self.assertTrue(make_port.skipped(Path("cartshelf/__pycache__/app.cpython-312.pyc")))
        self.assertTrue(make_port.skipped(Path("assets/carts/backup-own-carts-2026-11-19/x.png")))



class ReleaseCopyTests(unittest.TestCase):
    def test_release_zip_and_sha256(self):
        import hashlib
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            z = Path(d) / "cartshelf.zip"
            z.write_bytes(b"zip bytes")
            out = make_port.release(z, Path(d) / "release")
            self.assertEqual(out.name, "cartshelf.zip")
            self.assertEqual(out.read_bytes(), b"zip bytes")
            line = (Path(d) / "release" / "cartshelf.zip.sha256").read_text(encoding="ascii")
            self.assertEqual(line, hashlib.sha256(b"zip bytes").hexdigest() + "  cartshelf.zip\n")

    def test_a_test_build_says_so_and_only_the_final_gets_a_release_copy(self):
        import contextlib
        import io
        import tempfile
        import zipfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as d, mock.patch.object(make_port, "DIST", Path(d)), \
                mock.patch.object(make_port, "APP_ITEMS", ["main.py"]), contextlib.redirect_stdout(io.StringIO()):
            def names():
                with zipfile.ZipFile(Path(d) / "cartshelf.zip") as z:
                    return {n: z.read(n) for n in z.namelist()}
            make_port.main(["--test", "rc2"])
            test = names()
            self.assertEqual(test.pop(make_port.TEST_BUILD), b"rc2\n")
            self.assertFalse((Path(d) / "release").exists())
            make_port.main(["--release"])
            self.assertEqual(names(), test)                              # the marker is the only difference
            self.assertTrue((Path(d) / "release" / "cartshelf.zip.sha256").is_file())
            make_port.main([])
            self.assertEqual(names()[make_port.TEST_BUILD], b"test\n")   # without --release never taken for the final

    def test_the_marker_is_where_the_update_check_looks(self):
        from cartshelf import self_update
        self.assertTrue(make_port.TEST_BUILD.endswith("app/" + self_update.TEST_BUILD.relative_to(make_port.ROOT).as_posix()))

    def test_names_in_the_zip(self):
        self.assertEqual(make_port.port_json()["name"], "cartshelf.zip")
        self.assertEqual(make_port.port_json()["items"], ["CartShelf.sh", "CartShelf Diagnostics.sh", "cartshelf/"])
        self.assertIn("<path>./CartShelf.sh</path>", make_port.GAMEINFO)


if __name__ == "__main__":
    unittest.main()


class KeyGuardTests(unittest.TestCase):
    """No saved key, its folder, accounts or a token-shaped value in the handheld zip (owner 2026-12-19)."""

    def _zip(self, files: dict) -> Path:
        import tempfile
        import zipfile
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        p = Path(d) / "cartshelf.zip"
        with zipfile.ZipFile(p, "w") as z:
            for name, data in files.items():
                z.writestr(name, data)
        return p

    def test_clean_zip(self):
        self.assertEqual(make_port.key_problems(self._zip({"cartshelf/app/cartshelf/port_store.py": b"KEY_DROP = 'store-key.txt'"})), [])

    def test_key_files_and_folders_refused(self):
        for name in ("cartshelf/app/store-key.txt", "cartshelf/app/dev_data/port_store/key", "cartshelf/app/x/port_store/ok",
                     "cartshelf/app/accounts.json"):
            with self.subTest(name=name):
                self.assertEqual(len(make_port.key_problems(self._zip({name: b"x"}))), 1)

    def test_token_shape_refused_and_not_shown(self):
        token = b"github_pat_" + b"A1" * 20
        got = make_port.key_problems(self._zip({"cartshelf/app/cartshelf/x.py": b"k = '" + token + b"'"}))
        self.assertEqual(len(got), 1)
        self.assertNotIn(token.decode(), got[0])
