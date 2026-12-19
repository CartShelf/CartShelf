"""Vibration strength (rumble.py, owner 2026-12-08): the pad's FF_GAIN and knulli.conf's global.rumble_gain."""
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import rumble  # noqa: E402
from cartshelf.device import BatoceraConf  # noqa: E402

RG_SP_FF = "107030000 0\n"      # "Anbernic RG34XX-SP Controller", read on a gift SP 2026-12-08


class GainBitTests(unittest.TestCase):
    def test_the_rg_sp_pad_takes_a_gain(self):
        self.assertTrue(rumble.has_gain(RG_SP_FF))

    def test_rumble_only_and_no_force_feedback(self):
        self.assertFalse(rumble.has_gain("30000 0"))          # FF_RUMBLE + PERIODIC only
        self.assertFalse(rumble.has_gain("0"))
        self.assertFalse(rumble.has_gain(""))
        self.assertFalse(rumble.has_gain("zz 0"))

    def test_a_32_bit_kernel_layout(self):
        self.assertTrue(rumble.has_gain("1 7030000 0 0"))
        self.assertFalse(rumble.has_gain("0 7030000 0 0"))


class FakeInput:
    """A /sys/class/input + /dev/input pair: dev nodes are plain files, so the written event can be read back."""

    def __init__(self, root: Path, pads: dict):
        self.sys = root / "sys"
        self.dev = root / "dev"
        self.dev.mkdir(parents=True)
        for name, caps in pads.items():
            d = self.sys / name / "device" / "capabilities"
            d.mkdir(parents=True)
            if caps is not None:
                (d / "ff").write_text(caps)
            (self.dev / name).write_bytes(b"")

    def written(self, name):
        return (self.dev / name).read_bytes()


class PadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fake = FakeInput(Path(self.tmp.name), {"event0": "0", "event1": RG_SP_FF, "event10": None,
                                                    "event2": "0"})

    def tearDown(self):
        self.tmp.cleanup()

    def test_only_pads_with_a_gain(self):
        self.assertEqual(rumble.pads(self.fake.sys), ["event1"])

    def test_one_input_event_sets_ff_gain(self):
        n = rumble.set_pad_gain(50, self.fake.sys, self.fake.dev)
        self.assertEqual(n, 1)
        data = self.fake.written("event1")
        self.assertEqual(len(data), struct.calcsize("@llHHi"))
        _s, _us, typ, code, value = struct.unpack("@llHHi", data)
        self.assertEqual((typ, code, value), (0x15, 0x60, 0xFFFF // 2))
        self.assertEqual(self.fake.written("event0"), b"")

    def test_levels(self):
        for pct, value in ((0, 0), (25, 0x3FFF), (100, 0xFFFF), (150, 0xFFFF), (-5, 0)):
            self.assertEqual(struct.unpack("@llHHi", rumble.gain_event(pct))[4], value)
        self.assertEqual([rumble.percent(k) for k, _l, _p in rumble.LEVELS], [0, 25, 50, 100])
        self.assertEqual(rumble.percent("nonsense"), 50)

    def test_no_pad_and_no_permission_never_raise(self):
        self.assertEqual(rumble.set_pad_gain(50, Path(self.tmp.name) / "none", self.fake.dev), 0)
        with mock.patch("os.open", side_effect=PermissionError("no")):
            self.assertEqual(rumble.set_pad_gain(50, self.fake.sys, self.fake.dev), 0)


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conf_path = Path(self.tmp.name) / "knulli.conf"
        self.conf_path.write_text("# kept\naudio.volume=40\n")
        self.device = SimpleNamespace(conf=BatoceraConf(self.conf_path), live=False)

    def tearDown(self):
        self.tmp.cleanup()

    def test_retroarch_gets_the_same_strength(self):
        rumble.apply(self.device, "low")
        self.assertEqual(self.device.conf.get("global.rumble_gain"), "25")
        self.assertIn("# kept", self.conf_path.read_text())
        rumble.apply(self.device, "off")
        self.assertEqual(self.device.conf.get("global.rumble_gain"), "0")

    def test_an_unchanged_level_doesnt_rewrite_the_file(self):
        rumble.apply(self.device, "medium")
        with mock.patch.object(BatoceraConf, "set") as put:
            rumble.apply(self.device, "medium")
        put.assert_not_called()

    def test_live_writes_the_pad_and_never_raises(self):
        self.device.live = True
        with mock.patch.object(rumble, "set_pad_gain", return_value=1) as pad:
            rumble.apply(self.device, "high", conf=False).join(2)
        pad.assert_called_once_with(100)
        self.assertEqual(self.device.conf.get("global.rumble_gain"), "")     # conf=False: before a game, the pad only
        with mock.patch.object(rumble, "set_pad_gain", side_effect=RuntimeError("x")):
            rumble.apply(self.device, "high").join(2)       # logged, not raised
        with mock.patch.object(rumble, "set_pad_gain_later", side_effect=RuntimeError("x")):
            self.assertIsNone(rumble.apply(self.device, "high"))


class GainThreadTests(unittest.TestCase):
    """SP 4, 2026-12-19: a 1205 ms frame at a game launch, all in set_pad_gain's os.close on the main thread."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.device = SimpleNamespace(conf=BatoceraConf(Path(self.tmp.name) / "knulli.conf"), live=True)

    def tearDown(self):
        rumble.wait_for_gain(2)
        self.tmp.cleanup()

    def slow_pad(self):
        """set_pad_gain stand-in that blocks until released, like the SP's slow close."""
        import threading
        release, entered, written = threading.Event(), threading.Event(), []

        def slow(pct):
            written.append(pct)
            entered.set()
            release.wait(5)
            return 1
        return slow, release, entered, written

    def test_a_slow_pad_never_holds_up_the_launch(self):
        import time
        slow, release, entered, written = self.slow_pad()
        with mock.patch.object(rumble, "set_pad_gain", side_effect=slow):
            started = time.monotonic()
            worker = rumble.apply(self.device, "low", conf=False)
            took = time.monotonic() - started
            self.assertTrue(entered.wait(2))
            self.assertLess(took, 0.05)                # back at once while the pad is still busy
            self.assertTrue(worker.is_alive())
            self.assertNotEqual(worker, __import__("threading").current_thread())
            self.assertTrue(worker.daemon)
            release.set()
            worker.join(2)
        self.assertEqual(written, [25])

    def test_requests_while_busy_fold_into_the_newest(self):
        slow, release, entered, written = self.slow_pad()
        with mock.patch.object(rumble, "set_pad_gain", side_effect=slow):
            first = rumble.apply(self.device, "low", conf=False)
            self.assertTrue(entered.wait(2))
            again = rumble.apply(self.device, "off", conf=False)
            last = rumble.apply(self.device, "high", conf=False)
            self.assertIs(first, again)
            self.assertIs(first, last)                  # one thread at a time
            release.set()
            first.join(2)
        self.assertEqual(written, [25, 100])            # Off never written: High came before the pad was free
        with mock.patch.object(rumble, "set_pad_gain", return_value=1) as pad:
            rumble.apply(self.device, "medium", conf=False).join(2)    # a new thread once the last one ended
        pad.assert_called_once_with(50)

    def test_the_game_gets_the_gain_on_the_real_node(self):
        fake = FakeInput(Path(self.tmp.name), {"event1": RG_SP_FF})
        with mock.patch.object(rumble, "SYS_INPUT", fake.sys), mock.patch.object(rumble, "DEV_INPUT", fake.dev), \
                mock.patch.object(rumble, "set_pad_gain",
                                  side_effect=lambda pct, real=rumble.set_pad_gain: real(pct, fake.sys, fake.dev)):
            rumble.apply(self.device, "low", conf=False).join(2)
        self.assertEqual(struct.unpack("@llHHi", fake.written("event1"))[2:], (0x15, 0x60, 0x3FFF))

    def test_retroarch_conf_is_written_before_apply_returns(self):
        slow, release, entered, _written = self.slow_pad()
        with mock.patch.object(rumble, "set_pad_gain", side_effect=slow):
            worker = rumble.apply(self.device, "low")
            self.assertEqual(self.device.conf.get("global.rumble_gain"), "25")     # RetroArch reads it at game start
            release.set()
            worker.join(2)

    def test_the_sample_waits_for_the_new_gain(self):
        slow, release, entered, written = self.slow_pad()
        order = []
        with mock.patch.object(rumble, "set_pad_gain", side_effect=lambda pct: (slow(pct), order.append("gain"))[0]), \
                mock.patch("os.open", side_effect=lambda *a: order.append("sample") or (_ for _ in ()).throw(OSError("x"))):
            rumble.apply(self.device, "high", conf=False)
            self.assertTrue(entered.wait(2))
            player = __import__("threading").Thread(target=rumble._play, args=(Path("/dev/input/event1"), 200))
            player.start()
            player.join(0.2)
            self.assertEqual(order, [])                 # still waiting for the gain
            release.set()
            player.join(2)
        self.assertEqual(order, ["gain", "sample"])


class MenuTests(unittest.TestCase):
    def test_one_row_on_controls(self):
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        from cartshelf import menus
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        conf = BatoceraConf(Path(tmp.name) / "knulli.conf")
        cfg = SimpleNamespace(profile="rg34xx-sp", vibration="medium", data_dir=Path(tmp.name))
        app = SimpleNamespace(cfg=cfg, device=SimpleNamespace(conf=conf, live=False))
        item = menus.vibration_item(app)
        self.assertEqual(item.kind, "choice")
        self.assertEqual([label for _k, label in item.options], ["Off", "Low", "Medium", "High"])
        with mock.patch("cartshelf.config.update_json"):
            item.set("low")
        self.assertEqual(cfg.vibration, "low")
        self.assertEqual(conf.get("global.rumble_gain"), "25")

    def test_network_line(self):
        from cartshelf import menus
        dev = SimpleNamespace(conf=SimpleNamespace(get=lambda k, d=None: {"wifi.ssid": "Home"}.get(k, d)),
                              ip_address=lambda: "192.168.1.50")
        self.assertEqual(menus.network_line(dev), "Home (192.168.1.50)")
        dev.ip_address = lambda: "not connected"
        self.assertEqual(menus.network_line(dev), "Not connected")      # never the name then (owner, 2026-12-18)
        dev.conf = SimpleNamespace(get=lambda k, d=None: d)
        self.assertEqual(menus.network_line(dev), "Not connected")
        dev.ip_address = lambda: "192.168.1.50"                              # connected some other way
        self.assertEqual(menus.network_line(dev), "192.168.1.50")


class SampleTests(unittest.TestCase):
    """A short rumble at the chosen strength when the row changes (owner 2026-12-08)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fake = FakeInput(Path(self.tmp.name), {"event1": RG_SP_FF})
        self.dev = SimpleNamespace(live=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_effect_matches_the_kernels_struct(self):
        data = rumble.rumble_effect(200)
        if struct.calcsize("P") == 8:
            self.assertEqual(len(data), 48)                                  # sizeof(struct ff_effect) on aarch64
            self.assertEqual(rumble.eviocsff(len(data)), 0x40304580)         # EVIOCSFF there
            self.assertEqual(struct.unpack_from("@HH", data, 16), (0xFFFF, 0xFFFF))    # strong, weak
        typ, eid, _dir, _btn, _iv, length, delay = struct.unpack_from("@HhHHHHH", data)
        self.assertEqual((typ, eid, length, delay), (0x50, -1, 200, 0))

    def test_off_and_a_pc_play_nothing(self):
        with mock.patch.object(rumble, "_play") as play:
            self.assertIsNone(rumble.sample(self.dev, "off", self.fake.sys, self.fake.dev))
            self.assertIsNone(rumble.sample(SimpleNamespace(live=False), "high", self.fake.sys, self.fake.dev))
        play.assert_not_called()

    def test_a_level_plays_on_a_thread(self):
        with mock.patch.object(rumble, "_play") as play:
            worker = rumble.sample(self.dev, "low", self.fake.sys, self.fake.dev)
            worker.join(2)
        play.assert_called_once_with(self.fake.dev / "event1", rumble.SAMPLE_MS)
        self.assertTrue(worker.daemon)

    def test_upload_then_play_then_close(self):
        calls = []
        fcntl = SimpleNamespace(ioctl=lambda fd, req, buf, mut: (calls.append(("ioctl", req)),
                                                                  struct.pack_into("@h", buf, 2, 7)))
        with mock.patch.dict(sys.modules, {"fcntl": fcntl}), \
                mock.patch("os.open", return_value=99), \
                mock.patch("os.write", side_effect=lambda fd, b: calls.append(("write", struct.unpack("@llHHi", b)[2:]))), \
                mock.patch("os.close", side_effect=lambda fd: calls.append(("close", fd))), \
                mock.patch("time.sleep"):
            rumble._play(Path("/dev/input/event1"), 200)
        self.assertEqual([c[0] for c in calls], ["ioctl", "write", "close"])
        self.assertEqual(calls[1][1], (0x15, 7, 1))           # EV_FF, the id the kernel gave, play once

    def test_a_refused_upload_still_closes_and_never_raises(self):
        def refuse(*_a):
            raise OSError(22, "Invalid argument")
        closed = []
        with mock.patch.dict(sys.modules, {"fcntl": SimpleNamespace(ioctl=refuse)}), \
                mock.patch("os.open", return_value=5), mock.patch("os.close", side_effect=closed.append):
            rumble._play(Path("/dev/input/event1"), 200)
        self.assertEqual(closed, [5])
        with mock.patch("os.open", side_effect=PermissionError("no")):
            rumble._play(Path("/dev/input/event1"), 200)
        with mock.patch.object(rumble, "pads", side_effect=RuntimeError("x")):
            self.assertIsNone(rumble.sample(self.dev, "high"))

    def test_the_row_plays_a_sample(self):
        from cartshelf import menus
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = SimpleNamespace(profile="rg34xx-sp", vibration="medium", data_dir=Path(tmp.name))
        app = SimpleNamespace(cfg=cfg, device=SimpleNamespace(conf=BatoceraConf(Path(tmp.name) / "k.conf"), live=False))
        with mock.patch("cartshelf.config.update_json"), mock.patch.object(rumble, "sample") as smp:
            menus.vibration_item(app).set("high")
        smp.assert_called_once_with(app.device, "high")


if __name__ == "__main__":
    unittest.main()
