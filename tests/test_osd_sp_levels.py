"""The RG SP's level card (SP operator's measurement, 2026-11-25): the brightness read from the display driver (no
/sys/class/backlight there), never the stored value; a press told by CartShelf's own brightness mark (no /proc scan);
a volume press read until it has changed. Fake files and programs only."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import osd  # noqa: E402

# /sys/class/disp/disp/attr/sys on the owner's RG SP (read by the SP operator, 2026-11-25)
SP_TEXT = """screen 0:
de_rate 696000000 hz, ref_fps:59
mgr0: 720x480 fmt[rgb] cs[0x204] range[full] eotf[0x4] bits[8bits] err[0] force_sync[0] unblank direct_show[false] iommu[1]
dmabuf: cache[0] cache max[0] umap skip[0] umap skip max[0]
\tlcd output\tbacklight(204)\tfps:60.2\t 720x 480
\terr:0\tskip:0\tirq:48876\tvsync:0\tvsync_skip:0\t
   BUF    enable ch[1] lyr[0] z[0] prem[N] a[globl 255] fmt[  0] fb[ 720, 960; 720, 960; 720, 960] crop[   0, 480, 720, 480]
"""


def with_light(raw: int) -> str:
    return SP_TEXT.replace("backlight(204)", f"backlight({raw})")


class DispTextTests(unittest.TestCase):
    def test_the_sp_s_own_text(self):
        self.assertEqual(osd.parse_disp(SP_TEXT), 204)

    def test_anything_odd_is_unknown(self):
        cases = {
            "cut short": SP_TEXT[:SP_TEXT.index("backlight(") + 12],
            "two lcd lines": SP_TEXT + "\tlcd output\tbacklight(12)\n",
            "no number": SP_TEXT.replace("backlight(204)", "backlight()"),
            "256": with_light(256),
            "-1": with_light(-1),
            "two numbers": SP_TEXT.replace("backlight(204)", "backlight(204) backlight(12)"),
            "empty": "",
            "no lcd line": SP_TEXT.replace("lcd output", "hdmi output"),
        }
        for name, text in cases.items():
            self.assertIsNone(osd.parse_disp(text), name)

    def test_padded_below_100(self):
        """The driver writes small values padded (SP operator, 2026-11-28: "backlight(  3)"); unread, the 3.5 ms `brightness get` answered."""
        for padded, want in (("backlight(  3)", 3), ("backlight( 42)", 42), ("backlight(  0)", 0), ("backlight(204 )", 204)):
            self.assertEqual(osd.parse_disp(SP_TEXT.replace("backlight(204)", padded)), want, padded)
        self.assertIsNone(osd.parse_disp(SP_TEXT.replace("backlight(204)", "backlight(   )")))

    def test_the_ends(self):
        self.assertEqual(osd.parse_disp(with_light(0)), 0)
        self.assertEqual(osd.parse_disp(with_light(255)), 255)


class BacklightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.disp = self.dir / "sys"
        self.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def light(self, program=None):
        return osd.Backlight(classes=str(self.dir / "none" / "*" / "brightness"), disp=self.disp,
                             program=program or [])

    def test_percent_as_knulli_works_it_out(self):
        b = self.light()
        for raw, pct in ((12, 5), (26, 10), (38, 15), (51, 20), (64, 25), (204, 80), (255, 100), (0, 0)):
            self.disp.write_text(with_light(raw))
            self.assertEqual(b.percent(), pct, raw)

    def test_a_file_that_changes_between_reads(self):
        b = self.light()
        self.disp.write_text(with_light(26))
        self.assertEqual(b.raw(), 26)
        self.disp.write_text(with_light(38))
        self.assertEqual(b.raw(), 38)

    def test_unreadable_is_unknown_not_a_default(self):
        b = self.light()
        self.assertIsNone(b.percent())               # no file
        self.disp.mkdir()                            # a folder: can't be read as text
        self.assertIsNone(b.percent())

    def test_the_kernel_s_backlight_comes_first(self):
        cls = self.dir / "bl" / "panel"
        cls.mkdir(parents=True)
        (cls / "brightness").write_text("50")
        (cls / "max_brightness").write_text("100")
        self.disp.write_text(SP_TEXT)
        b = osd.Backlight(classes=str(self.dir / "bl" / "*" / "brightness"), disp=self.disp, program=[])
        self.assertEqual(b.percent(), 50)

    def test_the_program_last_and_the_way_found_again(self):
        prog = self.dir / "brightness.py"
        prog.write_text("import sys; print(open(sys.argv[1]).read().strip())")
        answer = self.dir / "answer"
        answer.write_text("64")
        b = self.light(program=[sys.executable, str(prog), str(answer)])
        self.assertEqual(b.percent(), 25)                         # no text: the program answers
        self.disp.write_text(with_light(204))
        self.assertEqual(b.percent(), 25)                         # the way that answered is kept
        answer.write_text("")                                     # it stops answering (locked)
        self.assertEqual(b.percent(), 80)                         # found again: the text


class MarkTests(unittest.TestCase):
    def test_mark_beside_the_held_file_is_brightness(self):
        with tempfile.TemporaryDirectory() as tmp:
            mark = Path(tmp) / "mark"
            mark.write_text("123\n")
            at = mark.stat().st_mtime_ns
            self.assertEqual(osd.mark_kind(at + 20_000_000, mark), "brightness")      # 20 ms later
            self.assertEqual(osd.mark_kind(at + 400_000_000, mark), "volume")         # an old mark
            self.assertEqual(osd.mark_kind(None, mark), "volume")
            self.assertEqual(osd.mark_kind(at, Path(tmp) / "none"), "volume")       # never marked

    def test_own_keys_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / "multimedia_keys.conf"
            self.assertFalse(osd.own_keys(conf))
            conf.write_text("KEY_VOLUMEUP 1 /usr/bin/volume-button volup\n")              # Knulli's own
            self.assertFalse(osd.own_keys(conf))
            repo = Path(__file__).resolve().parent.parent / "device" / "knulli" / "multimedia_keys.conf"
            conf.write_bytes(repo.read_bytes())                                          # CartShelf's
            self.assertTrue(osd.own_keys(conf))


class ScanTests(unittest.TestCase):
    def proc(self, tmp, pid, args):
        d = Path(tmp) / str(pid)
        d.mkdir(exist_ok=True)
        (d / "cmdline").write_bytes(bytes([0]).join(args + [b""]))

    def test_only_new_processes_after_the_first_look(self):
        with tempfile.TemporaryDirectory() as tmp:
            for pid in range(1, 400):
                self.proc(tmp, pid, [b"sleep", b"1"])
            scan = osd.KeyScan(Path(tmp))
            self.assertIsNone(scan())
            self.assertEqual(scan.seen, 399 - osd.KeyScan.SLACK)
            self.proc(tmp, 20, [b"/bin/bash", b"/usr/bin/volume-button", b"briup"])      # an old number: not read
            self.assertIsNone(scan())
            self.proc(tmp, 420, [b"/bin/bash", b"/usr/bin/volume-button", b"volup"])
            self.assertEqual(scan(), "volume")

    def test_numbers_wrapped_round_read_all_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.proc(tmp, 900, [b"x"])
            scan = osd.KeyScan(Path(tmp))
            scan()
            (Path(tmp) / "900" / "cmdline").unlink()
            (Path(tmp) / "900").rmdir()
            self.proc(tmp, 5, [b"/bin/sh", b"/userdata/system/retroshelf/volume-key.sh", b"bridown"])  # RENAME-STEP2
            self.assertEqual(scan(), "brightness")


class Clock:
    def __init__(self):
        self.t = 0.0

    def sleep(self, s):
        self.t += s


class WatcherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.held = Path(self.tmp.name) / "volume-button.held"
        self.raw = [204]
        self.readable = [True]
        self.kind = ["brightness"]
        self.volume = [50]
        self.clock = Clock()

    def tearDown(self):
        self.tmp.cleanup()

    def watcher(self, get_volume=None):
        def raw():
            return self.raw[0] if self.readable[0] else None

        def pct():
            r = raw()
            return None if r is None else (r * 100 + 127) // 255
        return osd.LevelWatcher(get_volume or (lambda: self.volume[0]), lambda: None, held=self.held,
                                backlight=raw, light_percent=pct, which=lambda: self.kind[0],
                                sleep=self.clock.sleep, key_up=Path(self.tmp.name) / "volume-key.up")

    def press(self):
        self.held.write_text("")

    def release(self):
        self.held.unlink(missing_ok=True)

    def test_brightness_that_cant_be_read_is_never_the_stored_80(self):
        w, state = self.watcher(), {}
        self.raw[0] = 26
        self.readable[0] = False                      # knulli-brightness is busy, no backlight to read
        w.step(state)
        self.press()
        w.step(state)
        self.assertIsNone(w.latest)                   # nothing shown rather than a wrong 80
        self.readable[0] = True
        self.raw[0] = 38
        w.step(state)
        self.assertEqual(w.latest[:2], ("brightness", 15))

    def test_ten_presses_150_ms_apart_end_on_the_right_value(self):
        # the SP's measured steps: 5 -> 25 -> 5 -> 15 % (raw 12, 26, 38, 51, 64)
        raws = {5: 12, 10: 26, 15: 38, 20: 51, 25: 64}
        w, state, pct = self.watcher(), {}, 5
        self.raw[0] = raws[pct]
        w.step(state)
        seen = []
        for k in ["up"] * 4 + ["down"] * 4 + ["up"] * 2:
            pct += 5 if k == "up" else -5
            self.press()
            self.raw[0] = raws[pct]                   # Knulli sets it within ~60 ms of the press
            w.step(state)
            seen.append(w.latest[1])
            self.release()
            w.step(state)                             # the next check, before the next press
            seen.append(w.latest[1])
        self.assertEqual(w.latest[:2], ("brightness", 15))
        self.assertLessEqual(max(seen), 25)           # never above the real level
        self.assertTrue(all(v in raws for v in seen), seen)

    def test_brightness_is_followed_after_the_key_is_let_go(self):
        w, state = self.watcher(), {}
        self.raw[0] = 26
        w.step(state)
        self.press()
        w.step(state)
        self.release()
        w.step(state)
        self.raw[0] = 38                              # a late change, inside the 0.6 s after letting go
        w.step(state)
        self.assertEqual(w.latest[:2], ("brightness", 15))

    def test_volume_that_changes_late_is_shown_with_its_new_value(self):
        reads = []

        def late():
            reads.append(self.clock.t)
            return 50 if self.clock.t < 0.12 else 55   # changes 120 ms after the press
        w, state = self.watcher(late), {"volume": 50}
        self.kind[0] = "volume"
        w.step(state)
        self.press()
        w.step(state)
        self.assertEqual(w.latest[:2], ("volume", 55))
        self.assertLessEqual(len(reads), 4)
        self.assertLessEqual(self.clock.t, w.VOLUME_WAIT + 1e-9)

    def test_volume_at_the_end_is_still_shown(self):
        w, state = self.watcher(), {"volume": 100}
        self.volume[0] = 100
        self.kind[0] = "volume"
        w.step(state)
        self.press()
        w.step(state)
        self.assertEqual(w.latest[:2], ("volume", 100))
        self.assertAlmostEqual(self.clock.t, w.VOLUME_WAIT)     # waited its most, no longer

    def let_go(self, ns):
        """volume-key.sh's "release": its up file, written at this time."""
        up = Path(self.tmp.name) / "volume-key.up"
        up.write_text("1")
        os.utime(up, ns=(ns, ns))

    def test_a_late_step_after_an_old_level_ends_on_the_real_value(self):
        # owner, 2026-11-27: "cant hit 100%". A tap missed before (90 -> 95, never seen) left the card's level old; the
        # next press stopped at the first different read (95) while its own step to 100 landed after the release: the
        # card stayed at 95. Now the volume is read again for a moment after the press and its release.
        w, state = self.watcher(), {"volume": 90}
        w.VOLUME_EVERY = 0                            # (the reads' spacing is tested below)
        self.kind[0] = "volume"
        self.volume[0] = 95                           # the missed tap
        w.step(state)
        self.press()
        w.step(state)
        self.assertEqual(w.latest[:2], ("volume", 95))
        self.release()
        w.step(state)
        self.volume[0] = 100                          # this press's own step, late
        w.step(state)
        self.assertEqual(w.latest[:2], ("volume", 100))
        state["volume_until"] = 0                     # after the moment: not read any more
        self.volume[0] = 40
        w.step(state)
        self.assertEqual(w.latest[:2], ("volume", 100))

    def test_a_tap_whose_held_file_was_never_seen(self):
        # volume-key.sh lets volume-button go at once on a tap (2026-11-28): its held file lives ~50 ms, less than a check
        w, state = self.watcher(), {"volume": 95}
        w.VOLUME_EVERY = 0
        self.let_go(1_000_000_000)
        w.step(state)                                 # (the first look only notes the up file)
        self.assertIsNone(w.latest)
        self.volume[0] = 100
        self.let_go(2_000_000_000)                    # pressed and let go between two checks
        w.step(state)
        self.assertEqual(w.latest[:2], ("volume", 100))

    def test_letting_go_shows_a_volume_card_only_when_the_volume_changed(self):
        w, state = self.watcher(), {"volume": 50}
        w.VOLUME_EVERY = 0
        self.let_go(1_000_000_000)
        w.step(state)
        self.press()                                  # MENU + volume: brightness
        w.step(state)
        self.raw[0] = 230
        self.let_go(2_000_000_000)
        w.step(state)
        self.release()
        for _ in range(3):
            w.step(state)
        self.assertEqual(w.latest[0], "brightness")
        self.let_go(3_000_000_000)                    # a let-go that changed nothing (an unseen MENU + volume tap)
        for _ in range(3):
            w.step(state)
        self.assertEqual(w.latest[0], "brightness")

    def test_reads_after_a_press_are_few(self):
        reads = []
        w, state = self.watcher(lambda: reads.append(1) or 50), {"volume": 50}
        self.kind[0] = "volume"
        w.step(state)
        self.press()
        w.step(state)
        self.release()
        w.step(state)
        before = len(reads)
        for _ in range(10):                           # ten quick checks right after: at most one more read
            w.step(state)
        self.assertLessEqual(len(reads) - before, 1)
        fresh, t = self.watcher(), time.monotonic()                # (no card up): checked often only while followed
        self.assertTrue(fresh.active({"volume_until": t + 0.5}, t))
        self.assertFalse(fresh.active({"volume_until": t - 0.1}, t))
        self.assertLessEqual(w.VOLUME_FOLLOW / w.VOLUME_EVERY, 4)  # ~3 reads of ~70 ms after a press, no more

    def test_unsure_press_shows_the_volume_of_now_not_of_before_the_wait(self):
        w, state = self.watcher(), {"volume": 50}
        self.kind[0] = None
        self.volume[0] = 50
        w.step(state)
        self.press()
        w.step(state)
        self.assertIsNone(w.latest)
        self.volume[0] = 55                           # it changed after the first read
        state["unsure_until"] = 0
        w.step(state)
        self.assertEqual(w.latest[:2], ("volume", 55))

    def test_light_is_not_read_while_resting(self):
        reads = []
        w = osd.LevelWatcher(lambda: 50, lambda: None, held=self.held, backlight=lambda: reads.append(1) or 204,
                             light_percent=lambda: 80, which=lambda: "brightness", sleep=self.clock.sleep)
        state = {}
        for _ in range(5):
            w.step(state)
        self.assertEqual(reads, [])

    def test_checks_often_only_while_something_happens(self):
        w, state = self.watcher(), {}
        now = time.monotonic()
        self.assertFalse(w.active(state, now))
        self.press()
        w.step(state)
        self.assertTrue(w.active(state, time.monotonic()))
        self.release()
        w.step(state)
        self.assertTrue(w.active(state, time.monotonic()))          # the card is still up
        self.assertFalse(w.active({}, time.monotonic() + osd.SHOW + osd.FADE + 1))


class DeviceTests(unittest.TestCase):
    def test_live_brightness_is_never_the_stored_value(self):
        from cartshelf import device as dv
        d = dv.Device.__new__(dv.Device)
        d.live = True
        d.run = lambda *a, **k: ""                    # knulli-brightness busy: no answer
        d.conf = type("C", (), {"get": staticmethod(lambda k, default=None: "80")})()
        old = osd.BACKLIGHT
        osd.BACKLIGHT = osd.Backlight(classes=os.devnull + "/*", disp=Path(os.devnull) / "none", program=[])
        try:
            self.assertIsNone(d.live_brightness())
            self.assertEqual(d.brightness(), 80)      # the menu's slider still starts somewhere
        finally:
            osd.BACKLIGHT = old


if __name__ == "__main__":
    unittest.main()
