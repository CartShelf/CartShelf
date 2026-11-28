"""SSH / SD-card status (owner, 2026-11-22: know when it's safe to reboot the SP)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import remote_status as rs  # noqa: E402

TCP = """  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 00000000:0016 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 1
   1: 9B00000A:0016 6400000A:C350 01 00000000:00000000 00:00000000 00000000     0        0 2
   2: 9B00000A:08AE 6400000A:C351 01 00000000:00000000 00:00000000 00000000     0        0 3
   3: 9B00000A:1F90 6400000A:C352 01 00000000:00000000 00:00000000 00000000     0        0 4
   4: 9B00000A:0016 6400000A:C353 06 00000000:00000000 00:00000000 00000000     0        0 5
"""
DISK = """ 179       0 mmcblk0 100 0 800 10 {w0} 0 {s0} 20 {f0} 30 40
 179       1 mmcblk0p1 50 0 400 5 {w0} 0 {s0} 10 0 15 20
 179      32 mmcblk1 200 0 1600 20 9 0 {s1} 40 0 60 80
   7       0 loop0 1 0 2 0 0 0 999 0 0 0 0
"""


class StatusTests(unittest.TestCase):
    def test_ssh_counts_established_on_ssh_ports_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "tcp"
            p.write_text(TCP)
            # listening (0A) and TIME_WAIT (06) don't count; port 8080 doesn't; 22 and 2222 do
            self.assertEqual(rs.ssh_connections((p, Path(tmp) / "missing")), 2)

    def test_disk_writes_sums_whole_sd_cards_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "diskstats"
            p.write_text(DISK.format(w0=5, s0=100, f0=0, s1=50))
            self.assertEqual(rs.disk_writes(p), (150, 0))

    def test_unwritten_reads_dirty_and_writeback(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "meminfo"
            p.write_text("MemTotal: 1000 kB\nDirty:  300 kB\nWriteback:  12 kB\n")
            self.assertEqual(rs.unwritten_kb(p), 312)

    def test_busy_while_writing_then_holds_then_clears(self):
        t = [0.0]
        disk = [(100, 0)]
        dirty = [0]
        with tempfile.TemporaryDirectory() as tmp:
            flag = Path(tmp) / "sp_busy"
            st = rs.Status(ssh=lambda: 1, disks=lambda: disk[0], unwritten=lambda: dirty[0],
                           flag=flag, clock=lambda: t[0])
            self.assertEqual(st.check(), {"ssh": 1, "busy": False, "why": ""})   # first look: baseline
            t[0], disk[0] = 1.0, (180, 0)
            self.assertEqual(st.check()["why"], "writing")
            t[0] = 1.0 + rs.HOLD - 0.1
            self.assertTrue(st.check()["busy"])               # held after the last write
            t[0] = 1.0 + rs.HOLD + 0.1
            self.assertFalse(st.check()["busy"])
            dirty[0] = rs.DIRTY_KB + 1                        # data still in memory, not on the card
            self.assertEqual(st.check()["why"], "unsaved")
            dirty[0] = 0
            t[0] = 20.0
            st.check()
            disk[0] = (180, 2)                                # writes in flight
            t[0] = 30.0
            self.assertEqual(st.check()["why"], "writing")
            disk[0] = (180, 0)
            t[0] = 40.0
            self.assertFalse(st.check()["busy"])
            flag.write_text("")                               # a session's install in progress
            self.assertEqual(st.check()["why"], "flag")


if __name__ == "__main__":
    unittest.main()
