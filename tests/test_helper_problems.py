"""The Scrape Helper's "video tools are missing" notice and the Done page's Problems list."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cartshelf import scraper  # noqa: E402
from cartshelf.scraper import Accounts  # noqa: E402
from scrapehelper import cards, covers, formatter, jobs, plan, problems, sgdb, store  # noqa: E402

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.update_idletasks()
    _r.destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False


class Job:
    def __init__(self, *found):
        self.problems = [problems.Problem(*f) for f in found]


class ReasonTests(unittest.TestCase):
    def check(self, exc, text):
        self.assertEqual(problems.reason(exc), text)

    def test_plain_words_for_each_kind(self):
        self.check(scraper.ScrapeError("network error at https://api.screenscraper.fr/api2/jeuInfos.php: timed out"),
                   "ScreenScraper didn't answer in time")
        self.check(sgdb.SGDBError("network error: getaddrinfo failed"),
                   "SteamGridDB couldn't be reached, check the internet connection")
        self.check(sgdb.SGDBError("SteamGridDB says too many requests. Wait a while, then try again."),
                   "SteamGridDB got too many requests, try again later")
        self.check(sgdb.SGDBError("cover 42 did not download (503)"), "SteamGridDB answered with an error (503)")
        self.check(scraper.ScrapeError("TheGamesDB answered 500"), "TheGamesDB answered with an error (500)")
        self.check(sgdb.BadKey("SteamGridDB refused the API key. Check it on your SteamGridDB profile."),
                   "SteamGridDB refused the API key")
        self.check(scraper.StopScraping("ScreenScraper daily limit reached. Try again tomorrow."),
                   "ScreenScraper's daily limit is reached, try again tomorrow")
        self.check(OSError(28, "No space left on device"), "the disk is full")
        self.check(PermissionError(13, "no"), "the file couldn't be saved, it's in use or read-only")
        self.check(FileNotFoundError(2, "gone"), "the card, folder or file isn't there any more")
        self.check(KeyError("x"), "something went wrong (KeyError)")

    def test_every_stop_message_of_the_services_has_its_own_sentence(self):
        import re
        src = (ROOT / "cartshelf" / "scraper.py").read_text(encoding="utf-8")
        said = re.findall(r'raise StopScraping\("([^"]+)"', src)
        self.assertGreaterEqual(len(said), 6)
        for text in said:
            self.assertNotIn("unexpected", problems.reason(scraper.StopScraping(text)), text)

    def test_no_address_path_or_account_ever_shown(self):
        secret = "https://api.screenscraper.fr/x?ssid=joe&sspassword=hunter2 C:\\" "Users\\joe\\roms"
        for exc in (scraper.ScrapeError(secret), scraper.StopScraping(secret), sgdb.SGDBError(secret),
                    sgdb.BadKey(secret), OSError(22, secret), PermissionError(13, secret), ValueError(secret),
                    RuntimeError(secret), scraper.ScrapeError(f"ScreenScraper answered 500: {secret}")):
            said = problems.reason(exc)
            for word in ("http", "joe", "hunter2", "Users", "/x", "ssid"):
                self.assertNotIn(word, said)
        self.assertNotIn("joe", problems.convert_reason(secret))


class LinesTests(unittest.TestCase):
    def test_same_reasons_together_most_first_three_names(self):
        a = Job(("Kirby", "slow"), ("Celeste", "busy"), ("Mario Kart", "slow"))
        b = Job(("Sonic", "slow"), ("Hades", "busy"), ("Zelda", "slow"))
        self.assertEqual(problems.lines([a, b], 6), ["4 failed: slow (Kirby, Mario Kart, Sonic and 1 more)",
                                                     "2 failed: busy (Celeste, Hades)"])

    def test_nothing_wrong_is_no_lines(self):
        self.assertEqual(problems.lines([Job(), object()], 0), [])

    def test_a_stopped_step_is_said_once(self):
        stop = ("", "SteamGridDB refused the API key")
        self.assertEqual(problems.lines([Job(stop), Job(stop)], 0), ["Stopped early: SteamGridDB refused the API key"])

    def test_failures_with_no_reason_are_still_counted(self):
        self.assertEqual(problems.lines([Job(("A", "x"))], 3)[1:], ["2 more failed for other reasons"])
        self.assertEqual(problems.lines([Job()], 2), ["2 failed, reason unknown"])
        self.assertEqual(problems.lines([Job((None, "x"), (None, "x"))], 2), ["2 failed: x"])

    def test_at_most_five_reasons(self):
        out = problems.lines([Job(*[(f"G{i}", f"r{i}") for i in range(8)])], 8)
        self.assertEqual(len(out), 6)
        self.assertEqual(out[-1], "3 more failed for other reasons")


class FfmpegTextTests(unittest.TestCase):
    def exe(self, files):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app = Path(tmp.name)
        for f in files:
            (app / f).parent.mkdir(parents=True, exist_ok=True)
            (app / f).write_bytes(b"x")
        return mock.patch.object(problems.sys, "executable", str(app / "ScrapeHelper" / "ScrapeHelper.exe"))

    def test_the_help_offers_no_reinstall(self):
        # public downloads don't bundle FFmpeg (2026-11-28): the line offers to get it, never "install / unzip again"
        for files in (["CartShelf.exe", "ScrapeHelper/ScrapeHelper.exe"], ["ScrapeHelper/ScrapeHelper.exe"]):
            with self.exe(files):
                text = problems.ffmpeg_help() + problems.ffmpeg_quiet()
                self.assertNotIn("installer", text)
                self.assertNotIn("unzip", text)
                self.assertIn("Pictures work without it", problems.ffmpeg_help())

    def test_only_ticked_options_that_need_it(self):
        for videos, anim, need in ((0, 0, False), (1, 0, True), (0, 1, True), (1, 1, True)):
            self.assertEqual(problems.needs_ffmpeg(plan.Want(art=True, tidy=True, shapes=True, videos=bool(videos),
                                                             covers=bool(anim))), need)

    def test_done_line_says_what_was_skipped(self):
        card = cards.Card(Path("nowhere"))
        acc = Accounts(ss_devid="d", ss_devpassword="p")
        cover = covers.CoversJob(card, None, [], ffmpeg="")
        video = jobs.RetroJob(card, acc, videos=True, ffmpeg="")
        fit = formatter.FormatJob(card, ffmpeg="")
        self.assertEqual(problems.ffmpeg_line([cover, video]), "Animated covers skipped and video previews "
                                                               "untrimmed: video tools are missing (ffmpeg).")
        self.assertIn("Video fitting skipped", problems.ffmpeg_line([fit]))
        self.assertEqual(problems.ffmpeg_line([formatter.FormatJob(card, videos=False, ffmpeg="")]), "")
        self.assertEqual(problems.ffmpeg_line([covers.CoversJob(card, None, [], ffmpeg="x")]), "")
        self.assertEqual(problems.ffmpeg_line([jobs.RetroJob(card, Accounts(), videos=True, ffmpeg="")]), "")


class JobTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for d in ("card/system", "card/roms/gba", "card/roms/ports"):
            (self.root / d).mkdir(parents=True)
        (self.root / "card/roms/gba/Kirby (USA).gba").write_bytes(b"\0" * 64)
        (self.root / "card/roms/ports/Celeste.sh").write_text("#!/bin/sh\n")
        self.card = cards.Card(self.root / "card")
        self.acc = Accounts(ss_devid="d", ss_devpassword="p")

    def test_pictures_and_videos_both_tell_why_and_both_count(self):
        def net(url):
            raise scraper.ScrapeError("network error at https://api.screenscraper.fr/x: timed out")
        job = jobs.RetroJob(self.card, self.acc, systems=["gba"], videos=True, get=net, pause=0, ffmpeg="")
        job.run()
        self.assertEqual([p.reason for p in job.problems], ["ScreenScraper didn't answer in time"] * 2)
        self.assertEqual(job.earlier[0].errors + job.progress.errors, 2)

    def test_a_picture_that_could_not_be_saved_is_counted(self):
        def net(url):
            return 404, b""
        job = jobs.RetroJob(self.card, Accounts(), systems=["gba"], get=net, pause=0)
        with mock.patch.object(scraper.ScrapeJob, "_art_for", lambda s, g: (b"x", "art")), \
                mock.patch.object(scraper, "save_label", side_effect=OSError(28, "full")):
            job.run()
        self.assertEqual(problems.lines([job], job.progress.errors), ["1 failed: the picture couldn't be saved"])

    def test_a_refused_key_is_a_stop(self):
        client = mock.Mock()
        client.search.side_effect = sgdb.BadKey("SteamGridDB refused the API key.")
        job = jobs.PortsJob(self.card, client)
        job.run()
        self.assertEqual(problems.lines([job]), ["Stopped early: SteamGridDB refused the API key"])

    def test_each_ports_failure_has_its_reason(self):
        client = mock.Mock()
        client.search.side_effect = sgdb.SGDBError("SteamGridDB answered 503")
        job = jobs.PortsJob(self.card, client)
        job.run()
        self.assertEqual(problems.lines([job], job.progress.errors),
                         ["1 failed: SteamGridDB answered with an error (503) (Celeste)"])


@unittest.skipUnless(HAVE_TK, "no display for tkinter")
class WindowTests(JobTests):
    def setUp(self):
        super().setUp()
        (self.root / "appdata").mkdir()
        env = {"CARTSHELF_HELPER_HOME": str(self.root / "home"), "APPDATA": str(self.root / "appdata"),
               "LOCALAPPDATA": str(self.root / "appdata")}
        for p in (mock.patch.dict(os.environ, env),
                  mock.patch.object(cards, "pc_place", return_value=None)):
            p.start()
            self.addCleanup(p.stop)
        self.ffmpeg = mock.patch.object(formatter, "find_ffmpeg", return_value=None)
        self.found = self.ffmpeg.start()
        self.addCleanup(self.ffmpeg.stop)
        from scrapehelper import ui
        self.root_w = tk.Tk()
        self.root_w.withdraw()
        self.addCleanup(self.close)
        self.w = ui.Window(self.root_w, store.Settings())
        self.w.set_cards([self.card], str(self.card.root))

    def close(self):
        if self.root_w:
            self.root_w.update()          # Tk's queued work first: none left for after the destroy
            self.root_w.destroy()
            self.root_w = None

    def shown(self):
        return [bool(box.winfo_manager()) for box, _, _ in self.w.notices]

    def tick(self, videos, anim):
        self.w.v["videos"].set(videos)
        self.w.v["covers"].set(anim)
        self.w._changed()

    def texts(self, frame):
        out = []
        for c in frame.winfo_children():
            try:
                out.append(str(c.cget("text")))
            except tk.TclError:
                pass
        return out

    def test_notice_only_when_a_ticked_option_needs_ffmpeg(self):
        self.tick(True, False)
        self.assertEqual(self.shown(), [True, True])
        self.tick(False, False)
        self.assertEqual(self.shown(), [False, False])
        self.tick(False, True)
        self.assertEqual(self.shown(), [True, True])
        self.found.return_value = "ffmpeg.exe"
        self.w.show(0)                                  # it's back: gone without a restart
        self.assertEqual(self.shown(), [False, False])

    def test_space_check_says_videos_may_be_bigger(self):
        self.tick(True, False)
        self.w.rows = [plan.Row("gba", "Game Boy Advance", 1)]
        self.w._show_space()
        self.assertIn("untrimmed are bigger", self.w.assume.cget("text"))
        self.found.return_value = "ffmpeg.exe"
        self.tick(True, False)
        self.w._show_space()
        self.assertIn("Real sizes vary. Click", self.w.assume.cget("text"))

    def test_done_page_is_unchanged_without_problems(self):
        job = jobs.RetroJob(self.card, Accounts(), systems=["gba"])
        job.progress.found = 5
        self.w.jobs_done = [job]
        self.w.show(4)
        self.assertFalse(self.w.trouble.winfo_manager())
        self.assertEqual(self.w.done_l.cget("text"), "Done. 5 new or fitted, 0 you already had, 0 not found.")

    def test_done_page_lists_problems_and_goes_back_to_none(self):
        job = covers.CoversJob(self.card, None, [], ffmpeg="")
        job.failed("Kirby", sgdb.SGDBError("network error: timed out"))
        job.progress.errors = 1
        self.w.jobs_done = [job]
        self.w.show(4)
        self.assertTrue(self.w.trouble.winfo_manager())
        self.assertEqual(self.texts(self.w.trouble), [
            "Problems", "1 failed: SteamGridDB didn't answer in time (Kirby)",
            "Animated covers skipped: video tools are missing (ffmpeg).",
            "Run it again any time: it carries on and skips what's already there."])
        self.w.jobs_done = []
        self.w.show(4)
        self.assertFalse(self.w.trouble.winfo_manager())

    def test_epic_covers_do_not_break_the_done_page(self):
        job = jobs.PortsJob(self.card, None)
        job.results = [{"title": "Salt", "status": "x"}, {"title": "C", "stem": "C", "status": "cart made"}]
        self.w.jobs_done = [job]
        self.w.show(4)
        self.assertEqual(len(self.w.tree.get_children()), 1)

    def test_a_crashed_step_is_listed_and_the_next_one_runs(self):
        bad, good = jobs.PortsJob(self.card, None), jobs.PortsJob(self.card, None)
        bad.run = mock.Mock(side_effect=KeyError("C:\\" "Users\\joe"))
        good.run = mock.Mock()
        self.w._run([("a", lambda: bad), ("b", lambda: good)])
        self.w.runner.join(10)
        self.w.poll()
        good.run.assert_called_once()
        self.assertIn("Stopped early: something went wrong (KeyError)", self.texts(self.w.trouble))

    def test_closing_the_window_cancels_its_timer(self):
        self.root_w.update()
        timer, cancelled, real = self.w._timer, [], self.root_w.after_cancel
        self.assertIn(timer, self.root_w.tk.call("after", "info"))
        with mock.patch.object(self.root_w, "after_cancel", lambda t: (cancelled.append(t), real(t))):
            self.close()
        self.assertEqual(cancelled, [timer])
        self.assertIsNone(self.w._timer)

    def test_earlier_pictures_count_too(self):
        job = jobs.RetroJob(self.card, Accounts())
        job.earlier = [scraper.Progress(found=2, errors=1, skipped=3, missing=4)]
        job.progress.found = 1
        self.w.job, self.w.jobs_done = None, [job]
        self.assertEqual(self.w._totals(), (3, 3, 4, 1))


if __name__ == "__main__":
    unittest.main()
