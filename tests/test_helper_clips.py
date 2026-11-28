"""Your own clips always win and are never downloaded over (scrapehelper/clips.py), and the guide page."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cartshelf.scraper import Accounts  # noqa: E402
from scrapehelper import cards, covers, formatter, jobs, plan, sgdb, store  # noqa: E402
from scrapehelper.clips import Clips  # noqa: E402

sys.path.insert(0, str(ROOT / "tests"))
import test_scrape_helper as helper_tests  # noqa: E402

FFMPEG = formatter.find_ffmpeg()

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.update_idletasks()
    _r.destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False

MP4 = b"\0\0\0\x18ftypmp42" + b"\0" * 2000
REL = "gba/Game.mp4"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"CARTSHELF_HELPER_HOME": str(self.root / "home")})
        env.start()
        self.addCleanup(env.stop)
        (self.root / "system").mkdir()
        self.card = cards.Card(self.root)
        for sid, name in (("gba", "Game.gba"), ("ports", "Celeste.sh")):
            (self.card.roms / sid).mkdir(parents=True)
            (self.card.roms / sid / name).write_bytes(b"x")
        self.vdir = self.card.data / "videos"
        for sid in ("gba", "ports"):
            (self.vdir / sid).mkdir(parents=True)
        self.mp4 = self.vdir / REL
        self.originals = self.vdir / "_originals" / "gba"

    def retro(self, replace=True, data=MP4):
        def net(url):
            if "jeuInfos.php" in url:
                return helper_tests.ss_answer([{"type": "video", "region": "wor", "url": "https://ss/v.mp4"}])
            return (200, data) if url.endswith("v.mp4") else (404, b"")
        job = jobs.RetroJob(self.card, Accounts(ss_devid="d", ss_devpassword="p"), systems=["gba"], art=False,
                            videos=True, replace=replace, get=net, pause=0, ffmpeg="")
        job.run()
        return job

    def clip(self, path, *codec, seconds=2, size="640x480"):
        formatter._run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=30:d={seconds}",
                        *codec, str(path)], check=True)
        return path

    def fit(self, **kw):
        job = formatter.FormatJob(self.card, pictures=False, ffmpeg=FFMPEG, **kw)
        job.run()
        return job

    def kept(self):
        return sorted(f.name for f in self.originals.iterdir()) if self.originals.is_dir() else []


class ReplaceTests(Base):
    def test_replace_never_touches_an_own_mp4(self):
        self.mp4.write_bytes(b"mine")
        job = self.retro()
        self.assertEqual(self.mp4.read_bytes(), b"mine")
        self.assertEqual((job.progress.found, job.progress.skipped), (0, 1))

    def test_replace_puts_nothing_beside_an_own_clip_in_another_format(self):
        for ext in (".mkv", ".webm", ".avi"):
            own = self.mp4.with_suffix(ext)
            own.write_bytes(b"mine")
            self.retro()
            self.assertFalse(self.mp4.exists(), ext)
            own.unlink()

    def test_replace_still_replaces_the_helpers_own_download(self):
        self.retro(replace=False)
        self.assertEqual(self.mp4.read_bytes(), MP4)
        self.retro(data=MP4 + b"new")
        self.assertEqual(self.mp4.read_bytes(), MP4 + b"new")
        self.assertEqual(self.kept(), [])

    def test_a_clip_pasted_over_the_helpers_download_is_the_users(self):
        self.retro(replace=False)
        self.mp4.write_bytes(b"pasted over it")
        self.retro()
        self.assertEqual(self.mp4.read_bytes(), b"pasted over it")

    def test_a_same_size_clip_with_another_date_is_the_users_too(self):
        self.retro(replace=False)
        os.utime(self.mp4, (1e9, 1e9))
        self.assertTrue(Clips(self.vdir).own(REL))

    def test_a_cards_coarse_dates_dont_make_a_download_the_users(self):
        self.retro(replace=False)
        t = self.mp4.stat().st_mtime
        os.utime(self.mp4, (t - 1.9, t - 1.9))
        self.assertFalse(Clips(self.vdir).own(REL))

    def test_a_cover_from_before_the_list_is_kept_as_a_copy(self):
        self.mp4.write_bytes(b"cover, or mine?")
        covers.save_record(self.vdir, {REL: {"grid": 9}})
        self.retro(replace=False)
        self.assertEqual(self.mp4.read_bytes(), MP4)
        self.assertEqual((self.originals / "Game.mp4").read_bytes(), b"cover, or mine?")

    def test_a_damaged_list_counts_everything_as_own(self):
        self.mp4.write_bytes(b"x")
        for text in ("{", "[]", '{"gba/Game.mp4": null}', '{"gba/Game.mp4": ["a", "b"]}', '{"gba/Game.mp4": [1]}'):
            (self.vdir / "_helper.json").write_text(text)
            self.assertTrue(Clips(self.vdir).own(REL), text)

    def test_dots_in_a_name_are_not_an_extension(self):
        (self.vdir / "gba" / "Game v1.0.mkv").write_bytes(b"x")
        c = Clips(self.vdir)
        self.assertTrue(c.own("gba/Game v1.0.mp4"))
        self.assertFalse(c.own("gba/Game v1.1.mp4"))

    def test_the_plan_doesnt_count_own_clips(self):
        acc = mock.Mock(wraps=Accounts(), ss_ready=True)

        def new():
            return next(r for r in plan.count(self.card, plan.Want(replace=True), acc, True)
                        if r.sid == "gba").new_videos
        self.assertEqual(new(), 1)
        self.mp4.write_bytes(b"mine")
        self.assertEqual(new(), 0)


@unittest.skipUnless(FFMPEG, "no ffmpeg on this PC")
class FitTests(Base):
    def test_an_own_mkv_wins_over_the_helpers_mp4(self):
        self.retro(replace=False)
        own = self.clip(self.mp4.with_suffix(".mkv"), "-c:v", "ffv1")
        job = self.fit()
        self.assertEqual((job.stats["videos"], job.stats["failed"]), (1, 0))
        self.assertFalse(own.exists())
        self.assertTrue(formatter.small_enough(formatter.probe(FFMPEG, self.mp4)))
        self.assertEqual(self.kept(), [])                       # the helper's own download isn't kept
        before = self.mp4.read_bytes()
        self.retro()                                            # and now it's the user's
        self.assertEqual(self.mp4.read_bytes(), before)

    def test_two_own_clips_of_one_game_are_both_kept(self):
        self.clip(self.mp4, "-c:v", "mpeg4", seconds=1)
        first = self.mp4.read_bytes()
        self.clip(self.mp4.with_suffix(".mkv"), "-c:v", "ffv1")
        self.originals.mkdir(parents=True)
        (self.originals / "Game.mp4").write_bytes(b"an older original")
        self.fit()
        self.assertEqual((self.originals / "Game.mp4").read_bytes(), b"an older original")
        self.assertEqual((self.originals / "Game (2).mp4").read_bytes(), first)
        self.assertAlmostEqual(formatter.probe(FFMPEG, self.mp4)["seconds"], 2, delta=0.3)

    def test_with_originals_kept_the_fitted_clip_plays(self):
        from cartshelf.library import scan_system
        from cartshelf.systems import BY_ID
        self.clip(self.mp4.with_suffix(".mkv"), "-c:v", "ffv1")
        self.fit(settings=formatter.VideoSettings(keep_originals=True))
        self.assertEqual(self.kept(), ["Game.mkv"])
        game = scan_system(BY_ID["gba"], self.card.roms, self.card.data / "labels")[0]
        self.assertEqual(game.video, self.mp4)

    def test_a_clip_that_cant_be_converted_changes_nothing(self):
        self.mp4.write_bytes(b"mine")
        self.mp4.with_suffix(".mkv").write_bytes(b"not a video")
        job = self.fit()
        self.assertEqual(job.stats["failed"], 1)
        self.assertEqual(self.mp4.read_bytes(), b"mine")
        self.assertTrue(self.mp4.with_suffix(".mkv").exists())
        self.assertEqual(self.kept(), [])

    def test_fitting_the_helpers_download_keeps_it_the_helpers(self):
        self.clip(self.mp4, "-c:v", "mpeg4")
        c = Clips(self.vdir)
        c.add(REL)
        c.save()
        self.fit()
        self.assertFalse(Clips(self.vdir).own(REL))

    def test_fitting_an_unclear_old_cover_leaves_it_unclear(self):
        self.clip(self.mp4, "-c:v", "mpeg4")
        covers.save_record(self.vdir, {REL: {"grid": 9}})
        self.fit()
        self.assertTrue(Clips(self.vdir).unclear(REL))

    def test_an_own_clip_fitted_over_an_old_cover_is_the_users(self):
        self.clip(self.mp4, "-c:v", "mpeg4", seconds=1)
        covers.save_record(self.vdir, {REL: {"grid": 9}})
        self.clip(self.mp4.with_suffix(".webm"), "-c:v", "libvpx")
        self.fit()
        self.assertTrue(Clips(self.vdir).own(REL))
        self.assertEqual(self.kept(), ["Game.mp4"])


@unittest.skipUnless(FFMPEG, "no ffmpeg on this PC")
class CoverTests(Base):
    def run_covers(self):
        src = self.clip(self.root / "a.webm", "-c:v", "libvpx", size="600x900")
        net = helper_tests.FakeAnimated(src.read_bytes())
        job = covers.CoversJob(self.card, sgdb.Client("k", self.root / "cache", net),
                               covers.games_for(self.card, ["ports"]), ffmpeg=FFMPEG, replace=True)
        job.run()
        return job

    def test_a_cover_pasted_over_is_the_users(self):
        mp4 = self.vdir / "ports" / "Celeste.mp4"
        self.assertEqual(self.run_covers().progress.found, 1)
        self.assertEqual(self.run_covers().progress.found, 1)      # its own cover: replaced as before
        mp4.write_bytes(b"pasted over it")
        self.assertEqual(self.run_covers().progress.found, 0)
        self.assertEqual(mp4.read_bytes(), b"pasted over it")

    def test_no_cover_beside_an_own_clip_even_with_an_old_record(self):
        self.run_covers()
        mp4 = self.vdir / "ports" / "Celeste.mp4"
        mp4.unlink()
        mp4.with_suffix(".avi").write_bytes(b"mine")
        self.assertEqual(self.run_covers().progress.found, 0)
        self.assertFalse(mp4.exists())


@unittest.skipUnless(HAVE_TK, "no display")
class GuideTests(Base):
    def test_the_guide_lists_every_shelf_opens_its_folder_and_closes(self):
        from scrapehelper import ui
        with mock.patch.object(cards, "pc_place", return_value=None):
            root = tk.Tk()
            root.withdraw()
            try:
                w = ui.Window(root, store.Settings())
                w.set_cards([], "")
                w.show_guide()                                  # no card yet: the list, but nothing to open
                w.clip_list.selection_set("gba")
                w._clip_button()
                self.assertEqual(str(w.clip_open.cget("state")), "disabled")
                w.forward()
                w.set_cards([self.card], str(self.root))
                w.show_guide()
                self.assertEqual(list(w.clip_list.get_children()), [s.id for s in cards.systems_for(self.card)])
                self.assertEqual((w.page_title.cget("text"), w.next.cget("text")), ("Use your own clips", "Close"))
                w.clip_list.selection_set("snes")
                w._clip_button()
                self.assertEqual(str(w.clip_open.cget("state")), "normal")
                with mock.patch.object(os, "startfile", create=True) as opened:
                    w.open_clips()
                opened.assert_called_once_with(str(self.vdir / "snes"))
                self.assertTrue((self.vdir / "snes").is_dir())
                w.forward()
                self.assertEqual((w.step, w.guide_on, w.guide.winfo_manager()), (0, False, ""))
                self.assertEqual(w.page_title.cget("text"), w.TITLES[0][0])
                w.forward()
                self.assertEqual(w.step, 1)
            finally:
                root.destroy()


if __name__ == "__main__":
    unittest.main()
