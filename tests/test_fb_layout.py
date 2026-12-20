"""fb_layout: a crashed game's framebuffer layout put back to the panel's own (SP 4 Silksong, 2026-12-19)."""
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from cartshelf import fb_layout as fl


class FakeFb:
    """A kernel fb0 as far as the ioctls go: refuses a pan / size whose page falls outside the virtual screen."""

    def __init__(self, xres, yres, xv, yv, xo, yo, bpp=32, refuse_put=False):
        self.lay = dict(xres=xres, yres=yres, xv=xv, yv=yv, xo=xo, yo=yo)
        self.bpp, self.refuse_put, self.calls = bpp, refuse_put, []

    def var(self):
        b = bytearray(fl.VAR_SIZE)
        struct.pack_into("7I", b, 0, *(self.lay[k] for k in fl.FIELDS), self.bpp)
        return bytes(b)

    def __call__(self, fd, req, arg):
        new = fl.layout(arg)
        if req == fl.FBIOGET_VSCREENINFO:
            self.calls.append("get")
            return self.var()
        if req == fl.FBIOPAN_DISPLAY:
            self.calls.append(("pan", new["xo"], new["yo"]))
            self.lay.update(xo=new["xo"], yo=new["yo"])
            return self.var()
        if req == fl.FBIOPUT_VSCREENINFO:
            self.calls.append(("put", tuple(new[k] for k in fl.FIELDS)))
            self.assert_ok = struct.unpack_from("I", arg, fl.ACTIVATE * 4)[0] == 0
            if self.refuse_put or new["yo"] + new["yres"] > new["yv"] or self.lay["yo"] + new["yres"] > new["yv"]:
                raise OSError(22, "Invalid argument")
            self.lay = new
            return arg
        raise AssertionError(req)


class FbLayoutTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sys = Path(self.tmp.name)
        self.dev = self.sys / "fb0"
        self.dev.write_bytes(b"")
        (self.sys / "modes").write_text("U:720x480p-60\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_reset(self, fb, **kw):
        return fl.reset(dev=str(self.dev), sys_dir=self.sys, ioctl=fb, **kw)

    def test_native_from_modes(self):
        self.assertEqual(fl.native(self.sys), (720, 480))
        (self.sys / "modes").write_text("U:640x480p-59\n")
        self.assertEqual(fl.native(self.sys), (640, 480))
        (self.sys / "modes").write_text("")
        self.assertIsNone(fl.native(self.sys))

    def test_native_layout_left_alone(self):
        fb = FakeFb(720, 480, 720, 960, 0, 0)
        self.assertIsNone(self.run_reset(fb))
        self.assertEqual(fb.calls, ["get"])         # read only, nothing written

    def test_silksong_layout_put_back_pan_first(self):
        fb = FakeFb(720, 480, 720, 1875, 0, 930)
        line = self.run_reset(fb)
        self.assertEqual(fb.lay, dict(xres=720, yres=480, xv=720, yv=960, xo=0, yo=0))
        self.assertEqual(fb.calls[1], ("pan", 0, 0))
        self.assertEqual(fb.calls[2], ("put", (720, 480, 720, 960, 0, 0)))
        self.assertIn("720x480 virtual 720x1875 pan 0,930 -> 720x480 virtual 720x960 pan 0,0", line)
        self.assertNotIn("wanted", line)

    def test_second_page_alone_goes_to_zero(self):
        fb = FakeFb(720, 480, 720, 960, 0, 480)
        line = self.run_reset(fb)
        self.assertEqual(fb.lay, dict(xres=720, yres=480, xv=720, yv=960, xo=0, yo=0))
        self.assertEqual(fb.calls[1:3], [("pan", 0, 0), "get"])   # the size was right: the pan alone, no put
        self.assertIn("(pan)", line)

    def test_other_panel_and_visible_size(self):
        (self.sys / "modes").write_text("U:640x480p-59\n")
        fb = FakeFb(640, 512, 640, 2048, 0, 1000)
        self.run_reset(fb)
        self.assertEqual(fb.lay, dict(xres=640, yres=480, xv=640, yv=960, xo=0, yo=0))

    def test_fbset_fallback_when_put_refused(self):
        fb = FakeFb(720, 480, 720, 1875, 0, 930, refuse_put=True)
        seen = []
        real = subprocess.call
        subprocess.call = lambda cmd, **kw: seen.append(cmd) or 0
        try:
            line = self.run_reset(fb, fbset="/usr/sbin/fbset")
        finally:
            subprocess.call = real
        self.assertEqual(seen, [["/usr/sbin/fbset", "-g", "720", "480", "720", "960", "32"]])
        self.assertIn("fbset exit 0", line)
        self.assertEqual(fb.lay["yo"], 0)            # the pan still happened first

    def test_no_fb_no_change(self):
        self.assertIsNone(fl.reset(dev=str(self.sys / "none"), sys_dir=self.sys, ioctl=FakeFb(1, 1, 1, 1, 0, 0)))
        (self.sys / "modes").unlink()
        self.assertIsNone(self.run_reset(FakeFb(720, 480, 720, 1875, 0, 930)))

    def test_before_display_off_the_device(self):
        called = []
        real = fl.reset
        fl.reset = lambda *a, **k: called.append(1)
        try:
            fl.before_display(False)
        finally:
            fl.reset = real
        self.assertEqual(called, [])

    def test_line_held_until_the_log_is_open(self):
        import logging
        root, real = logging.getLogger(), fl.reset
        saved, root.handlers = root.handlers[:], []
        fl.reset = lambda *a, **k: "fb layout 720x480 virtual 720x1875 pan 0,930 -> 720x480 virtual 720x960 pan 0,0 (ioctl)"
        real_exists = fl.os.path.exists
        fl.os.path.exists = lambda p: True
        try:
            fl.before_display(True)
            self.assertEqual(len(fl.HELD), 1)
            with self.assertLogs("cartshelf.fb_layout", "WARNING") as seen:
                fl.log_held()
            self.assertIn("virtual 720x1875", seen.output[0])
            self.assertEqual(fl.HELD, [])
        finally:
            fl.reset, fl.os.path.exists, root.handlers = real, real_exists, saved
            fl.HELD.clear()


if __name__ == "__main__":
    unittest.main()
