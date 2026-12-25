"""cartshelf/ingame/layer.py: the in-game menu's hardware layer, against a pretend display engine + ION (no SP needed). Every step can
be made to fail; whatever happens, the layer ends off and everything taken is given back, and the screen's own layer is never SET."""
import io
import os
import struct
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cartshelf.ingame import layer  # noqa: E402


class FakeKernel:
    """/dev/disp + /dev/ion as gates c2 / G1 saw them. `fail` names a step that errors: alloc, share, map, set_on, set_off,
    free, close_fd. `log` records every call."""

    def __init__(self, fail=(), screen_ok=True, ours_on=False):
        self.fail, self.screen_ok, self.on = set([fail] if isinstance(fail, str) else fail), screen_ok, ours_on
        self.log, self.handles, self.fds, self.buffers, self.shown, self.closed = [], set(), set(), {}, [], False
        self.err = 0

    def errno(self):
        return self.err

    def disp(self, cmd, cfg):
        assert len(cfg) == layer.CFG_BUF
        ch, lyr = struct.unpack_from("<II", cfg, layer.OFF["channel"])
        if cmd == layer.SET2:
            assert (ch, lyr) == (layer.CH, layer.LYR), "a SET for the screen's layer"
            f = layer.fields(cfg)
            self.log.append(("SET", f["enable"]))
            if f["enable"]:
                assert f["fd"] in self.fds and f["alpha_mode"] == 0 and f["pre_multiply"] == 1, f
                self.on = True                                  # (a refused SET may still have shown it: off must follow)
                self.shown.append(f)
                if "set_on" in self.fail:
                    self.err = 22
                    return -1
                return 0
            if "set_off" in self.fail:
                self.err = 5
                return -1
            self.on = False
            return 0
        assert cmd == layer.GET2
        self.log.append(("GET", ch, lyr))
        for i in range(layer.CFG_SIZE):
            cfg[i] = 0
        struct.pack_into("<II", cfg, layer.OFF["channel"], ch, lyr)
        if (ch, lyr) == (layer.SCREEN_CH, layer.SCREEN_LYR):
            sw, sh = getattr(self, "screen", (720, 480))
            struct.pack_into("<iiII", cfg, 8, 0, 0, sw, sh if self.screen_ok else 240)
            struct.pack_into("<II", cfg, 36, 720, 960)
            cfg[layer.OFF["enable"]] = 1
        else:
            cfg[layer.OFF["enable"]] = 1 if self.on else 0
        return 0

    def ion(self, cmd, buf):
        name = {layer.ION_ALLOC: "alloc", layer.ION_SHARE: "share", layer.ION_FREE: "free"}[cmd]
        self.log.append((name,))
        if name in self.fail:
            self.err = 12
            return -1
        if name == "alloc":
            length, align, mask, flags = struct.unpack_from("<QQII", buf, 0)
            sw, sh = getattr(self, "screen", (720, 480))
            assert (length, align, flags) == (layer.page_round(sw * sh * 4), 4096, 0) and mask in (1 << layer.CMA_ID, 1 << layer.SYS_ID)
            self.asked = getattr(self, "asked", []) + [mask]
            if mask in getattr(self, "full", ()):                   # no 1.4 MB in one piece
                self.err = 1
                return -1
            h = 7 + len(self.handles)
            self.handles.add(h)
            self.buffers[("h", h)] = bytearray(length)
            struct.pack_into("<i", buf, 24, h)
        elif name == "share":
            h = struct.unpack_from("<i", buf, 0)[0]
            self.fds.add(40 + h)
            self.buffers[40 + h] = self.buffers[("h", h)]
            struct.pack_into("<i", buf, 4, 40 + h)
        else:
            assert not self.on, "freed while on screen"
            self.handles.discard(struct.unpack_from("<i", buf, 0)[0])
        return 0

    def mmap(self, fd, n):
        self.log.append(("map",))
        if "map" in self.fail:
            raise OSError(22, "mmap failed")
        fake = self

        class Map:
            def __init__(self):
                self.b = fake.buffers[fd]

            def __setitem__(self, k, v):
                self.b[k] = v

            def __getitem__(self, k):
                return self.b[k]

            def close(self):
                assert not fake.on, "unmapped while on screen"
                fake.log.append(("unmap",))
        return Map()

    def close_fd(self, fd):
        assert not self.on, "closed while on screen"
        self.log.append(("close",))
        if "close_fd" in self.fail:
            raise OSError(9, "bad fd")
        self.fds.discard(fd)

    def close(self):
        self.log.append(("devices closed",))
        self.closed = True

    def names(self):
        return [e[0] for e in self.log]

    def all_back(self):
        return not self.on and not self.handles and self.closed


class Structs(unittest.TestCase):
    def test_on_is_g1s_picture_b(self):
        """The fields G1 showed right on the SP (B: pixel alpha, pre-multiplied), the rest as the screen's own layer."""
        f = layer.fields(layer.pack_on(45, 720, 480))
        self.assertEqual(f, dict(mode=0, zorder=1, alpha_mode=0, alpha_value=255, screen_win=(0, 0, 720, 480), fd=45,
                                 size0=(720, 480), format=0, color_space=0x104, pre_multiply=1, crop=(0, 0, 720, 480), eotf=2,
                                 enable=1, channel=0, layer_id=0))
        raw = bytes(layer.pack_on(45, 720, 480))
        self.assertEqual(raw[layer.CFG_SIZE:], bytes(layer.CFG_BUF - layer.CFG_SIZE))
        self.assertEqual(raw[80:84] + raw[85:88] + raw[120:128] + raw[132:208], bytes(4 + 3 + 8 + 76))   # untouched fields: 0
        self.assertEqual(struct.unpack_from("<6I", raw, 36), (720, 480) * 3)
        self.assertEqual(struct.unpack_from("<4q", raw, 88), (0, 0, 720 << 32, 480 << 32))              # 32.32 fixed point

    def test_window_and_crop(self):
        f = layer.fields(layer.pack_on(45, 720, 480, win=(0, 0, 300, 480), crop=(420, 0, 300, 480)))
        self.assertEqual((f["screen_win"], f["crop"]), ((0, 0, 300, 480), (420, 0, 300, 480)))

    def test_off_is_gate_cs(self):
        f = layer.fields(layer.pack_off())
        self.assertEqual((f["mode"], f["enable"], f["channel"], f["layer_id"], f["zorder"]), (1, 0, 0, 0, 1))

    def test_never_the_screens_layer(self):
        bad = layer.pack_off()
        struct.pack_into("<II", bad, layer.OFF["channel"], layer.SCREEN_CH, layer.SCREEN_LYR)
        k = FakeKernel()
        with self.assertRaises(RuntimeError):
            layer._set(k, bad)
        self.assertEqual(k.log, [])

    def test_sizes(self):
        self.assertEqual(layer.page_round(720 * 480 * 4), 1384448)
        self.assertEqual((layer.ION_ALLOC, layer.ION_FREE, layer.ION_SHARE), (0xC0204900, 0xC0044901, 0xC0084904))


class Opening(unittest.TestCase):
    def test_a_whole_opening(self):
        k = FakeKernel()
        with layer.Layer.open(kernel=k) as lay:
            lay.write(0, b"\x01\x02\x03\x04")
            lay.write(lay.stride * 479, b"\xff" * 8)
            lay.show()
            self.assertTrue(k.on)
            self.assertEqual(lay.state()["enable"], 1)
            lay.show(win=(0, 0, 300, 480), crop=(420, 0, 300, 480))          # (the R1 sweep: a moved window, no pixel copied)
            buf = k.buffers[lay.fd]
            self.assertEqual(bytes(buf[:4]), b"\x01\x02\x03\x04")
            self.assertEqual(bytes(buf[720 * 4 * 479:720 * 4 * 479 + 8]), b"\xff" * 8)
            lay.clear()
            self.assertEqual(bytes(buf[:4]), bytes(4))
        self.assertEqual(k.names(), ["GET", "GET", "alloc", "share", "map", "SET", "GET", "SET", "SET", "unmap", "close", "free",
                                     "devices closed"])
        self.assertEqual(k.log[0], ("GET", layer.SCREEN_CH, layer.SCREEN_LYR))
        self.assertEqual([s["screen_win"] for s in k.shown], [(0, 0, 720, 480), (0, 0, 300, 480)])
        self.assertTrue(k.all_back())
        self.assertFalse(k.fds)

    def test_close_twice_and_show_after_close(self):
        k = FakeKernel()
        lay = layer.Layer.open(kernel=k)
        lay.close()
        n = len(k.log)
        lay.close()
        self.assertEqual(len(k.log), n)
        with self.assertRaises(layer.LayerError):
            lay.show()

    def test_the_screen_size_comes_from_the_screen_layer(self):
        """RG35XX SP (2026-12-15): its screen layer is 640x480; the menu's picture follows it (the RG SP stays 720x480)."""
        k = FakeKernel()
        k.screen = (640, 480)
        lay = layer.Layer.open(kernel=k)
        self.assertEqual((lay.w, lay.h, layer.screen_size()), (640, 480, (640, 480)))
        lay.close()
        layer.SCREEN[0] = None

    def test_refusals_take_nothing(self):
        for name, k in (("screen layer odd", FakeKernel(screen_ok=False)), ("ours already on", FakeKernel(ours_on=True))):
            with self.subTest(name):
                with self.assertRaises(layer.LayerError):
                    layer.Layer.open(kernel=k)
                self.assertNotIn("alloc", k.names())
                self.assertNotIn("SET", k.names())
                self.assertTrue(k.closed)

    def test_no_large_piece_free_takes_ordinary_memory_behind_an_iommu(self):
        """After 14 hours (2026-12-25): 33 of 64 MB free, never 1.4 MB in a row, every later opening refused."""
        import tempfile
        from unittest import mock
        cma, sys_ = 1 << layer.CMA_ID, 1 << layer.SYS_ID
        with tempfile.TemporaryDirectory() as tmp:
            state, heap = os.path.join(tmp, "sys"), os.path.join(tmp, "heap")
            with mock.patch.object(layer, "DISP_SYS", state), mock.patch.object(layer, "HEAP_FILE", heap):
                for text, full, forced, asked, ok in (("iommu[1]", (), "", [cma], True), ("iommu[1]", (cma,), "", [cma, sys_], True),
                                                      ("iommu[1]", (cma, sys_), "", [cma, sys_], False), ("iommu[0]", (cma,), "", [cma], False),
                                                      (None, (cma,), "", [cma], False), ("iommu[1]", (), "sys", [sys_], True),
                                                      ("iommu[0]", (), "sys", [cma], True)):
                    with self.subTest(text=text, full=full, forced=forced):
                        for path, words in ((state, text and "mgr0: 720x480 direct_show[false] %s\n" % text), (heap, forced)):
                            if words is None:
                                os.path.exists(path) and os.remove(path)
                            else:
                                with open(path, "w", encoding="ascii") as f:
                                    f.write(words)
                        k = FakeKernel()
                        k.full = full
                        if ok:
                            with layer.Layer.open(kernel=k) as lay:
                                lay.show()
                                self.assertEqual(1 << lay.heap, asked[-1])
                        else:
                            with self.assertRaises(layer.NoMemory):
                                layer.Layer.open(kernel=k)
                        self.assertEqual(k.asked, asked)
                        self.assertTrue(k.all_back(), k.log)

    def test_every_failure_gives_everything_back(self):
        for step in ("alloc", "share", "map"):
            with self.subTest(step):
                k = FakeKernel(fail=step)
                with self.assertRaises(layer.LayerError):
                    layer.Layer.open(kernel=k)
                self.assertTrue(k.all_back(), k.log)
                self.assertFalse(k.fds)
        k = FakeKernel(fail="set_on")
        lay = layer.Layer.open(kernel=k)
        with self.assertRaises(layer.LayerError) as cm:
            lay.show()
        self.assertEqual(cm.exception.errno, 22)
        self.assertFalse(k.on)                                      # a refused SET on is followed by a SET off
        self.assertEqual(k.log[-1], ("SET", 0))
        lay.close()
        self.assertTrue(k.all_back())

    def test_close_never_raises(self):
        """A refused off, a bad fd, a refused free: all logged, the rest still done."""
        k = FakeKernel(fail=("set_off",))
        lay = layer.Layer.open(kernel=k)
        lay.show()
        k.fail = {"set_off", "close_fd", "free"}
        with self.assertLogs("cartshelf.ingame.layer", level="WARNING") as logs:
            k.on = False                                            # (the fake's asserts are for our order, not for its refusal)
            lay.close()
        text = "\n".join(logs.output)
        self.assertIn("SET off refused", text)
        self.assertIn("close", text)
        self.assertIn("ION free refused", text)
        self.assertTrue(k.closed)

    def test_an_exception_in_the_with_block_still_closes(self):
        k = FakeKernel()
        with self.assertRaises(ValueError):
            with layer.Layer.open(kernel=k) as lay:
                lay.show()
                raise ValueError("drawing failed")
        self.assertTrue(k.all_back())

    @unittest.skipIf(os.path.exists("/dev/disp"), "a real display engine here")
    def test_no_device_means_layer_error(self):
        with self.assertRaises(layer.LayerError):
            layer.Layer.open()


class Stray(unittest.TestCase):
    def test_a_stray_layer_is_switched_off(self):
        k = FakeKernel(ours_on=True)
        with self.assertLogs("cartshelf.ingame.layer", level="WARNING"):
            self.assertTrue(layer.clear_stray(k))
        self.assertFalse(k.on)
        self.assertEqual(k.names(), ["GET", "SET", "devices closed"])

    def test_nothing_on_nothing_set(self):
        k = FakeKernel()
        self.assertFalse(layer.clear_stray(k))
        self.assertEqual(k.names(), ["GET", "devices closed"])

    def test_command_line(self):
        out = io.StringIO()
        with redirect_stdout(out), self.assertLogs("cartshelf.ingame.layer", level="WARNING"):
            self.assertEqual(layer.main(["--off"], kernel=FakeKernel(ours_on=True)), 0)
        self.assertIn("was on, switched off", out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(layer.main(["--off"], kernel=FakeKernel()), 0)
            self.assertEqual(layer.main(["--state"], kernel=FakeKernel()), 0)
            self.assertEqual(layer.main([]), 2)
        self.assertIn("was off", out.getvalue())
        self.assertIn("screen ch1 lyr0", out.getvalue())


class Light(unittest.TestCase):
    def test_imports_only_the_stdlib_and_no_ctypes_at_import(self):
        import subprocess
        code = ("import sys; sys.path.insert(0, %r); import cartshelf.ingame.layer; "
                "print('ctypes' in sys.modules, 'pygame' in sys.modules)" % str(Path(__file__).resolve().parents[1]))
        out = subprocess.run([sys.executable, "-S", "-c", code], capture_output=True, text=True, timeout=60).stdout.split()
        self.assertEqual(out, ["False", "False"])


if __name__ == "__main__":
    unittest.main()
