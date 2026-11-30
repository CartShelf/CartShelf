"""FFmpeg on first need, never bundled (owner, 2026-11-28: "Don't bundle it"; cartshelf/ffmpeg_get.py). A made-up zip
from a fake opener: nothing is downloaded, and the data folder is a temp folder."""
import hashlib
import io
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cartshelf import ffmpeg_get, video  # noqa: E402

TOP = "ffmpeg-n9.0.2-61-gd59078794d-win64-lgpl-shared-9.0"


def zip_bytes(extra=(), exe=True) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        if exe:
            z.writestr(f"{TOP}/bin/ffmpeg.exe", b"MZ ffmpeg")
        z.writestr(f"{TOP}/bin/avcodec-63.dll", b"MZ dll")
        z.writestr(f"{TOP}/bin/ffplay.exe", b"MZ not wanted")
        z.writestr(f"{TOP}/LICENSE.txt", b"GNU LESSER GENERAL PUBLIC LICENSE")
        z.writestr(f"{TOP}/doc/ffmpeg.html", b"<html>")
        for name, data in extra:
            z.writestr(name, data)
    return buf.getvalue()


class Served:
    def __init__(self, data: bytes, fail=None):
        self.data, self.fail, self.asked = data, fail, []

    def __call__(self, url):
        self.asked.append(url)
        if self.fail:
            raise self.fail
        return io.BytesIO(self.data)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.appdata = Path(tmp.name) / "appdata"            # never the owner's real %APPDATA% (the old-folder look)
        env = mock.patch.dict(os.environ, {"CARTSHELF_PC_DATA": str(self.data), "APPDATA": str(self.appdata)})
        env.start()
        self.addCleanup(env.stop)
        ffmpeg_get._ROOT.clear()
        self.addCleanup(ffmpeg_get._ROOT.clear)

    def fetch(self, data: bytes, sha=None, size=None, fail=None):
        served = Served(data, fail)
        f = ffmpeg_get.Fetch(url="https://example.invalid/ff.zip", size=len(data) if size is None else size,
                             sha256=sha or hashlib.sha256(data).hexdigest(), opener=served)
        f.run()                                   # here, not on a thread: the test waits for nothing
        return f, served


class FetchTests(Base):
    def test_the_pinned_file_installs_only_what_is_needed(self):
        f, served = self.fetch(zip_bytes([(f"{TOP}/bin/../../evil.dll", b"x"), ("other/bin/x.dll", b"x")]))
        self.assertEqual((f.state, served.asked), ("done", ["https://example.invalid/ff.zip"]))
        base = self.data / "ffmpeg"
        self.assertEqual(sorted(p.name for p in (base / "bin").iterdir()), ["avcodec-63.dll", "ffmpeg.exe"])
        self.assertEqual(ffmpeg_get.installed(), str(base / "bin" / "ffmpeg.exe"))
        self.assertIn("LESSER", (base / "LICENSE.txt").read_text())
        src = (base / "SOURCE.txt").read_text(encoding="utf-8")
        self.assertIn("doesn't distribute FFmpeg", src)
        self.assertIn(ffmpeg_get.SOURCE_CODE, src)
        self.assertFalse((self.data / "evil.dll").exists())
        self.assertEqual(sorted(p.name for p in base.iterdir()), ["LICENSE.txt", "SOURCE.txt", "bin"])

    def test_a_file_that_isnt_the_published_one_installs_nothing(self):
        f, _ = self.fetch(zip_bytes(), sha="0" * 64)
        self.assertEqual(f.state, "failed")
        self.assertIn("check failed", f.message)
        self.assertIsNone(ffmpeg_get.installed())
        self.assertEqual([p.name for p in (self.data / "ffmpeg").iterdir()], [])          # no .part left behind

    def test_offline_says_so_and_installs_nothing(self):
        f, _ = self.fetch(b"", fail=urllib.error.URLError("no network"))
        self.assertEqual(f.state, "failed")
        self.assertIn("offline", f.message)
        self.assertIsNone(ffmpeg_get.installed())

    def test_too_big_or_cut_short(self):
        data = zip_bytes()
        self.assertIn("bigger", self.fetch(data, size=len(data) - 1)[0].message)
        self.assertIn("part way", self.fetch(data, size=len(data) + 10)[0].message)
        self.assertIsNone(ffmpeg_get.installed())

    def test_a_zip_without_ffmpeg_exe(self):
        f, _ = self.fetch(zip_bytes(exe=False))
        self.assertEqual(f.state, "failed")
        self.assertIsNone(ffmpeg_get.installed())

    def test_stop(self):
        data = zip_bytes()
        f = ffmpeg_get.Fetch(url="u", size=len(data), sha256=hashlib.sha256(data).hexdigest(), opener=Served(data))
        f.cancel()
        f.run()
        self.assertEqual(f.message, "Stopped. Nothing was installed.")
        self.assertIsNone(ffmpeg_get.installed())

    def test_progress_from_another_thread(self):
        data = zip_bytes()
        f = ffmpeg_get.Fetch(url="u", size=len(data), sha256=hashlib.sha256(data).hexdigest(), opener=Served(data))
        f.start()
        f.join(30)
        self.assertEqual((f.state, f.done, f.total), ("done", len(data), len(data)))


class ChoiceTests(Base):
    def test_the_answer_is_remembered(self):
        self.assertEqual(ffmpeg_get.choice(), "")
        self.assertTrue(ffmpeg_get.should_ask())
        ffmpeg_get.set_choice("not now")
        self.assertEqual(ffmpeg_get.choice(), "not now")
        self.assertFalse(ffmpeg_get.should_ask())
        (self.data / "ffmpeg" / "choice.json").write_text("{not json")
        self.assertEqual(ffmpeg_get.choice(), "")

    def test_the_apps_own_folder_wins(self):
        other = self.data.parent / "elsewhere"
        ffmpeg_get.use(other)
        self.assertEqual(ffmpeg_get.folder(), other / "ffmpeg")

    def test_the_pin(self):
        self.assertTrue(ffmpeg_get.URL.startswith("https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/"
                                                  "autobuild-"))
        self.assertIn("lgpl-shared", ffmpeg_get.URL)
        self.assertNotIn("latest", ffmpeg_get.URL)                 # a dated release: its file never changes
        self.assertEqual(len(ffmpeg_get.SHA256), 64)
        self.assertIn(f"about {round(ffmpeg_get.SIZE / 1e6)} MB", ffmpeg_get.ASK)

    def test_nothing_starts_by_itself(self):
        before = threading.active_count()
        import importlib
        importlib.reload(ffmpeg_get)
        self.assertEqual(threading.active_count(), before)


class RenameTests(Base):
    """%APPDATA%/RetroShelf -> %APPDATA%/CartShelf (2026-11-29): new downloads go to CartShelf, an old one is still used."""

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"CARTSHELF_PC_DATA": ""})
        env.start()
        self.addCleanup(env.stop)
        self.new, self.old = self.appdata / "CartShelf", self.appdata / "RetroShelf"

    def put_exe(self, home: Path) -> str:
        exe = home / "ffmpeg" / "bin" / "ffmpeg.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"MZ")
        return str(exe)

    def test_the_data_folder_follows_the_apps_rule(self):
        self.assertEqual(ffmpeg_get.data_root(), self.new)              # neither yet: CartShelf
        self.old.mkdir(parents=True)
        self.assertEqual(ffmpeg_get.data_root(), self.old)              # CartShelf PC not started since the rename
        self.new.mkdir()
        self.assertEqual(ffmpeg_get.data_root(), self.new)              # moved: CartShelf

    def test_a_copy_in_the_old_folder_is_used_and_not_fetched_again(self):
        self.new.mkdir(parents=True)
        exe = self.put_exe(self.old)
        self.assertEqual(ffmpeg_get.installed(), exe)
        self.assertFalse(ffmpeg_get.should_ask())
        self.assertEqual(ffmpeg_get.folder(), self.new / "ffmpeg")      # a new download would go to CartShelf
        ffmpeg_get.use(self.new)                                        # the app's own data folder: the same
        self.assertEqual(ffmpeg_get.installed(), exe)
        if sys.platform == "win32":
            with mock.patch.object(video.shutil, "which", return_value=None),                     mock.patch.dict(os.environ, {"CARTSHELF_FFMPEG": ""}):
                self.assertEqual(video.ffmpeg(), exe)

    def test_the_new_folders_copy_comes_first(self):
        self.new.mkdir(parents=True)
        self.put_exe(self.old)
        exe = self.put_exe(self.new)
        self.assertEqual(ffmpeg_get.installed(), exe)

    def test_an_answer_given_before_the_rename_still_counts(self):
        (self.old / "ffmpeg").mkdir(parents=True)
        (self.old / "ffmpeg" / "choice.json").write_text('{"choice": "not now"}', encoding="utf-8")
        self.new.mkdir()
        self.assertEqual(ffmpeg_get.choice(), "not now")
        ffmpeg_get.set_choice("yes")                                     # a new answer: saved in CartShelf, and wins
        self.assertTrue((self.new / "ffmpeg" / "choice.json").is_file())
        self.assertEqual(ffmpeg_get.choice(), "yes")

    def test_a_download_lands_in_cartshelf(self):
        self.new.mkdir(parents=True)
        self.old.mkdir()
        data = zip_bytes()
        f = ffmpeg_get.Fetch(url="u", size=len(data), sha256=hashlib.sha256(data).hexdigest(), opener=Served(data))
        f.run()
        self.assertEqual(ffmpeg_get.installed(), str(self.new / "ffmpeg" / "bin" / "ffmpeg.exe"))
        self.assertFalse((self.old / "ffmpeg").exists())


class FindTests(Base):
    def install(self):
        exe = self.data / "ffmpeg" / "bin" / "ffmpeg.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"MZ")
        return str(exe)

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_found_last_after_todays_search(self):
        exe = self.install()
        ffmpeg_get.use(self.data)                              # CartShelf PC (main.py's PC branch)
        with mock.patch.object(video.shutil, "which", return_value=None), \
                mock.patch.dict(os.environ, {"CARTSHELF_FFMPEG": ""}):
            self.assertEqual(video.ffmpeg(), exe)
            self.assertIsNone(video.ffmpeg(fetched=False))
        with mock.patch.object(video.shutil, "which", return_value=r"C:\tools\ffmpeg.exe"):
            self.assertEqual(video.ffmpeg(), r"C:\tools\ffmpeg.exe")             # today's search first

    def test_never_for_the_handheld_or_android(self):
        """Only CartShelf PC calls use(): other profiles never look in %APPDATA% (where the PC's own copy can be)."""
        self.install()
        (self.appdata / "CartShelf" / "ffmpeg" / "bin").mkdir(parents=True)
        (self.appdata / "CartShelf" / "ffmpeg" / "bin" / "ffmpeg.exe").write_bytes(b"MZ")
        (self.appdata / "RetroShelf" / "ffmpeg" / "bin").mkdir(parents=True)
        (self.appdata / "RetroShelf" / "ffmpeg" / "bin" / "ffmpeg.exe").write_bytes(b"MZ")
        self.assertFalse(ffmpeg_get.in_use())
        with mock.patch.object(video.shutil, "which", return_value=None), \
                mock.patch.dict(os.environ, {"CARTSHELF_FFMPEG": "", "CARTSHELF_PROFILE": "android"}), \
                mock.patch.object(video.sys, "platform", "win32"), \
                mock.patch.object(ffmpeg_get, "installed", side_effect=AssertionError("looked in %APPDATA%")):
            self.assertIsNone(video.ffmpeg())

    def test_the_helper_looks_there_last(self):
        from scrapehelper import formatter
        exe = self.install()
        with mock.patch.object(video, "ffmpeg", return_value=None), \
                mock.patch.object(formatter.Path, "glob", return_value=iter(())), \
                mock.patch.object(formatter.sys, "argv", [str(self.data / "nowhere" / "x.py")]), \
                mock.patch.object(formatter.sys, "executable", str(self.data / "nowhere" / "python.exe")):
            self.assertEqual(formatter.find_ffmpeg(), exe)


class PackagingTests(unittest.TestCase):
    """Public downloads leave FFmpeg out; only the owner's own build adds it (--with-ffmpeg)."""

    def setUp(self):
        sys.path.insert(0, str(ROOT / "tools"))

    def test_the_readmes_say_where_ffmpeg_comes_from(self):
        import make_pc
        public, own = make_pc.readme(False), make_pc.readme(True)
        self.assertIn("doesn't include it", public)
        self.assertNotIn("in the ffmpeg folder", public)
        self.assertNotIn("the ffmpeg folder)", public)
        self.assertIn("in the ffmpeg folder", own)
        for text in (public, own):
            self.assertNotIn("@FFMPEG", text)
        import make_scrape_helper as msh
        self.assertIn("doesn't include it", msh.FFMPEG_FETCHED)
        self.assertIn(f"about {round(ffmpeg_get.SIZE / 1e6)} MB", msh.FFMPEG_FETCHED)   # follows the pin

    def test_assemble_adds_ffmpeg_only_when_asked(self):
        import make_pc
        with tempfile.TemporaryDirectory() as t:
            frozen = Path(t) / "frozen"
            (frozen / "_internal").mkdir(parents=True)
            (frozen / "RetroShelf.exe").write_bytes(b"MZ")  # RENAME-STEP2
            for with_ff in (False, True):
                out, z = Path(t) / f"out{with_ff}", Path(t) / f"b{with_ff}.zip"
                with mock.patch.object(make_pc, "add_ffmpeg") as added,                         mock.patch.object(make_pc, "ffmpeg_build", return_value=None),                         mock.patch.dict(sys.modules, {"licence_texts": mock.Mock()}):
                    make_pc.assemble(frozen, out, z, with_ffmpeg=with_ff)
                self.assertEqual(added.called, with_ff)
                self.assertEqual("doesn't include it" in (out / "README.txt").read_text(encoding="utf-8"), not with_ff)

    def test_the_build_commands_default_to_no_ffmpeg(self):
        for name in ("make_pc.py", "make_scrape_helper.py"):
            src = (ROOT / "tools" / name).read_text(encoding="utf-8")
            self.assertIn('"--with-ffmpeg", action="store_true"', src, name)
        src = (ROOT / "tools" / "make_scrape_helper.py").read_text(encoding="utf-8")
        self.assertIn("a.with_ffmpeg and not a.no_ffmpeg", src)


try:
    import tkinter as tk
    _r = tk.Tk()
    _r.update_idletasks()
    _r.destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False


class FakeFetch:
    """A download that finishes when told (no thread, no network)."""
    made = []

    def __init__(self):
        self.done, self.total, self.state, self.message, self.alive = 0, 100, "downloading", "", False
        FakeFetch.made.append(self)

    def start(self):
        self.alive = True

    def is_alive(self):
        return self.alive


@unittest.skipUnless(HAVE_TK, "no display")
class HelperLineTests(Base):
    def setUp(self):
        super().setUp()
        from scrapehelper import cards, formatter, store, ui
        home = mock.patch.dict(os.environ, {"CARTSHELF_HELPER_HOME": str(self.data.parent / "home")})
        home.start()
        self.addCleanup(home.stop)
        (self.data.parent / "card" / "system").mkdir(parents=True)
        card = cards.Card(self.data.parent / "card")
        self.found = None
        for p in (mock.patch.object(cards, "pc_place", return_value=None),
                  mock.patch.object(cards, "find_cards", return_value=[]),
                  mock.patch.object(formatter, "find_ffmpeg", side_effect=lambda: self.found),
                  mock.patch.object(ffmpeg_get, "Fetch", FakeFetch)):
            p.start()
            self.addCleanup(p.stop)
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(lambda: (self.root.update(), self.root.destroy()))
        self.w = ui.Window(self.root, store.Settings())
        self.w.set_cards([card], str(card.root))
        self.w.v["videos"].set(True)
        self.w._changed()

    def shown(self):
        return [bool(box.winfo_manager()) for box, _, _ in self.w.notices]

    def test_the_line_asks_inline(self):
        self.assertTrue(all(self.shown()))
        text = self.w.notices[0][1].cget("text")
        self.assertTrue(text.startswith(ffmpeg_get.ASK))
        parts = self.w.ff_parts[0]
        self.assertEqual((parts["get"].cget("text"), parts["later"].winfo_manager()), ("Get it", "pack"))

    def test_not_now_is_remembered_and_quiet(self):
        self.w.ffmpeg_not_now()
        self.assertEqual(ffmpeg_get.choice(), "not now")
        self.assertTrue(all(self.shown()))                                     # one quiet line, Get it still there
        parts = self.w.ff_parts[0]
        self.assertEqual((parts["head"].winfo_manager(), parts["later"].winfo_manager()), ("", ""))
        self.assertIn("No FFmpeg", self.w.notices[0][1].cget("text"))
        self.assertEqual(str(parts["get"].cget("state")), "normal")

    def test_get_it_downloads_with_progress_and_the_line_goes(self):
        FakeFetch.made.clear()
        self.w.get_ffmpeg()
        self.assertEqual(ffmpeg_get.choice(), "yes")
        f = FakeFetch.made[-1]
        parts = self.w.ff_parts[0]
        self.assertEqual((parts["bar"].winfo_manager(), str(parts["get"].cget("state"))), ("pack", "disabled"))
        f.done = 40
        self.w._ffmpeg_progress()
        self.assertEqual(parts["said"].cget("text"), "0 of 0 MB")              # 40 of 100 bytes
        self.assertEqual(float(parts["bar"].cget("value")), 40.0)
        f.alive, f.state, f.message = False, "done", "FFmpeg is ready: video previews work now."
        self.found = str(self.data / "ffmpeg" / "bin" / "ffmpeg.exe")
        self.w._ffmpeg_progress()
        self.assertEqual(self.shown(), [False] * len(self.shown()))           # without a restart

    def test_a_failed_download_says_why_and_offers_it_again(self):
        FakeFetch.made.clear()
        self.w.get_ffmpeg()
        f = FakeFetch.made[-1]
        f.alive, f.state, f.message = False, "failed", "Couldn't reach GitHub (offline?)."
        self.w._ffmpeg_progress()
        parts = self.w.ff_parts[0]
        self.assertTrue(all(self.shown()))
        self.assertIn("offline", parts["said"].cget("text"))
        self.assertEqual(str(parts["get"].cget("state")), "normal")


if __name__ == "__main__":
    unittest.main()
