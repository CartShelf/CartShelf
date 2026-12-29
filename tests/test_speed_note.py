"""speed_note.py: the graphics chip's speeds and the governors go back after a game (2026-12-28)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import cpu_boost, speed_note  # noqa: E402


class SpeedNoteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.gpu, self.cpu = self.dir / "devfreq" / "gpu", self.dir / "policy0"
        self.gpu.mkdir(parents=True)
        self.cpu.mkdir()
        self.set(low=0, top=696000000, gov="simple_ondemand", cpu="schedutil")
        (self.cpu / "scaling_min_freq").write_text("480000\n")
        (self.cpu / "scaling_max_freq").write_text("1512000\n")
        hook = mock.patch.object(cpu_boost.atexit, "register")
        hook.start()
        self.addCleanup(hook.stop)

    def set(self, low=None, top=None, gov=None, cpu=None):
        for path, v in ((self.gpu / "min_freq", low), (self.gpu / "max_freq", top), (self.gpu / "governor", gov), (self.cpu / "scaling_governor", cpu)):
            if v is not None:
                path.write_text(f"{v}\n")

    def got(self):
        return tuple((p.read_text().strip()) for p in (self.gpu / "min_freq", self.gpu / "max_freq", self.gpu / "governor", self.cpu / "scaling_governor"))

    STOCK = ("0", "696000000", "simple_ondemand", "schedutil")

    def boost(self, enabled=True):
        for n in ("stat", "self_stat"):
            (self.dir / n).write_text("")
        return cpu_boost.Boost(enabled, policy=self.cpu, mark=self.dir / "mark", top_mark=self.dir / "top", gpus=self.dir / "devfreq",
                               stat=self.dir / "stat", self_stat=self.dir / "self_stat", read_temp=lambda: 50.0)

    def test_all_a_game_left_goes_back(self):
        b = self.boost()
        b.for_game()
        self.set(low=696000000, top=600000000, gov="performance", cpu="performance")
        b.game_over()
        self.assertEqual(self.got(), self.STOCK)
        self.assertFalse(b.speeds.note_path.exists())
        self.set(low=420000000)                       # no game noted: nothing touched
        b.game_over()
        self.assertEqual(self.got()[0], "420000000")

    def test_a_note_that_is_still_there_is_not_written_over(self):
        self.boost().for_game()
        self.set(low=696000000, gov="performance")
        b = self.boost()                              # (CartShelf was killed during the game)
        b.for_game()
        b.game_over()
        self.assertEqual(self.got(), self.STOCK)

    def test_left_by_something_else_it_goes_back_at_rest_and_is_not_noted_as_right(self):
        for how in ("rest", "game"):
            with self.subTest(how=how):
                b = self.boost()
                self.set(low=696000000)
                if how == "rest":
                    b.rest(True)
                else:
                    b.for_game()
                    self.assertEqual(self.got(), self.STOCK)      # (before the game already)
                    b.game_over()
                self.assertEqual(self.got(), self.STOCK)
                b.drop()

    def test_the_person_picked_a_governor_before_the_game(self):
        b = self.boost()
        self.set(cpu="performance")                   # Game Settings > CPU speed > Max speed
        b.for_game()
        self.set(cpu="schedutil")
        b.game_over()
        self.assertEqual(self.got()[3], "performance")

    def test_a_lowest_speed_over_the_highest_is_tried_again(self):
        real, gpu = Path.write_text, self.gpu

        def kernel(path, text, *a, **kw):
            if path.parent == gpu and path.name in ("min_freq", "max_freq"):
                low, top = (int((gpu / n).read_text()) for n in ("min_freq", "max_freq"))
                low, top = (int(text), top) if path.name == "min_freq" else (low, int(text))
                if low > top:
                    raise OSError(22, "Invalid argument")
            return real(path, text, *a, **kw)
        self.set(low=600000000)
        b = self.boost()
        b.for_game()
        self.set(low=0, top=240000000)
        with mock.patch.object(Path, "write_text", kernel):
            b.game_over()
        self.assertEqual(self.got()[:2], ("600000000", "696000000"))

    def test_off_the_device_and_without_a_graphics_chip_nothing_happens(self):
        self.boost(enabled=False).for_game()
        self.assertEqual([p.name for p in self.dir.glob("mark*")], [])
        s = speed_note.Speeds(self.dir / "n", self.dir / "m", self.dir / "none")
        s.first_start(), s.before_game(), s.after_game("x"), s.at_rest()
        self.assertFalse((self.dir / "n").exists())


if __name__ == "__main__":
    unittest.main()
