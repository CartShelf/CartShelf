"""pc.steam_trailers: in-label Steam trailers (PC build, 2026-11-22). Fake network and fake Player only:
no test here goes online or starts ffmpeg."""
import io
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import library_cache, video
from cartshelf.library import LinkGame
from cartshelf.pc import steam_trailers as st
from cartshelf.systems import PC_SYSTEMS

MASTER = "https://video.akamai.steamstatic.com/store_trailers/620/1/abc/hls_264_master.m3u8"
PLAYLIST = """#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",URI="hls_audio.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=2600000,RESOLUTION=940x528,AUDIO="a"
hls_264_0_video.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1000000,RESOLUTION=640x360,AUDIO="a"
hls_264_2_video.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1400000,RESOLUTION=854x480,AUDIO="a"
hls_264_1_video.m3u8
"""
LOWEST = "https://video.akamai.steamstatic.com/store_trailers/620/1/abc/hls_264_2_video.m3u8"


def appdetails(appid="620", movies=None, success=True):
    if movies is None:
        movies = [{"id": 1, "name": "Teaser", "highlight": False, "hls_h264": "https://video.akamai.steamstatic.com/other.m3u8"},
                  {"id": 2, "name": "Launch", "highlight": True, "hls_h264": MASTER}]
    return json.dumps({appid: {"success": success, "data": {"movies": movies}}}).encode()


class FakeNet:
    def __init__(self, pages=None, fail=None):
        self.pages = pages if pages is not None else {"appdetails": appdetails(), MASTER: PLAYLIST.encode()}
        self.fail = fail
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        if self.fail:
            raise self.fail
        if "appdetails" in url:
            return self.pages["appdetails"]
        return self.pages[url]


class FakePlayer:
    made = []

    def __init__(self, key, path, started, behind=False):
        self.key, self.path, self.started, self.behind = key, path, started, behind
        self.playing, self.seq, self.stopped = True, 3, False
        FakePlayer.made.append(self)

    def frame(self):
        return "frame"

    def alpha(self, now):
        return 200

    def stop(self):
        self.stopped = True
        self.playing = False


class Base(unittest.TestCase):
    def setUp(self):
        st.reset()
        FakePlayer.made = []
        self.addCleanup(st.reset)
        p = mock.patch.object(st, "ENABLED", [True])
        p.start()
        self.addCleanup(p.stop)
        # never ask Windows about the connection in these tests: a fake "not metered"
        d = mock.patch.object(st, "_detect", lambda: False)
        d.start()
        self.addCleanup(d.stop)
        st._metered_cache[:] = [None, 0.0]
        self.addCleanup(lambda: st._metered_cache.__setitem__(slice(None), [None, 0.0]))


class ResolveTests(Base):
    def test_only_the_appid_is_sent(self):
        net = FakeNet()
        st.link_for("620", net)
        self.assertEqual(net.urls[0], "https://store.steampowered.com/api/appdetails?appids=620&filters=movies")

    def test_highlight_trailer_and_lowest_variant(self):
        self.assertEqual(st.link_for("620", FakeNet()), LOWEST)

    def test_looked_up_once_per_run(self):
        net = FakeNet()
        st.link_for("620", net)
        st.link_for("620", net)
        self.assertEqual(len(net.urls), 2)   # appdetails + the master playlist, once

    def test_no_trailers_is_none_and_remembered(self):
        net = FakeNet({"appdetails": appdetails(movies=[])})
        self.assertIsNone(st.link_for("620", net))
        self.assertIsNone(st.link_for("620", net))
        self.assertEqual(len(net.urls), 1)

    def test_not_on_the_store_is_none(self):
        self.assertIsNone(st.link_for("620", FakeNet({"appdetails": appdetails(success=False)})))

    def test_offline_is_none_and_tried_again_later(self):
        net = FakeNet(fail=OSError("no network"))
        self.assertIsNone(st.link_for("620", net))
        self.assertNotIn("620", st._LINKS)
        self.assertEqual(st.link_for("620", FakeNet()), LOWEST)

    def test_odd_data_is_none(self):
        self.assertIsNone(st.link_for("620", FakeNet({"appdetails": b"<html>busy</html>"})))

    def test_media_playlist_is_played_as_is(self):
        media = "#EXTM3U\n#EXTINF:4.0,\nseg0.ts\n"
        self.assertEqual(st.lowest_variant(MASTER, lambda u: media.encode()), MASTER)
        self.assertIsNone(st.lowest_variant(MASTER, lambda u: b"#EXTM3U\n"))


class OddAnswerTests(Base):
    """Owner, 2026-11-24: "just add error handling incase steam changes things". Whatever comes: no trailer, one log line, not asked again."""

    def data(self, **k):
        return json.dumps({"620": {"success": True, **k}}).encode()

    def odd(self):
        j = lambda x: json.dumps(x).encode()
        yield from (b"", b"null", b"[]", b"7", b'"x"', b"<html>busy</html>", b"\xff\xfe\x00", b"{", b"[" * 200000, j({}), j({"621": {}}), j({"620": None}),
                    j({"620": []}), j({"620": "x"}))
        yield from (self.data(), self.data(data=None), self.data(data="x"), self.data(data=[1]), self.data(data=5))
        for movies in (None, "x", {"a": 1}, 7, [None], ["x"], [[]], [{}], [{"hls_h264": None}], [{"hls_h264": 5}], [{"hls_h264": ["https://a.steamstatic.com/x"]}],
                       [{"hls_h264": {"max": "x"}}], [{"hls_h264": b"x".decode(), "highlight": {}}], [{"mp4": {"max": "https://video.akamai.steamstatic.com/a.mp4"}}]):
            yield self.data(data={"movies": movies})

    def test_odd_store_answers(self):
        for body in self.odd():
            st.reset()
            net = FakeNet({"appdetails": body})
            with self.assertLogs(st.log, "INFO") as said:
                for _ in range(3):
                    self.assertIsNone(st.link_for("620", net), body[:60])
            self.assertEqual((len(net.urls), len(said.output)), (1, 1), body[:60])
            self.assertIn("620", said.output[0])

    def test_no_movies_is_no_failure(self):
        for body in (self.data(data=[]), self.data(data={}), self.data(data={"movies": []}), appdetails(success=False), appdetails(success=None)):
            st.reset()
            net = FakeNet({"appdetails": body})
            with self.assertNoLogs(st.log, "INFO"):
                self.assertIsNone(st.link_for("620", net))
                self.assertIsNone(st.link_for("620", net))
            self.assertEqual((len(net.urls), st.ANSWERS.row), (1, 0), body)

    def test_odd_movies_beside_a_good_one(self):
        movies = [None, "x", {"highlight": True, "hls_h264": "http://elsewhere.example/x"}, {"hls_h264": 4}, {"highlight": False, "hls_h264": MASTER}]
        self.assertEqual(st.link_for("620", FakeNet({"appdetails": appdetails(movies=movies), MASTER: PLAYLIST.encode()})), LOWEST)

    def test_odd_playlists(self):
        row = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=%s,RESOLUTION=%s\n%s\n"
        for text in ("", "<html>", "#EXTM3U\n", "\x00\xff", "#EXT-X-STREAM-INF", "#EXT-X-STREAM-INF:\nx", row % ("x", "y", "z"), row % ("9", "", "#z"),
                     row % ("1", "640x360", "https://elsewhere.example/v.m3u8"), row % ("1", "640x360", "http://video.akamai.steamstatic.com/v.m3u8"),
                     row % ("1", "640x360", "//elsewhere.example/v"), row % ("1", "640x360", "file:///c:/x"), row % ("1", "640x360", "https://[x/v"),
                     row % ("1", "640x360", "concat:a|b")):
            for height in (0, 480):
                st.reset()
                net = FakeNet({"appdetails": appdetails(), MASTER: text.encode("latin-1")})
                with self.assertLogs(st.log, "INFO") as said:
                    self.assertIsNone(st.link_for("620", net, height), text)
                    self.assertIsNone(st.link_for("620", net, height), text)
                self.assertEqual((len(net.urls), len(said.output)), (2, 1), text)

    def test_any_other_error_is_no_trailer_too(self):
        for exc in (TypeError("x"), AttributeError("x"), IndexError(), RuntimeError("x"), ValueError("x"), UnicodeError("x"), MemoryError()):
            st.reset()
            net = FakeNet(fail=exc)
            with self.assertLogs(st.log, "INFO") as said:
                self.assertIsNone(st.link_for("620", net))
            self.assertIn(type(exc).__name__, said.output[0])
            self.assertIn("620", st._LINKS)

    def test_an_app_id_is_a_number(self):
        net = FakeNet()
        for a in ("", "x", "6 20", "620&x=1", "../620", "\u0663"):
            self.assertIsNone(st.link_for(a, net))
        self.assertEqual(net.urls, [])

    def test_steam_s_own_hosts_only(self):
        for url in ("https://store.steampowered.com/x", "https://video.akamai.steamstatic.com/a", "https://video.fastly.steamstatic.com:443/a?t=1",
                    "https://cdn.cloudflare.steamstatic.com/a", "https://steamcdn-a.akamaihd.net/a", "https://VIDEO.Akamai.SteamStatic.com/a"):
            self.assertEqual(st.on_steam(url), url)
        for url in (None, 5, b"https://store.steampowered.com/", "", "x", "file:///c:/x", "http://video.akamai.steamstatic.com/a", "https://evilsteamstatic.com/a",
                    "https://steamstatic.com.example/a", "https://a.akamaihd.net/a", "https://x.steamcdn-a.akamaihd.net/a", "https://steamstatic.com@example.org/a",
                    "https://u:p" + "@store.steampowered.com/", "https://store.steampowered.com:8080/", "https://store.steampowered.com:x/", "https://[x",
                    "https://example.org\\.steamstatic.com/a", "https://video.akamai.steamstatic.com/a b", "https://video.akamai.steamstatic.com/a\nb",
                    "\u0068ttps://st\u00f6re.steampowered.com/", "concat:https://video.akamai.steamstatic.com/a|x", "-i"):
            with self.assertRaises(st.Bad, msg=url):
                st.on_steam(url)


class Response:
    def __init__(self, pieces):
        self.pieces = list(pieces)

    def read1(self, n):
        return self.pieces.pop(0) if self.pieces else b""


class FetchTests(Base):
    def test_a_too_big_answer(self):
        whole = [b"x" * (1 << 16)] * (st.BIGGEST >> 16)
        self.assertEqual(len(st.read_some(Response(whole))), st.BIGGEST)
        r = Response(whole + [b"x"] + [b"y"] * 9)
        with self.assertRaises(st.Bad):
            st.read_some(r)
        self.assertEqual(len(r.pieces), 9)                           # no more is read

    def test_a_too_slow_answer(self):
        t = [0.0]

        class Slow:
            def read1(self, n):
                t[0] += st.LONGEST / 10
                return b"x"
        with self.assertRaises(TimeoutError):
            st.read_some(Slow(), lambda: t[0])
        self.assertLess(t[0], st.LONGEST * 1.2)

    def opened(self, what):
        seen = []

        class Opener:
            def open(self, req, timeout):
                seen.append((req, timeout))
                if isinstance(what, Exception):
                    raise what
                return what
        return Opener(), seen

    def test_only_the_address_and_the_name_are_sent(self):
        import contextlib
        opener, seen = self.opened(contextlib.nullcontext(Response([b"a", b"b"])))
        with mock.patch.object(st.urllib.request, "build_opener", return_value=opener) as built:
            self.assertEqual(st.http_get(MASTER), b"ab")
        self.assertEqual(built.call_args.args, (st._OnSteam,))
        req, timeout = seen[0]
        self.assertEqual((req.full_url, req.headers, req.data, timeout), (MASTER, {"User-agent": "CartShelf"}, None, st.TIMEOUT))

    def test_elsewhere_is_never_opened(self):
        with mock.patch.object(st.urllib.request, "build_opener", side_effect=AssertionError), self.assertRaises(st.Bad):
            st.http_get("https://elsewhere.example/x")

    def test_http_errors(self):
        for code, bad in ((404, True), (410, True), (400, True), (401, False), (403, False), (408, False), (429, False), (500, False), (503, False)):
            exc = st.urllib.error.HTTPError(MASTER, code, "x", {}, io.BytesIO())
            with mock.patch.object(st.urllib.request, "build_opener", return_value=self.opened(exc)[0]):
                with self.assertRaises(st.Bad if bad else OSError, msg=code) as got:
                    st.http_get(MASTER)
            self.assertEqual(isinstance(got.exception, OSError), not bad, code)

    def test_redirects(self):
        h = st._OnSteam()
        req = st.urllib.request.Request(MASTER, headers={"User-Agent": "CartShelf"})
        for url in ("https://elsewhere.example/x", "http://store.steampowered.com/x", "file:///c:/x"):
            with self.assertRaises(st.Bad):
                h.redirect_request(req, None, 302, "x", {}, url)
        self.assertEqual(h.redirect_request(req, None, 302, "x", {}, "https://store.steampowered.com/y").full_url, "https://store.steampowered.com/y")


class HealthTests(Base):
    def setUp(self):
        super().setUp()
        self.t = [1000.0]
        for h in (st.ANSWERS, st.STREAMS):
            p = mock.patch.object(h, "clock", lambda: self.t[0])
            p.start()
            self.addCleanup(p.stop)

    def ask(self, n, net, start=1):
        for k in range(n):
            self.assertIsNone(st.link_for(str(start + k), net))

    def test_steam_says_no_a_rest_then_no_more_this_run(self):
        for exc in (st.urllib.error.HTTPError(MASTER, 429, "x", {}, io.BytesIO()), st.urllib.error.HTTPError(MASTER, 503, "x", {}, io.BytesIO()), TimeoutError("x"),
                    st.urllib.error.URLError(TimeoutError("x")), st.Bad("x")):
            st.reset()
            self.t[0] = 1000.0
            net = FakeNet(fail=exc)
            with self.assertLogs(st.log, "INFO") as said:
                self.ask(20, net)
                self.assertEqual(len(net.urls), st.FAILS, exc)
                self.t[0] += st.REST_S - 1
                self.ask(5, net, 50)
                self.assertEqual(len(net.urls), st.FAILS)
                self.t[0] += 1
                self.ask(20, net, 100)
                self.assertEqual(len(net.urls), 2 * st.FAILS)
                self.t[0] += 1e6
                self.ask(20, net, 200)
            self.assertEqual(len(net.urls), 2 * st.FAILS)
            self.assertEqual(sum("no more this run" in x for x in said.output), 1)
            self.assertEqual(sum("minutes" in x for x in said.output), 1)
            self.assertEqual(len(said.output), 2 * st.FAILS + 2)

    def test_without_a_connection_it_only_rests(self):
        net = FakeNet(fail=st.urllib.error.URLError(OSError("no such host")))
        for k in range(6):
            self.ask(20, net)
            self.assertEqual(len(net.urls), (k + 1) * st.FAILS)
            self.t[0] += st.REST_S
        self.assertEqual(st.link_for("620", FakeNet()), LOWEST)

    def test_a_good_answer_starts_the_count_again(self):
        bad, good = FakeNet(fail=TimeoutError("x")), FakeNet()
        for k in range(5):
            self.ask(st.FAILS - 1, bad)
            st._LINKS.clear()
            self.assertEqual(st.link_for("620", good), LOWEST)
        self.assertTrue(st.ANSWERS.ok())

    def test_one_line_a_game(self):
        with self.assertLogs(st.log, "INFO") as said:
            for _ in range(3):
                st.link_for("620", FakeNet(fail=TimeoutError("x")))
        self.assertEqual(len(said.output), 1)

    def test_rests_for_want_of_a_connection_never_lead_to_off(self):
        for first, then, off in ((True, False, False), (False, True, False), (True, True, False), (False, False, True)):
            h = st.Health("x", lambda: self.t[0])
            for gone in (first, then):
                for _ in range(st.FAILS):
                    h.failed(gone=gone)
                self.t[0] += st.REST_S
            self.assertEqual(h.off, off, (first, then))

    def test_one_that_was_on_its_way_changes_nothing(self):
        h = st.Health("x", lambda: self.t[0])
        for _ in range(3 * st.FAILS):
            h.failed()
        self.assertEqual((h.off, h.row), (False, 0))
        self.t[0] += st.REST_S
        self.assertTrue(h.ok())

    def test_what_is_known_still_plays(self):
        self.assertEqual(st.link_for("620", FakeNet()), LOWEST)
        self.ask(9, FakeNet(fail=TimeoutError("x")))
        self.assertFalse(st.ANSWERS.ok())
        self.assertEqual(st.link_for("620", FakeNet(fail=AssertionError)), LOWEST)

    def test_the_switch_starts_afresh(self):
        st.ANSWERS.off = st.STREAMS.off = True
        with mock.patch.object(st, "on_battery", return_value=True):
            st.configure(mock.Mock(steam_trailers=True))
        self.assertTrue(st.ANSWERS.ok() and st.STREAMS.ok())

    def test_streams_rest_too(self):
        for k in range(st.FAILS):
            self.assertTrue(st.may_play("620"))
            st.no_picture(str(k), "x")
        self.assertFalse(st.may_play("620"))
        self.t[0] += st.REST_S
        self.assertTrue(st.may_play("620"))

    def test_a_stream_is_tried_twice(self):
        st.no_picture("620", "x")
        self.assertTrue(st.may_play("620"))
        st.no_picture("620", "x")
        self.assertFalse(st.may_play("620"))
        self.assertTrue(st.may_play("400"))


class Proc:
    def __init__(self, code=None):
        self.code = code

    def poll(self):
        return self.code


class WatchTests(Base):
    """ffmpeg that fails, hangs or ends: the cover comes back."""

    def player(self, **k):
        s = st.StreamPlayer.__new__(st.StreamPlayer)
        s._source, s._lock, s._cancel, s._stopped, s._over = st.TrailerSource("620"), threading.Lock(), threading.Event(), False, False
        s._inner = FakePlayer("k", LOWEST, 0.0)
        for a, b in k.items():
            setattr(s._inner, a, b)
        s.ticks = 0
        return s

    def watch(self, s, inner=None, steps=100, each=None):
        """`steps` looks, a second apart."""
        t = [0.0]

        def wait(every):
            t[0] += 1.0
            if each:
                each(t[0])
            s.ticks += 1
            return s.ticks > steps
        with mock.patch.object(s._cancel, "wait", wait):
            s._watch(inner or s._inner, clock=lambda: t[0])
        return t[0]

    def test_no_picture(self):
        s = self.player(seq=0, proc=Proc())
        inner = s._inner
        with self.assertLogs(st.log, "INFO") as said:
            took = self.watch(s)
        self.assertTrue(st.FIRST < took <= st.FIRST + 3)
        self.assertEqual((s.playing, s.frame(), s.seq, s.alpha(9.0), inner.stopped), (False, None, 0, 0, True))
        s.fit(10, 10)
        self.assertEqual((len(said.output), st._NO_PICTURE, st.STREAMS.row), (1, {"620": 1}, 1))

    def test_ffmpeg_ends_at_once(self):
        for k in ({"proc": Proc(1)}, {"playing": False}):
            st.reset()
            s = self.player(seq=0, **k)
            self.assertLess(self.watch(s), 4)
            self.assertFalse(s.playing)
            self.assertEqual(st._NO_PICTURE, {"620": 1})

    def test_it_plays_on(self):
        s = self.player(seq=1, proc=Proc())
        st._NO_PICTURE["620"], st.STREAMS.row = 1, 3
        self.watch(s, steps=200)
        self.assertEqual((s.ticks, s.playing, s.frame(), st._NO_PICTURE, st.STREAMS.row), (201, True, "frame", {}, 0))

    def test_it_ends_later(self):
        s = self.player(seq=9, proc=Proc())
        with self.assertNoLogs(st.log, "INFO"):
            took = self.watch(s, each=lambda t: setattr(s._inner.proc, "code", 0 if t > 20 else None))
        self.assertLess(took, 25)
        self.assertEqual((s.frame(), st._NO_PICTURE, st.STREAMS.row), (None, {}, 0))

    def test_once_is_not_the_end(self):
        s = self.player(seq=9, proc=Proc())
        self.watch(s, each=lambda t: setattr(s._inner, "playing", t % 2 == 0))
        self.assertTrue(s.ticks > 100 and not s._over)

    def test_not_shown_yet_is_not_late(self):
        s = self.player()
        s._inner._now, s._inner.seq = None, 0
        self.watch(s)
        self.assertEqual((s._over, st._NO_PICTURE), (False, {}))

    def test_another_size_has_its_own_time(self):
        s = self.player()
        a, b = FakePlayer("k", "", 0.0), FakePlayer("k", "", 0.0)
        b.seq = 0
        s._inner._now = a
        took = self.watch(s, each=lambda t: setattr(s._inner, "_now", b if t > 30 else a))
        self.assertTrue(30 + st.FIRST < took < 30 + st.FIRST + 4)
        self.assertEqual(st._NO_PICTURE, {})                         # it had pictures: the cover, but no mark against it

    def test_stopped_meanwhile_is_no_failure(self):
        s = self.player(seq=0, proc=Proc(1))
        s._stopped = True
        self.watch(s)
        self.assertEqual((s._over, st._NO_PICTURE), (False, {}))

    def test_really_started_with_the_player(self):
        FakePlayer.made = []
        with mock.patch.object(st, "REST", video.REST), mock.patch.object(st.StreamPlayer, "_watch") as watch:
            s = st.StreamPlayer("k", st.TrailerSource("620"), 0.0, get=FakeNet(), player_cls=FakePlayer)
            s.thread.join(5)
        watch.assert_called_once_with(FakePlayer.made[0])
        s.stop()

    def test_a_game_given_up_is_not_looked_up(self):
        st._NO_PICTURE["620"] = st.TRIES
        net = FakeNet()
        with mock.patch.object(st, "REST", video.REST):
            s = st.StreamPlayer("k", st.TrailerSource("620"), 0.0, get=net, player_cls=FakePlayer)
            s.thread.join(5)
        self.assertEqual((net.urls, FakePlayer.made), ([], []))

    def test_an_error_on_its_thread_is_a_line_in_the_log(self):
        with mock.patch.object(st, "REST", video.REST), self.assertLogs(st.log, "INFO") as said:
            s = st.StreamPlayer("k", st.TrailerSource("620"), 0.0, get=FakeNet(), player_cls=mock.Mock(side_effect=RuntimeError("x")))
            s.thread.join(5)
        self.assertFalse(s.playing)
        self.assertIn("RuntimeError", said.output[0])


class SettingTests(Base):
    def test_default_on_when_plugged_in(self):
        with mock.patch.object(st, "on_battery", return_value=False):
            st.configure(type("C", (), {})())
        self.assertTrue(st.ENABLED[0])
        self.assertEqual(st.source_for(620), st.TrailerSource("620"))

    def test_setting_off(self):
        with mock.patch.object(st, "on_battery", return_value=False):
            st.configure(type("C", (), {"steam_trailers": False})())
        self.assertIsNone(st.source_for(620))

    def test_off_on_battery(self):
        with mock.patch.object(st, "on_battery", return_value=True):
            st.configure(type("C", (), {"steam_trailers": True})())
        self.assertIsNone(st.source_for(620))

    def test_battery_check_is_safe_here(self):
        self.assertIn(st.on_battery(), (True, False))

    def test_source_names_never_go_online(self):
        with mock.patch.object(st, "http_get", side_effect=AssertionError("network")):
            self.assertEqual(str(st.TrailerSource(620)), "steam-trailer:620")


class PlayerTests(Base):
    def make(self, net, rest=0.05):
        p = mock.patch.object(st, "REST", video.REST + rest)
        p.start()
        self.addCleanup(p.stop)
        return st.TrailerSource("620").make_player("steam:620", st.TrailerSource("620"), 5.0, behind=False,
                                                   get=net, player_cls=FakePlayer)

    def test_nothing_fetched_before_the_rest(self):
        net = FakeNet()
        player = self.make(net, rest=0.5)
        time.sleep(0.1)
        self.assertEqual(net.urls, [])
        self.assertFalse(player.playing)
        self.assertIsNone(player.frame())
        self.assertEqual(player.alpha(9.0), 0)
        player.stop()

    def test_default_rest_is_one_and_a_half_seconds(self):
        self.assertEqual(st.REST, 1.5)
        self.assertLessEqual(video.REST, st.REST)

    def test_plays_the_lowest_variant_after_the_rest(self):
        player = self.make(FakeNet())
        player.thread.join(2)
        self.assertTrue(player.playing)
        self.assertEqual(FakePlayer.made[0].path, LOWEST)
        self.assertEqual((FakePlayer.made[0].key, FakePlayer.made[0].started), ("steam:620", 5.0))
        self.assertEqual((player.frame(), player.seq, player.alpha(6.0)), ("frame", 3, 200))

    def test_moving_on_before_the_rest_fetches_nothing(self):
        net = FakeNet()
        player = self.make(net, rest=0.3)
        player.stop()
        player.thread.join(2)
        self.assertEqual(net.urls, [])
        self.assertEqual(FakePlayer.made, [])

    def test_moving_on_stops_ffmpeg(self):
        player = self.make(FakeNet())
        player.thread.join(2)
        inner = FakePlayer.made[0]
        player.stop()
        self.assertTrue(inner.stopped)
        self.assertFalse(player.playing)
        self.assertIsNone(player.frame())

    def test_stopped_while_fetching_never_starts(self):
        gate = threading.Event()

        def slow(url):
            gate.wait(2)
            return FakeNet()(url)

        player = self.make(slow)
        time.sleep(0.15)
        player.stop()
        gate.set()
        player.thread.join(2)
        self.assertEqual(FakePlayer.made, [])

    def test_no_ffmpeg_fetches_nothing(self):
        net = FakeNet()
        with mock.patch.object(st, "REST", video.REST + 0.01), mock.patch.object(video, "ffmpeg", return_value=None):
            player = st.StreamPlayer("steam:620", st.TrailerSource("620"), 5.0, get=net)
            player.thread.join(2)
        self.assertEqual(net.urls, [])
        self.assertFalse(player.playing)

    def test_offline_keeps_the_cover(self):
        player = self.make(FakeNet(fail=OSError("offline")))
        player.thread.join(2)
        self.assertFalse(player.playing)
        self.assertIsNone(player.frame())
        self.assertEqual(FakePlayer.made, [])

    def test_nothing_written_to_disk(self):
        real_open = open

        def no_writes(file, mode="r", *a, **k):
            if any(c in mode for c in "wax+"):
                raise AssertionError(f"wrote {file}")
            return real_open(file, mode, *a, **k)

        with mock.patch("builtins.open", no_writes), mock.patch.object(Path, "write_bytes",
                                                                        side_effect=AssertionError):
            player = self.make(FakeNet())
            player.thread.join(2)
            self.assertTrue(player.playing)
            player.stop()


class AppTests(Base):
    """Through App._update_video (the functionality session's hook): one stream at a time, stopped on a move."""

    def test_rest_play_move_stop(self):
        import os
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame
        from cartshelf.app import App
        from cartshelf.config import load_config
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp, "roms")
            (roms / "nes").mkdir(parents=True)
            for n in ("A.nes", "B.nes"):
                (roms / "nes" / n).write_bytes(b"x")
            app = App(load_config(str(roms), str(Path(tmp, "data")), dry_run=True, windowed=True,
                                  profile="desktop-dev"), headless=True)
            self.addCleanup(pygame.quit)
            a, b = app.library["nes"][:2]
            a.video, b.video = st.TrailerSource("620"), st.TrailerSource("400")
            net = FakeNet({"appdetails": appdetails(), MASTER: PLAYLIST.encode()})
            net_b = {"appdetails": appdetails("400"), MASTER: PLAYLIST.encode()}

            def fake_net(url):
                return (net_b["appdetails"] if "appids=400" in url else net(url))

            maker = staticmethod(lambda k, s, t, behind=False: st.StreamPlayer(
                k, s, t, behind=behind, get=fake_net, player_cls=FakePlayer))
            with mock.patch.object(st, "REST", video.REST + 0.01), \
                    mock.patch.object(st.TrailerSource, "make_player", maker), \
                    mock.patch.object(app, "_video_wanted", return_value=a) as wanted:
                app._update_video(10.0)
                first = app.video
                first.thread.join(2)
                self.assertTrue(first.playing)
                app._update_video(10.1)
                self.assertIs(app.video, first)            # still resting: the same stream, not a second one
                wanted.return_value = b                    # moved to the next game
                app._update_video(11.0)
                self.assertTrue(FakePlayer.made[0].stopped)
                self.assertIsNot(app.video, first)
                app.video.thread.join(2)
                self.assertEqual(sum(not p.stopped for p in FakePlayer.made), 1)   # one stream at a time
                wanted.return_value = None                 # moving
                app._update_video(12.0)
                self.assertIsNone(app.video)
                self.assertTrue(all(p.stopped for p in FakePlayer.made))


class CacheTests(Base):
    def game(self, video_src):
        return LinkGame(PC_SYSTEMS[0], Path("C:/Games/Portal 2"), "Portal 2", None, "steam:620", "art", (),
                        video=video_src, uri="steam://rungameid/620")

    def test_round_trip_through_the_library_cache(self):
        d = library_cache._game_dict(self.game(st.TrailerSource("620")))
        self.assertEqual(d["video"], "steam-trailer:620")
        back = library_cache._game(PC_SYSTEMS[0], json.loads(json.dumps(d)))
        self.assertEqual(back.video, st.TrailerSource("620"))

    def test_cached_trailer_dropped_when_switched_off(self):
        d = library_cache._game_dict(self.game(st.TrailerSource("620")))
        st.ENABLED[0] = False
        self.assertIsNone(library_cache._game(PC_SYSTEMS[0], d).video)

    def test_ordinary_video_snaps_unchanged(self):
        d = library_cache._game_dict(self.game(Path("C:/snaps/x.mp4")))
        self.assertEqual(library_cache._game(PC_SYSTEMS[0], d).video, Path("C:/snaps/x.mp4"))

    def test_steam_games_get_a_trailer_source(self):
        from cartshelf.pc import steam
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "Steam")
            (root / "steamapps").mkdir(parents=True)
            (root / "steamapps" / "libraryfolders.vdf").write_text(
                '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n}\n' % str(root).replace("\\", "\\\\"),
                encoding="utf-8")
            (root / "steamapps" / "appmanifest_620.acf").write_text(
                '"AppState"\n{\n\t"appid"\t\t"620"\n\t"name"\t\t"Portal 2"\n\t"StateFlags"\t\t"4"\n'
                '\t"installdir"\t\t"Portal 2"\n}\n', encoding="utf-8")
            g = steam.games(root)["steam"][0]
            self.assertEqual(g.video, st.TrailerSource("620"))
            st.ENABLED[0] = False
            self.assertIsNone(steam.games(root)["steam"][0].video)


# --- metered connections: trailers stay off (cover stays); unknown / error = not metered ---
MMASTER = "https://video.akamai.steamstatic.com/m.m3u8"


class MNet:
    def __init__(self):
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        if "appdetails" in url:
            return json.dumps({"620": {"success": True, "data": {"movies": [
                {"highlight": True, "hls_h264": MMASTER}]}}}).encode()
        return b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1000000\nlow.m3u8\n"


class MPlayer:
    made = []

    def __init__(self, key, path, started, behind=False):
        self.path, self.playing, self.seq, self.stopped = path, True, 1, False
        MPlayer.made.append(self)

    def frame(self):
        return "f"

    def alpha(self, now):
        return 200

    def stop(self):
        self.stopped, self.playing = True, False


class Detector:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, 0

    def __call__(self):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


class MBase(unittest.TestCase):
    def setUp(self):
        st._LINKS.clear()
        MPlayer.made = []
        st._metered_cache[:] = [None, 0.0]
        st._warned[0] = False
        p = mock.patch.object(st, "ENABLED", [True])
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(st._LINKS.clear)
        self.addCleanup(lambda: st._metered_cache.__setitem__(slice(None), [None, 0.0]))

    def detector(self, **kw):
        d = Detector(**kw)
        p = mock.patch.object(st, "_detect", d)
        p.start()
        self.addCleanup(p.stop)
        return d

    def play(self, net):
        p = mock.patch.object(st, "REST", video.REST + 0.01)
        p.start()
        self.addCleanup(p.stop)
        player = st.StreamPlayer("steam:620", st.TrailerSource("620"), 1.0, get=net, player_cls=MPlayer)
        player.thread.join(3)
        return player


class ParseTests(unittest.TestCase):
    def test_cost_types(self):
        self.assertTrue(st.parse_cost("2 0 0"))      # fixed
        self.assertTrue(st.parse_cost("3 0 0"))      # variable
        self.assertTrue(st.parse_cost("1 1 0"))      # unrestricted but roaming
        self.assertTrue(st.parse_cost("1 0 1"))      # over the data limit
        self.assertFalse(st.parse_cost("1 0 0"))
        self.assertIsNone(st.parse_cost("0 0 0"))    # unknown
        self.assertIsNone(st.parse_cost(""))
        self.assertIsNone(st.parse_cost("garbage here now"))

    def test_real_detector_is_safe_to_import_and_off_windows_unknown(self):
        with mock.patch.object(st.sys, "platform", "linux"):
            self.assertIsNone(st.detect_metered())


class IsMeteredTests(MBase):
    def test_metered(self):
        self.detector(result=True)
        self.assertTrue(st.is_metered())

    def test_not_metered(self):
        self.detector(result=False)
        self.assertFalse(st.is_metered())

    def test_unknown_is_not_metered_and_logged_once(self):
        d = self.detector(result=None)
        with self.assertLogs(st.log, "INFO") as cm:
            self.assertFalse(st.is_metered(max_age=0))
            self.assertFalse(st.is_metered(max_age=0))
        self.assertEqual(d.calls, 2)
        self.assertEqual(len(cm.output), 1)

    def test_error_is_not_metered_and_logged_once(self):
        self.detector(error=OSError("no powershell"))
        with self.assertLogs(st.log, "INFO") as cm:
            self.assertFalse(st.is_metered(max_age=0))
            self.assertFalse(st.is_metered(max_age=0))
        self.assertEqual(len(cm.output), 1)

    def test_timeout_is_not_metered(self):
        import subprocess
        self.detector(error=subprocess.TimeoutExpired("powershell", 6))
        self.assertFalse(st.is_metered())

    def test_cached_between_calls_and_refreshed_when_stale(self):
        d = self.detector(result=True)
        clock = [100.0]
        now = lambda: clock[0]
        self.assertTrue(st.is_metered(now=now))
        self.assertTrue(st.is_metered(now=now))
        self.assertEqual(d.calls, 1)
        clock[0] += st._METERED_TTL + 1
        d.result = False
        self.assertFalse(st.is_metered(now=now))
        self.assertEqual(d.calls, 2)


class MeteredPlayerTests(MBase):
    def test_metered_blocks_the_trailer_and_fetches_nothing(self):
        self.detector(result=True)
        net = MNet()
        player = self.play(net)
        self.assertEqual(net.urls, [])
        self.assertEqual(MPlayer.made, [])
        self.assertFalse(player.playing)
        self.assertIsNone(player.frame())

    def test_not_metered_plays(self):
        self.detector(result=False)
        player = self.play(MNet())
        self.assertTrue(player.playing)
        self.assertEqual(MPlayer.made[0].path, "https://video.akamai.steamstatic.com/low.m3u8")

    def test_unknown_plays(self):
        self.detector(result=None)
        self.assertTrue(self.play(MNet()).playing)

    def test_error_plays(self):
        self.detector(error=RuntimeError("boom"))
        self.assertTrue(self.play(MNet()).playing)

    def test_check_never_runs_before_the_rest(self):
        d = self.detector(result=False)
        p = mock.patch.object(st, "REST", video.REST + 0.5)
        p.start()
        self.addCleanup(p.stop)
        player = st.StreamPlayer("steam:620", st.TrailerSource("620"), 1.0, get=MNet(), player_cls=MPlayer)
        time.sleep(0.1)
        player.stop()
        player.thread.join(2)
        self.assertEqual(d.calls, 0)

    def test_stopped_during_a_slow_check_never_starts(self):
        gate = threading.Event()

        def slow():
            gate.wait(2)
            return False

        p = mock.patch.object(st, "_detect", slow)
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(st, "REST", video.REST + 0.01)
        q.start()
        self.addCleanup(q.stop)
        net = MNet()
        player = st.StreamPlayer("steam:620", st.TrailerSource("620"), 1.0, get=net, player_cls=MPlayer)
        time.sleep(0.15)
        player.stop()
        gate.set()
        player.thread.join(2)
        self.assertEqual(MPlayer.made, [])
        self.assertEqual(net.urls, [])


class MeteredConfigureTests(MBase):
    def test_configure_warms_the_cache_off_the_main_thread(self):
        d = self.detector(result=True)
        with mock.patch.object(st, "on_battery", return_value=False):
            st.configure(type("C", (), {})())
        for _ in range(100):
            if d.calls:
                break
            time.sleep(0.02)
        self.assertEqual(d.calls, 1)

    def test_no_check_when_trailers_are_off(self):
        d = self.detector(result=True)
        with mock.patch.object(st, "on_battery", return_value=False):
            st.configure(type("C", (), {"steam_trailers": False})())
        time.sleep(0.1)
        self.assertEqual(d.calls, 0)

    def test_metered_changes_apply_to_the_next_trailer(self):
        d = self.detector(result=True)
        self.assertFalse(self.play(MNet()).playing)
        st._metered_cache[:] = [None, 0.0]
        d.result = False
        self.assertTrue(self.play(MNet()).playing)


if __name__ == "__main__":
    unittest.main()
