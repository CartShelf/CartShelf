"""cpu_speed.py: Game Settings > CPU speed (Knulli's system.cpu.governor, owner's pick 2026-12-16)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import cpu_speed  # noqa: E402
from cartshelf.device import BatoceraConf  # noqa: E402


class CpuSpeedTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "cpufreq"
        self.pol = self.root / "policy0"
        self.pol.mkdir(parents=True)
        (self.pol / "scaling_available_governors").write_text("conservative ondemand userspace powersave performance schedutil\n")
        (self.pol / "scaling_governor").write_text("schedutil\n")
        self.conf = BatoceraConf(Path(self._tmp.name) / "batocera.conf")
        hook = mock.patch.object(cpu_speed, "CPUFREQ", self.root)
        hook.start()
        self.addCleanup(hook.stop)

    def gov(self):
        return (self.pol / "scaling_governor").read_text().strip()

    def device(self, live=True):
        return mock.Mock(conf=self.conf, live=live)

    def test_max_speed_writes_the_key_and_the_cpu(self):
        cpu_speed.set_choice(self.device(), "performance")
        self.assertEqual(self.conf.get(cpu_speed.KEY), "performance")
        self.assertEqual(self.gov(), "performance")

    def test_balanced_removes_the_key_and_goes_back_to_schedutil(self):
        cpu_speed.set_choice(self.device(), "conservative")
        self.assertEqual(self.gov(), "conservative")
        cpu_speed.set_choice(self.device(), "")
        self.assertEqual(self.conf.get(cpu_speed.KEY), "")
        self.assertEqual(self.gov(), "schedutil")

    def test_fallbacks_when_the_kernel_lacks_a_governor(self):
        self.assertEqual(cpu_speed.pick("", {"ondemand", "performance"}), "ondemand")
        self.assertEqual(cpu_speed.pick("conservative", {"ondemand", "performance"}), "ondemand")
        self.assertIsNone(cpu_speed.pick("performance", {"powersave"}))
        (self.pol / "scaling_available_governors").write_text("powersave\n")
        self.assertFalse(cpu_speed.apply("performance"))
        self.assertEqual(self.gov(), "schedutil")             # left alone

    def test_pc_run_only_writes_the_conf(self):
        cpu_speed.set_choice(self.device(live=False), "performance")
        self.assertEqual(self.conf.get(cpu_speed.KEY), "performance")
        self.assertEqual(self.gov(), "schedutil")

    def test_start_reapplies_a_saved_choice_but_never_touches_balanced(self):
        cpu_speed.at_start(self.device())
        self.assertEqual(self.gov(), "schedutil")
        (self.pol / "scaling_governor").write_text("userspace\n")     # e.g. a game's clock script left it
        cpu_speed.at_start(self.device())
        self.assertEqual(self.gov(), "userspace")              # Balanced: not CartShelf's to change
        self.conf.set(cpu_speed.KEY, "performance")
        cpu_speed.at_start(self.device())
        self.assertEqual(self.gov(), "performance")

    def test_knullis_schedutil_and_unknown_values_show_as_balanced(self):
        for value in ("schedutil", "ondemand", "userspace", ""):
            self.conf.set(cpu_speed.KEY, value)
            self.assertEqual(cpu_speed.get(self.conf), "")
        self.conf.set(cpu_speed.KEY, "performance")
        self.assertEqual(cpu_speed.get(self.conf), "performance")

    def test_unwritable_cpu_is_logged_not_raised(self):
        with mock.patch.object(Path, "write_text", side_effect=PermissionError("ro")):
            self.assertFalse(cpu_speed.apply("performance"))


if __name__ == "__main__":
    unittest.main()
