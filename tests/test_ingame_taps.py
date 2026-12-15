"""The in-game menu's tap rule (cartshelf/ingame/taps.py), fed the key sequences the SP proof test logged on 2026-12-01."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf.ingame.taps import AFTER_MENU, MENU, SETTLE_S, TapRule  # noqa: E402

VOL_UP, START, L1, A = 115, 311, 310, 304


def run(events, until=None):
    """Feed (t, code, value) events; ask `due` every 10 ms; the times it said tap."""
    rule, taps = TapRule(), []
    end = (until if until is not None else (events[-1][0] if events else 0) + 1.0)
    i, t = 0, 0.0
    while t <= end:
        while i < len(events) and events[i][0] <= t:
            rule.feed(*events[i])
            i += 1
        if rule.due(t):
            taps.append(round(t, 2))
        t += 0.01
    return taps


class Taps(unittest.TestCase):
    def test_quick_taps_open(self):
        for ms in (40, 140, 160, 300):
            with self.subTest(ms=ms):
                self.assertEqual(len(run([(1.0, MENU, 1), (1.0 + ms / 1000, MENU, 0)])), 1)

    def test_it_waits_after_the_release(self):
        taps = run([(1.0, MENU, 1), (1.16, MENU, 0)])
        self.assertGreaterEqual(taps[0], 1.16 + SETTLE_S - 0.001)

    def test_the_pads_own_key_after_menu_never_counts(self):
        self.assertEqual(len(run([(1.0, MENU, 1), (1.16, MENU, 0), (1.17, AFTER_MENU, 1), (1.35, AFTER_MENU, 0)])), 1)

    def test_the_ds_hold_with_a_bounce_never_opens(self):
        # proof test step 4 (owner: a hold): down, up after 60 ms, down again, the real release 1.1 s in, 354 after it
        self.assertEqual(run([(1.0, MENU, 1), (1.06, MENU, 0), (1.12, MENU, 1), (2.1, MENU, 0), (2.11, AFTER_MENU, 1)]), [])

    def test_holds_and_chords_never_open(self):
        for name, events in (
                ("hold 1 s", [(1.0, MENU, 1), (2.0, MENU, 0)]),
                ("hold 0.45 s", [(1.0, MENU, 1), (1.45, MENU, 0)]),
                ("MENU + Vol up", [(1.0, MENU, 1), (1.05, VOL_UP, 1), (1.1, VOL_UP, 0), (1.2, MENU, 0)]),
                ("MENU + START", [(1.0, MENU, 1), (1.05, START, 1), (1.1, START, 0), (1.15, MENU, 0)]),
                ("MENU + L1", [(1.0, MENU, 1), (1.05, L1, 1), (1.1, MENU, 0), (1.12, L1, 0)]),
                ("A held, MENU tapped", [(0.5, A, 1), (1.0, MENU, 1), (1.1, MENU, 0), (1.6, A, 0)])):
            with self.subTest(name):
                self.assertEqual(run(events), [])

    def test_a_release_without_its_press_is_ignored(self):
        self.assertEqual(run([(1.0, MENU, 0)]), [])
        self.assertEqual(len(run([(0.5, MENU, 0), (1.0, MENU, 1), (1.1, MENU, 0)])), 1)

    def test_repeats_and_two_taps(self):
        self.assertEqual(len(run([(1.0, MENU, 1), (1.05, MENU, 2), (1.1, MENU, 0)])), 1)
        self.assertEqual(len(run([(1.0, MENU, 1), (1.1, MENU, 0), (2.0, MENU, 1), (2.1, MENU, 0)])), 2)

    def test_wake_at(self):
        rule = TapRule()
        self.assertIsNone(rule.wake_at())
        rule.feed(1.0, MENU, 1)
        self.assertIsNone(rule.wake_at())
        rule.feed(1.1, MENU, 0)
        self.assertAlmostEqual(rule.wake_at(), 1.1 + SETTLE_S)


if __name__ == "__main__":
    unittest.main()
