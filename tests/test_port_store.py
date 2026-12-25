"""Private port store (port_store.py, owner's go 2026-12-14): the key, store.json, download (the key never goes to the file
host), install (program files only; saves, settings and game files never touched), roll back, and the screens' rows."""
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import port_store as ps  # noqa: E402

FAKE_KEY_PART = "fake_test_value_" + "x" * 12      # (no real key shape: push_check)
KEY = f"Someone/private-ports:{FAKE_KEY_PART}"


def make_zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def entry(zip_bytes: bytes, **kw) -> dict:
    p = {"id": "ftl", "title": "FTL", "version": "1.3", "sh": "FTL.sh", "release": "ftl-1.3", "asset": "ftl-1.3.zip",
         "sha256": hashlib.sha256(zip_bytes).hexdigest(), "size": len(zip_bytes), "notes": "Faster map.",
         "game_files": ["ftl/data/*.dat"], "instructions": ["Copy ftl.dat into roms/ports/ftl/data."], "keep": []}
    p.update(kw)
    return p


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class FakeGitHub:
    """api.github.com for one repo: store.json, a release by tag, an asset that redirects to a file host."""

    def __init__(self, store: dict, assets: dict, refuse: int = 0):
        self.store, self.assets, self.refuse, self.calls = store, assets, refuse, []

    def __call__(self, url, token, accept, follow):
        self.calls.append((url, token, accept, follow))
        if url.startswith("https://files.example/"):
            assert token is None, "the key went to the file host"
            return Resp(self.assets[url.rsplit("/", 1)[1]])
        assert token == FAKE_KEY_PART and (url + "/").startswith("https://api.github.com/repos/Someone/private-ports/")
        if self.refuse:
            raise ps.KeyRefused(f"the store said {self.refuse}")
        rest = (url + "/").split("/private-ports/", 1)[1].rstrip("/")
        if rest == "":
            return Resp(b"{}")
        if rest == "contents/store.json":
            if self.store is None:
                raise ps.KeyRefused("the store said 404")
            return Resp(json.dumps(self.store).encode())
        if rest.startswith("releases/tags/"):
            names = list(self.assets)
            return Resp(json.dumps({"assets": [{"id": i + 1, "name": n} for i, n in enumerate(names)]}).encode())
        if rest.startswith("releases/assets/"):
            assert not follow and accept == "application/octet-stream"
            name = list(self.assets)[int(rest.rsplit("/", 1)[1]) - 1]
            return ("redirect", f"https://files.example/{name}")
        raise AssertionError(rest)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.data, self.roms = self.tmp / "data", self.tmp / "roms"
        (self.roms / "ports").mkdir(parents=True)
        self.data.mkdir()
        ps._changed()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        ps._changed()


class KeyTest(Base):
    def test_parse(self):
        self.assertEqual(ps.parse_key(KEY), ("Someone/private-ports", FAKE_KEY_PART))
        self.assertEqual(ps.parse_key(f"  Someone/private-ports {FAKE_KEY_PART}\n"), ("Someone/private-ports", FAKE_KEY_PART))
        for bad in ("", "nokey", f"private-ports:{FAKE_KEY_PART}", "Someone/repo:short", f"a/b:{FAKE_KEY_PART}/x"):
            self.assertIsNone(ps.parse_key(bad), bad)

    def test_save_forget_and_drop_file(self):
        self.assertFalse(ps.save_key(self.data, "nonsense"))
        self.assertIsNone(ps.key(self.data))
        self.assertTrue(ps.save_key(self.data, KEY))
        self.assertEqual(ps.key(self.data)[0], "Someone/private-ports")
        if os.name != "nt":
            self.assertEqual((ps.folder(self.data) / "key").stat().st_mode & 0o777, 0o600)
        self.assertTrue(ps.save_key(self.data, ""))
        self.assertIsNone(ps.key(self.data))
        (self.data / ps.KEY_DROP).write_text(KEY + "\n")
        self.assertIsNone(ps.key(self.data))                       # never per frame: only when asked to take it
        self.assertIsNotNone(ps.key(self.data, take_drop=True))
        self.assertFalse((self.data / ps.KEY_DROP).exists())

    def test_key_never_logged(self):
        with self.assertLogs("cartshelf.port_store", "INFO") as logs:
            ps.save_key(self.data, KEY)
            gh = FakeGitHub({"format": 1, "ports": []}, {})
            ps.fetch(self.data, gh)
        text = "\n".join(logs.output)
        self.assertNotIn(FAKE_KEY_PART, text)
        self.assertNotIn("private-ports", text)
        self.assertNotIn("https://", text)


class StoreJsonTest(Base):
    def test_bad_entries_left_out(self):
        good = entry(b"x")
        bad = [dict(good, id="../x"), dict(good, sh="../../evil.sh"), dict(good, sha256="nope"), dict(good, folder="/abs"), "junk"]
        got = ps.check_store({"format": 1, "ports": [good, *bad]})["ports"]
        self.assertEqual([p["id"] for p in got], ["ftl"])
        with self.assertRaises(ValueError):
            ps.check_store({"format": 2, "ports": []})

    def test_fetch_accept_refuse(self):
        ps.save_key(self.data, KEY)
        gh = FakeGitHub({"format": 1, "ports": [entry(b"x")]}, {})
        self.assertEqual([p["id"] for p in ps.fetch(self.data, gh)], ["ftl"])
        self.assertTrue(ps.accepted(self.data))
        self.assertEqual(len(ps.cached(self.data)), 1)
        self.assertFalse(ps.due(self.data))
        gh.refuse = 401
        with self.assertRaises(ps.KeyRefused):
            ps.fetch(self.data, gh)
        self.assertFalse(ps.accepted(self.data))                    # the store's rows hide again
        self.assertEqual(ps.cached(self.data), [])                  # and its badges

    def test_missing_store_json_is_an_empty_store(self):
        ps.save_key(self.data, KEY)
        gh = FakeGitHub(None, {})                                   # repo reachable, no store.json yet
        self.assertEqual(ps.fetch(self.data, gh), [])
        self.assertTrue(ps.accepted(self.data))                     # the key is good: Get more ports shows (empty)
        gh.refuse = 404                                             # wrong key: GitHub hides the repo too
        with self.assertRaises(ps.KeyRefused):
            ps.fetch(self.data, gh)
        self.assertFalse(ps.accepted(self.data))

    def test_versions(self):
        self.assertTrue(ps.newer("1.3", "1.2"))
        self.assertTrue(ps.newer("1.10", "1.9"))
        self.assertTrue(ps.newer("14b", "14a"))
        self.assertFalse(ps.newer("1.2", "1.2"))
        self.assertTrue(ps.newer("1.0", None))                       # installed without the store


class InstallTest(Base):
    def put(self, rel, data=b"old"):
        f = self.roms / "ports" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
        return f

    def zipfile(self, files):
        z = self.tmp / "p.zip"
        z.write_bytes(make_zip(files))
        return z

    def test_update_keeps_saves_and_rolls_back(self):
        sh = self.put("FTL.sh", b"old sh")
        binary = self.put("ftl/ftl.aarch64", b"old bin")
        save = self.put("ftl/saves/continue.sav", b"MY SAVE")
        conf = self.put("ftl/conf/settings.ini", b"my settings")
        data = self.put("ftl/data/ftl.dat", b"GAME DATA")
        z = self.zipfile({"FTL.sh": "new sh", "ftl/ftl.aarch64": "new bin", "ftl/libnew.so": "lib",
                          "ftl/saves/continue.sav": "EMPTY", "ftl/conf/settings.ini": "defaults"})
        port = entry(z.read_bytes())
        j = ps.install(z, port, self.data, self.roms)
        self.assertEqual(sh.read_bytes(), b"new sh")
        self.assertEqual(binary.read_bytes(), b"new bin")
        self.assertEqual(save.read_bytes(), b"MY SAVE")
        self.assertEqual(conf.read_bytes(), b"my settings")
        self.assertEqual(data.read_bytes(), b"GAME DATA")
        self.assertEqual(sorted(j["kept"]), ["ftl/conf/settings.ini", "ftl/saves/continue.sav"])
        self.assertEqual(ps.installed_versions(self.data), {"ftl": "1.3"})
        if os.name != "nt":
            self.assertTrue(os.access(sh, os.X_OK))
        self.assertEqual(ps.rollback_to(self.data, "ftl"), "the earlier version")
        self.assertIsNone(ps.rollback(self.data, self.roms, "ftl"))
        self.assertEqual(sh.read_bytes(), b"old sh")
        self.assertEqual(binary.read_bytes(), b"old bin")
        self.assertFalse((self.roms / "ports/ftl/libnew.so").exists())
        self.assertEqual(save.read_bytes(), b"MY SAVE")
        self.assertEqual(ps.installed_versions(self.data), {})
        self.assertIsNone(ps.rollback_to(self.data, "ftl"))

    def test_fresh_install_writes_default_settings(self):
        z = self.zipfile({"FTL.sh": "sh", "ftl/conf/settings.ini": "defaults"})
        ps.install(z, entry(z.read_bytes()), self.data, self.roms)
        self.assertEqual((self.roms / "ports/ftl/conf/settings.ini").read_text(), "defaults")

    def test_refuses_game_data_and_escapes(self):
        for files in ({"FTL.sh": "x", "ftl/data/ftl.dat": "GAME"},      # the port's game_files
                      {"FTL.sh": "x", "ftl/disc.iso": "GAME"},          # any disc image
                      {"FTL.sh": "x", "../../system/evil": "x"},
                      {"FTL.sh": "x", "/etc/evil": "x"},
                      {"ftl/only.bin": "x"}):                           # no launcher
            z = self.zipfile(files)
            with self.assertRaises(ValueError, msg=str(files)):
                ps.install(z, entry(z.read_bytes()), self.data, self.roms)
        self.assertEqual(list((self.roms / "ports").iterdir()), [])
        self.assertFalse((self.tmp / "system").exists())

    def test_failure_puts_files_back(self):
        sh = self.put("FTL.sh", b"old sh")
        z = self.zipfile({"FTL.sh": "new", "ftl/a": "1", "ftl/b": "2"})
        real, n = ps._write, [0]

        def flaky(target, src, mode):
            n[0] += 1
            if n[0] == 3:
                raise OSError("card full")
            real(target, src, mode)
        ps._write = flaky
        try:
            with self.assertRaises(OSError):
                ps.install(z, entry(z.read_bytes()), self.data, self.roms)
        finally:
            ps._write = real
        self.assertEqual(sh.read_bytes(), b"old sh")
        self.assertFalse((self.roms / "ports/ftl/a").exists())
        self.assertEqual(ps.installed_versions(self.data), {})

    def test_game_files_status(self):
        port = entry(b"x")
        self.assertFalse(ps.has_game_files(port, self.roms))
        self.put("ftl/data/ftl.dat")
        self.assertTrue(ps.has_game_files(port, self.roms))
        self.assertTrue(ps.has_game_files(entry(b"x", game_files=[]), self.roms))


class DownloadTest(Base):
    def test_store_job_downloads_checks_and_installs(self):
        zb = make_zip({"FTL.sh": "new"})
        port = entry(zb)
        ps.save_key(self.data, KEY)
        gh = FakeGitHub({"format": 1, "ports": [port]}, {"ftl-1.3.zip": zb})
        s = ps.Store(self.data, self.roms, opener=gh)
        self.assertTrue(s.get(port))
        for _ in range(200):
            if not s.busy:
                break
            time.sleep(0.01)
        job = s.poll()[0]
        self.assertIsNone(job["error"])
        self.assertEqual(job["kind"], "install")
        self.assertEqual((self.roms / "ports/FTL.sh").read_text(), "new")
        follow = [c for c in gh.calls if c[0].startswith("https://files.example/")]
        self.assertEqual(len(follow), 1)
        self.assertIsNone(follow[0][1])                              # the key stayed with GitHub
        self.assertEqual(list((ps.folder(self.data) / "dl").iterdir()), [])

    def test_wrong_file_changes_nothing(self):
        zb = make_zip({"FTL.sh": "new"})
        port = entry(zb, sha256="0" * 64)
        ps.save_key(self.data, KEY)
        gh = FakeGitHub({"format": 1, "ports": [port]}, {"ftl-1.3.zip": zb})
        with self.assertRaises(ValueError):
            ps.download(port, self.data, ps.Client("Someone/private-ports", FAKE_KEY_PART, gh))
        self.assertEqual(list((ps.folder(self.data) / "dl").iterdir()), [])


    def test_no_internet_leaves_the_port_alone_and_a_works_again(self):
        """No connection: it said "<urlopen error [Errno -3] Temporary failure in name resolution>"."""
        import socket
        import urllib.error
        zb = make_zip({"FTL.sh": "new"})
        port = entry(zb)
        ps.save_key(self.data, KEY)
        sh = self.roms / "ports/FTL.sh"
        sh.write_text("old")
        gh = FakeGitHub({"format": 1, "ports": [port]}, {"ftl-1.3.zip": zb})
        online = [False]

        def opener(*a):
            if not online[0]:
                raise urllib.error.URLError(socket.gaierror(-3, "Temporary failure in name resolution"))
            return gh(*a)
        s = ps.Store(self.data, self.roms, opener=opener)

        def run():
            self.assertTrue(s.get(port))
            s._thread.join(10)
            return s.poll()[0]
        self.assertEqual(run()["error"], "No internet. Connect to Wi-Fi, then try again")
        self.assertEqual(sh.read_text(), "old")
        self.assertEqual(ps.installed_versions(self.data), {})
        self.assertIsNone(ps.rollback_to(self.data, "ftl"))
        self.assertEqual(list((ps.folder(self.data) / "dl").iterdir()), [])
        online[0] = True
        self.assertIsNone(run()["error"])
        self.assertEqual(sh.read_text(), "new")

    def test_cut_off_download_is_a_dropped_connection(self):
        zb = make_zip({"FTL.sh": "new"})
        port = entry(zb)
        ps.save_key(self.data, KEY)
        s = ps.Store(self.data, self.roms, opener=FakeGitHub({"format": 1, "ports": [port]}, {"ftl-1.3.zip": zb[:-10]}))
        s.get(port)
        s._thread.join(10)
        self.assertEqual(s.poll()[0]["error"], "The connection dropped. Try again")
        self.assertFalse((self.roms / "ports/FTL.sh").exists())


class RowsTest(Base):
    """The screens: nothing without a key the store accepted; one row on This game; the shelf lists only missing ports."""

    def setUp(self):
        super().setUp()
        from cartshelf.app import App
        from cartshelf.config import load_config
        (self.roms / "ports" / "FTL.sh").write_text("#!/bin/sh\n")
        cfg = load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, scale=1)
        self.app = App(cfg, headless=True)
        self.app.update(1 / 60, time.monotonic())
        self.ftl = next(g for g in self.app.library.get("ports", []) if g.path.name == "FTL.sh")

    def accept(self, ports):
        ps.save_key(self.data, KEY)
        ps.fetch(self.data, FakeGitHub({"format": 1, "ports": ports}, {}))

    def labels(self, menu):
        return [i.label for i in menu.items]

    def test_hidden_without_key(self):
        from cartshelf import menus
        self.assertFalse([x for x in self.labels(menus.this_game(self.app, self.ftl)) if "update" in x.lower()])
        self.assertNotIn("Get more ports", self.labels(menus.library_page(self.app)))
        self.assertIn("Port store key", self.labels(menus.accounts(self.app)))

    def test_rows_with_key(self):
        from cartshelf import menus
        self.accept([entry(b"x", game_files=[]), entry(b"x", id="example2", title="Example Two", sh="Example Two.sh", version="14b")])
        page = menus.this_game(self.app, self.ftl)
        row = next(i for i in page.items if i.label.startswith("Version"))
        self.assertEqual(row.right, "Download update 1.3?")
        self.assertEqual(row.label, "Version unknown")              # not from the store: never the store's own number
        ps._set_version(self.data, "ftl", "1.2")
        self.assertIn("Version 1.2", self.labels(menus.this_game(self.app, self.ftl)))
        self.assertLessEqual(len(page.items), menus.THIS_GAME_ROWS)
        self.assertIn("Get more ports", self.labels(menus.library_page(self.app)))
        from cartshelf import port_store_ui
        self.app.port_store = ps.Store(self.data, self.roms, opener=lambda *a: (_ for _ in ()).throw(OSError("offline")))
        port_store_ui.open_shelf(self.app)
        self.assertEqual([g.title for g in self.app.shelf.games], ["Example Two"])
        self.app.render()                                           # badges + lines draw
        port_store_ui.shelf_action(self.app, "b")
        self.assertIsNone(self.app.store_shelf)
        main = menus.main_menu(self.app)
        self.assertIsNotNone(main)


class PackTest(Base):
    """tools/port_store_pack.py: game data, saves and archives never get into a store zip; the entry installs."""

    def run_pack(self, src, *extra):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        import port_store_pack
        out = io.StringIO()
        old, sys.stdout = sys.stdout, out
        try:
            code = port_store_pack.main([str(src), "--id", "ftl", "--title", "FTL", "--version", "1.3", "--sh", "FTL.sh",
                                         "--store", str(self.tmp / "store"), "--game-files", "ftl/data/*.dat", *extra])
        finally:
            sys.stdout = old
        return code, out.getvalue()

    def test_refuses_then_packs(self):
        src = self.tmp / "src"
        for rel in ("FTL.sh", "ftl/ftl.aarch64", "ftl/data/ftl.dat", "ftl/saves/a.sav", "ftl/extra.zip", "ftl/data.win"):
            (src / rel).parent.mkdir(parents=True, exist_ok=True)
            (src / rel).write_text("x")
        code, out = self.run_pack(src)
        self.assertEqual(code, 1, out)
        for rel in ("ftl/data/ftl.dat", "ftl/saves/a.sav", "ftl/extra.zip", "ftl/data.win"):
            self.assertIn(rel, out)
        self.assertFalse((self.tmp / "store").exists())
        for rel in ("ftl/data/ftl.dat", "ftl/saves/a.sav", "ftl/extra.zip"):
            (src / rel).unlink()
        code, out = self.run_pack(src, "--allow", "ftl/data.win")
        self.assertEqual(code, 0, out)
        store = json.loads((self.tmp / "store/store.json").read_text())
        port = ps.check_store(store)["ports"][0]
        z = self.tmp / "store/zips/ftl-1.3.zip"
        self.assertEqual(hashlib.sha256(z.read_bytes()).hexdigest(), port["sha256"])
        ps.install(z, port, self.data, self.roms)
        self.assertTrue((self.roms / "ports/ftl/ftl.aarch64").is_file())


if __name__ == "__main__":
    unittest.main()


class FilesPopupTest(unittest.TestCase):
    """After an install the game-file steps open by themselves only when the port's game files are missing (owner, 2026-12-15)."""

    def test_popup_only_when_missing(self):
        import tempfile
        from types import SimpleNamespace
        from cartshelf import port_store_ui as ui
        with tempfile.TemporaryDirectory() as d:
            roms = Path(d) / "roms"
            (roms / "ports" / "ftl" / "data").mkdir(parents=True)
            port = {"id": "ftl", "title": "FTL", "version": "1.0", "game_files": ["ftl/data/ftl.dat"], "instructions": ["Copy it."]}
            app = SimpleNamespace(mode="shelf", menu=None, cfg=SimpleNamespace(data_dir=d, roms_dir=str(roms)))
            real = ps.cached
            ps.cached = lambda data: [port]
            try:
                self.assertTrue(ui._files_popup(app, {"id": "ftl", "version": "1.0"}))
                self.assertEqual(app.menu.title, "FTL 1.0 installed")
                app.menu = None
                (roms / "ports" / "ftl" / "data" / "ftl.dat").write_bytes(b"x")
                self.assertFalse(ui._files_popup(app, {"id": "ftl", "version": "1.0"}))      # files there: just the note
                self.assertIsNone(app.menu)
                port["game_files"] = []
                self.assertFalse(ui._files_popup(app, {"id": "ftl", "version": "1.0"}))      # needs none
                app.mode = "game"
                port["game_files"] = ["ftl/data/other.dat"]
                self.assertFalse(ui._files_popup(app, {"id": "ftl", "version": "1.0"}))      # never over a game
            finally:
                ps.cached = real


class RescanTest(unittest.TestCase):
    """A library rescan only when a port came or went (owner, 2026-12-15)."""

    def test_only_when_added_or_removed(self):
        import tempfile
        from types import SimpleNamespace
        from cartshelf import port_store_ui as ui
        with tempfile.TemporaryDirectory() as d:
            roms = Path(d) / "roms"
            (roms / "ports").mkdir(parents=True)
            port = {"id": "ftl", "title": "FTL", "version": "1.0", "sh": "FTL.sh"}
            app = SimpleNamespace(cfg=SimpleNamespace(data_dir=d, roms_dir=str(roms)))
            real = ps.cached
            ps.cached = lambda data: [port]
            try:
                self.assertTrue(ui._added_or_removed(app, {"kind": "install", "id": "ftl"}))
                self.assertFalse(ui._added_or_removed(app, {"kind": "update", "id": "ftl"}))
                self.assertFalse(ui._added_or_removed(app, {"kind": "check", "id": ""}))
                self.assertTrue(ui._added_or_removed(app, {"kind": "rollback", "id": "ftl"}))     # first install undone
                (roms / "ports" / "FTL.sh").write_text("#!/bin/sh\n")
                self.assertFalse(ui._added_or_removed(app, {"kind": "rollback", "id": "ftl"}))    # back to 1.0, still there
            finally:
                ps.cached = real


class PcSourceTest(unittest.TestCase):
    """pc_source (PC Helper hint) survives check_store into the SP's cached store.json; a bad one is dropped."""

    def test_kept_and_checked(self):
        base = {"id": "ftl", "sh": "FTL.sh", "sha256": "a" * 64, "version": "1", "release": "ftl-1", "asset": "ftl-1.zip"}
        good = {"steam_appid": 212680, "copy": [{"from": "data/ftl.dat", "to": "ftl/gamedata/"}]}
        got = ps.check_store({"format": 1, "ports": [dict(base, pc_source=good)]})["ports"][0]
        self.assertEqual(got["pc_source"], good)
        for bad in ({"steam_appid": 0, "copy": good["copy"]}, {"steam_appid": 1, "copy": [{"from": "../x", "to": "y"}]}, "x"):
            got = ps.check_store({"format": 1, "ports": [dict(base, pc_source=bad)]})["ports"][0]
            self.assertNotIn("pc_source", got)
