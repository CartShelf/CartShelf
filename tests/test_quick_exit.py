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


if __name__ == "__main__":
    unittest.main()
