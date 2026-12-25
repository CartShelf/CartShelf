"""main.quick_exit (SP 5 2026-12-18: a segfault in Python's teardown GC after a SIGTERM's clean exit 143)."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import main  # noqa: E402


class QuickExit(unittest.TestCase):
    def run_it(self, code):
        with mock.patch.object(main.os, "_exit") as ex, mock.patch("atexit._run_exitfuncs") as funcs, \
                mock.patch.object(main.logging, "shutdown"):
            main.quick_exit(code)
        funcs.assert_called_once()
        return ex.call_args[0][0]

    def test_codes_kept(self):
        self.assertEqual(self.run_it(143), 143)
        self.assertEqual(self.run_it(None), 0)
        self.assertEqual(self.run_it(77), 77)
        self.assertEqual(self.run_it("odd"), 1)

    def test_a_failing_exit_handler_still_exits_with_the_code(self):
        with mock.patch.object(main.os, "_exit") as ex, mock.patch("atexit._run_exitfuncs", side_effect=RuntimeError), \
                mock.patch.object(main.logging, "shutdown"):
            main.quick_exit(143)
        ex.assert_called_once_with(143)

    def test_only_the_handheld_path_turns_it_on(self):
        src = Path(main.__file__).read_text(encoding="utf-8")
        self.assertIn("_QUICK_EXIT[0] = True", src.split("_fault_log(cfg.data_dir)\n", 1)[1].split("start()", 1)[0])


    def test_an_error_that_ends_it_is_in_the_log(self):
        """SP 5 2026-12-24: the traceback was in console.log only."""
        import subprocess
        import tempfile
        root = Path(main.__file__).resolve().parent
        with tempfile.TemporaryDirectory() as tmp:
            code = ("import sys, main, cartshelf.app\n"
                    "class App:\n    def __init__(self, cfg): pass\n    def run(self): raise RuntimeError('odd thing')\n"
                    "cartshelf.app.App = App\n"
                    f"sys.argv = ['main.py', '--data', {tmp!r} + '/data', '--roms', {tmp!r}, '--windowed']\n"
                    "main.main()\n")
            r = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True, timeout=60)
            log = (Path(tmp) / "data" / "cartshelf.log").read_text()
        self.assertEqual(r.returncode, 1, r.stderr[-500:])
        self.assertIn("CRITICAL root: CartShelf ended with an error", log)
        self.assertIn("RuntimeError: odd thing", log)

    def test_a_stuck_sound_close_skips_the_exit_handlers(self):
        """SP 4 2026-12-19 (rc4): pygame's exit handler waited for good on SDL's audio thread stuck in ALSA."""
        from cartshelf import sounds
        with mock.patch.object(sounds, "stuck", return_value=True), mock.patch.object(main.os, "_exit") as ex, \
                mock.patch("atexit._run_exitfuncs") as funcs, mock.patch.object(main.logging, "shutdown"):
            main.quick_exit(143)
        funcs.assert_not_called()
        ex.assert_called_once_with(143)

    def test_a_second_term_ends_at_once(self):
        import signal
        handlers = {}
        with mock.patch.object(signal, "signal", side_effect=lambda sig, fn: handlers.__setitem__(sig, fn)):
            main._term_handler()
        on_term = handlers[signal.SIGTERM]
        self.addCleanup(main._TERM.__setitem__, 0, main._TERM[0])
        main._TERM[0] = True                         # the first TERM was seen and didn't end it
        class Ended(Exception):
            pass
        with mock.patch.object(main.os, "_exit", side_effect=Ended) as ex, mock.patch.object(main.logging, "shutdown"), \
                self.assertRaises(Ended):
            on_term(signal.SIGTERM, None)
        ex.assert_called_once_with(143)

    def test_stuck_follows_the_close_threads(self):
        import threading
        from cartshelf import sounds
        hold = threading.Event()
        t = threading.Thread(target=hold.wait, args=(5,), daemon=True)
        t.start()
        self.addCleanup(sounds._CLOSERS.clear)
        sounds._CLOSERS[:] = [t]
        self.assertTrue(sounds.stuck())
        hold.set()
        t.join(2)
        self.assertFalse(sounds.stuck())

if __name__ == "__main__":
    unittest.main()
