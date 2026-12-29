"""A short CPU floor after a still screen (RG SP only; manager-approved option A, 2026-12-06).

Why: a still screen draws almost nothing (redraw.py), so the kernel's schedutil governor lets the CPU sink to its lowest
clock (480 MHz on the RG SP). The first frames after the next press then run there: the Systems page draws ~40 ms a frame
at 480 MHz against ~19 ms at 1008 (diagnostics, beta 6897d77: "frames while moving" 5 over 33 ms).

What: the first press after STILL_S without one raises the policy's scaling_min_freq to FLOOR_KHZ; HOLD_S after the last
press it goes back to the value it had. Nothing runs while the screen is still, so a resting CartShelf keeps the lowest
clock (battery). Rules (games first):
- drop() before a game starts, at exit (also atexit), and on the way to sleep; the App calls it there;
- a value we raised is noted in MARK (/tmp): if CartShelf ended without putting it back (a crash, a kill), the next start
  puts it back from there; /tmp and the kernel's own value both go at a reboot;
- any error reading or writing it turns the floor off for this run (logged once) after trying to put the value back;
- CARTSHELF_CPU_BOOST=off turns it off; only the RG SP's profile on the device turns it on (for_app).

Rest cap (2026-12-17, heat guard thread: SP 1's still menu sat at 1200 MHz, ~27 % of a core, warm on a couch): while the menu rests
(rest.py: 30 s without a press, no game) the policy's scaling_max_freq is lowered to the highest listed clock at or under REST_TOP_KHZ
(792 MHz on the RG SP, whose steps are 480 / 792 / 1008 ...). Two frames a second need no more. Nothing shows: the first press lifts it BEFORE the floor goes up, and every drop() (a game
starts, exit, sleep) lifts it too. Same rules as the floor: noted in TOP_MARK first, put back from there after a crash, only ever put
back when the value is still ours (someone else's later setting stays), any error turns it off for the run.

Hands off during a game (2026-12-19, SP 4 Hollow Knight leg hit the 69 C stop): while any game runs beside a still-open CartShelf
(one started outside it, found by rest.py), nothing here writes a clock. Before, every press the game got also reached CartShelf and
raised the minimum to the floor (pinned at the game's own maximum when a port had stepped it lower, e.g. HK's hkmem heat steps) and
could lift the maximum back to the top. Now: the moment a game is seen, what is still ours is put back once (the same "only if still
ours" rule), then presses, ticks and rests do nothing until the game is gone.

Busy CPU = hands off too (2026-12-20, SP 6 Fields of Mistria leg: min was 1008000 while the game ran, so the leg's heat cap could
not lower the maximum below it). rest.py only finds a game whose command line is under /userdata/roms, every 5 s; that leg ran
box64 from /userdata/system/mistria-test (an SSH script), so CartShelf never knew, and the game's presses raised the floor. Now,
whatever started it, a program working the CPU beside CartShelf keeps every clock ours alone:
- others_busy: CPU time of everything but CartShelf's own process (/proc/stat less /proc/self/stat), sampled every LOAD_EVERY s
  while on; over BUSY_CORES of a core over the last LOAD_WINDOW s = something else runs (a still menu's others: pipewire, a video
  snap's ffmpeg, well under it). Then no floor, no rest cap, and one already set goes back. The floor only helps a CPU idling at
  its lowest clock; a busy CPU is already clocked up by schedutil, so nothing is lost.
- someone else's maximum: scaling_max_freq under cpuinfo_max_freq that isn't our rest cap (a port's heat step) = no floor.
- the floor goes back only if the minimum is still ours (as the rest cap always did): a port's own minimum stays.

Put back after every game (2026-12-23, SP 6: a port's launcher raised the minimum to 1008 MHz for its menus and was ended before the
line that puts it back; it stayed for hours, and no rest cap could go under it). A port may set the clocks as it likes while it runs:
- for_game() notes the minimum and maximum in GAME_NOTE just before the game; after it they go back, however it ended: by the start
  loop (cartshelf-loop.sh, game_clocks_back) for a game handed over, by game_over() for one CartShelf stayed open for;
- a note still there (CartShelf or the loop killed during the game) is never written over: it holds the last values known to be
  right. The resting menu puts them back (_settle: 30 s without a press, no game, nothing else working);
- NORMAL holds the values of the first start since power-on. A minimum above that one, found by the resting menu or before a game, was
  left by something that ended (a game started outside CartShelf): it goes back too. /tmp: all of this is gone at a reboot.

Warm cap (2026-12-28, SP 4 on the charger: a long game ended at 65 C, and loading the shelf on every core at 1512 MHz took it to over
68 C within five seconds). Loading while the chip is at WARM_C or more: the maximum is lowered to WARM_TOP_KHZ's step (1008 MHz, the
clock the floor calls quick enough for a moving shelf) until the shelf is up and the chip is under COOL_C, or WARM_MOST_S after the shelf came up.
A shelf that is only scrolled never gets it, however warm. Same rules as the rest cap: noted in WARM_MARK first (the maximum before it,
and ours), lifted before a game, at exit and before a sleep, by the start loop after a crash, and only while the value is still ours.
The rest cap goes on top of it and comes off to it. For tests: WARM_TEST holds "off", or another ceiling in kHz (/tmp: gone at a reboot).
"""
from __future__ import annotations

import atexit
import logging
import os
import time
from pathlib import Path

from .speed_note import GPUS, Speeds

log = logging.getLogger(__name__)

POLICY = "/sys/devices/system/cpu/cpufreq/policy0"
MARK = "/tmp/cartshelf_cpu_floor"        # the min it had, while ours is set
TOP_MARK = "/tmp/cartshelf_cpu_top"      # the max it had, while the rest cap is set
SPEEDS = "/tmp/cartshelf_game_speeds"     # the graphics chip's speeds and the governors before the game (speed_note.py)
SPEEDS_NORMAL = "/tmp/cartshelf_speeds_normal"
GAME_NOTE = "/tmp/cartshelf_game_clocks" # "min max" before the game that runs (or ran and hasn't been cleaned up after)
NORMAL = "/tmp/cartshelf_cpu_normal"     # "min max" at the first start since power-on
WARM_MARK = "/tmp/cartshelf_cpu_warm"    # "max-before ours", while the warm cap is set
WARM_TEST = "/tmp/cartshelf_warm_cap"    # (tests on a device: "off", or the ceiling in kHz)
WARM_C = 62.0                            # loading at this or more: the warm cap
COOL_C = 60.0                            # under this, with the shelf up: off again
WARM_TOP_KHZ = 1008000
WARM_LOOK_S = 1.0                        # the chip's temperature read this often, only while loading or capped
WARM_MOST_S = 60.0                       # the longest it stays once the shelf is up (a warm room, the charger: scrolling isn't held back for good)
REST_TOP_KHZ = 816000                    # the rest cap's ceiling: the highest listed step at or under it (792000 on the RG SP)
STOCK_TOP_KHZ = 1512000                  # the RG SP's normal maximum (its table also lists 1600 / 1704, over stock); less where the CPU's own is
FLOOR_KHZ = 1008000
STILL_S = 0.5      # a press after this long without one raises the floor
HOLD_S = 1.5       # dropped this long after the last press
LOAD_EVERY = 0.5   # others' CPU use sampled this often (two small reads)
LOAD_WINDOW = 2.0  # ... and judged over about this long
BUSY_CORES = 0.6   # others using more than this share of one core = a program works beside CartShelf: clocks hands off
STAT = "/proc/stat"
SELF_STAT = "/proc/self/stat"
ENV = "CARTSHELF_CPU_BOOST"


class Boost:
    def __init__(self, enabled: bool, policy=POLICY, mark=MARK, floor: int = FLOOR_KHZ, top_mark=TOP_MARK,
                 rest_top: int = REST_TOP_KHZ, stat=STAT, self_stat=SELF_STAT, game_note=None, normal=None,
                 warm_mark=None, warm_test=None, read_temp=None, gpus=None):
        self.game_note = Path(game_note or (GAME_NOTE if str(mark) == MARK else f"{mark}-game"))     # (tests: beside their mark)
        self.normal = Path(normal or (NORMAL if str(mark) == MARK else f"{mark}-normal"))
        self.warm_mark = Path(warm_mark or (WARM_MARK if str(mark) == MARK else f"{mark}-warm"))
        self.warm_test = Path(warm_test or (WARM_TEST if str(mark) == MARK else f"{mark}-warm-test"))
        self.read_temp = read_temp or _chip_temp
        real = str(mark) == MARK                     # (tests: beside their mark, and no graphics chip unless they give one)
        self.speeds = Speeds(SPEEDS if real else f"{mark}-speeds", SPEEDS_NORMAL if real else f"{mark}-speeds-normal",
                             gpus or (GPUS if real else f"{mark}-no-gpus"), policy)
        self.warm_saved: int | None = None  # the max it had before the warm cap; None = not set
        self.warm_set: int | None = None    # the cap we wrote
        self._warm_up_at: float | None = None        # the shelf has been up under it since then
        self._warm_look = float("-inf")
        self._loading_at = float("-inf")             # the last loading(): a frame's time from before it isn't "the shelf is up"
        self.enabled = bool(enabled) and os.environ.get(ENV, "").strip().lower() != "off"
        self.min_path = Path(policy) / "scaling_min_freq"
        self.max_path = Path(policy) / "scaling_max_freq"
        self.mark = Path(mark)
        self.top_mark = Path(top_mark)
        self.floor = floor
        self.rest_top = rest_top
        self.top_saved: int | None = None   # the max it had before the rest cap; None = no cap set
        self.top_set: int | None = None     # the cap we wrote
        self.cap_on = bool(enabled) and os.environ.get(ENV, "").strip().lower() != "off"
        self.saved: int | None = None       # the min it had before ours; None = ours isn't set
        self.last_input = float("-inf")
        self.in_game = False                # a game runs beside CartShelf: hands off every clock (rest())
        self.floor_set: int | None = None   # the minimum we wrote
        self.stat, self.self_stat = Path(stat), Path(self_stat)
        self.samples: list = []             # (time, everyone's busy ticks, ours) for others_busy
        self._sampled = float("-inf")
        self._busy_logged = False
        self.others = 0.0                   # the last others_busy figure, in cores (log lines)
        self.top_seen: int | None = None    # the highest maximum seen this run (not our cap): lower = someone else's
        self._skip_why: str | None = None
        self._exit_hooked = False
        if self.enabled:
            self._recover()
            self._recover_top()
            try:
                self.top_seen = int(self.max_path.read_text().strip())
            except (OSError, ValueError):
                pass
            self._recover_warm()
            self._note_normal()
            self.speeds.first_start()

    @property
    def raised(self) -> bool:
        return self.saved is not None

    def on_input(self, now: float) -> None:
        """A press (any button / key). The first after a still screen raises the floor. Nothing while a game runs."""
        if self.in_game:
            return
        self.lift()                          # first: a floor above the cap would be refused
        if not self.enabled:
            return
        still = now - self.last_input >= STILL_S
        self.last_input = now
        if still and not self.raised:
            if self.others_busy(now):
                self._skip(f"another program is working ({self.others:.2f} of a core)")
            else:
                self._raise()

    def tick(self, now: float, busy: bool = False) -> None:
        """Every frame: drops the floor HOLD_S after the last press, once nothing moves any more (`busy`: the press's
        own motion, e.g. a long scroll, still runs)."""
        if self.in_game:
            return
        if self.raised and not busy and now - self.last_input >= HOLD_S:
            self._drop()
        if self.warm_saved is not None:
            self._warm_tick(now)
        if not (self.enabled or self.cap_on):
            return
        if self.others_busy(now) and (self.raised or self.top_saved is not None):   # (samples every LOAD_EVERY s)
            self._drop()                     # a program started working beside CartShelf (one rest.py can't see): ours goes back

    def rest(self, on: bool, game: bool = False) -> None:
        """Every frame: `on` = the menu rests (no press for rest.REST_S, no game): the rest cap goes on; off lifts it.
        `game`: a game runs beside CartShelf: what is still ours goes back once, then hands off until it ends."""
        if game:
            if not self.in_game:
                self.drop()                  # (each only where the value is still ours / was ours)
                self.in_game = True
            return
        self.in_game = False
        if not on:
            self.lift()
        elif self.top_saved is None and self.cap_on and self.saved is None and not self.others_busy():
            self._settle()
            self._cap()

    def lift(self) -> None:
        """The rest cap off: the max it had, if the value is still ours. Safe any time."""
        if self.top_saved is None:
            return
        saved, ours, self.top_saved, self.top_set = self.top_saved, self.top_set, None, None
        try:
            now_top = int(self.max_path.read_text().strip())
            if now_top == ours:
                self.max_path.write_text(str(saved))
            self.top_mark.unlink(missing_ok=True)
        except (OSError, ValueError) as exc:
            self._cap_off(f"lifting the CPU top clock failed: {exc}")

    def drop(self) -> None:
        """Everything of ours goes back (a game starts, exit, sleep). Safe to call any time, any number of times."""
        self._drop()
        self._lift_warm("")

    def _drop(self) -> None:
        """Puts the min back, and the max (the rest cap); the warm cap stays."""
        self.lift()
        if self.saved is None:
            return
        saved, ours, self.saved, self.floor_set = self.saved, self.floor_set, None, None
        try:
            now_min = int(self.min_path.read_text().strip())
            if ours is None or now_min == ours:      # someone else's later minimum (a port's) stays
                self.min_path.write_text(str(saved))
            self.mark.unlink(missing_ok=True)
        except (OSError, ValueError) as exc:
            self._off(f"putting back the CPU minimum failed: {exc}")

    def for_game(self) -> None:
        """Just before CartShelf starts a game: drop(), and a rest cap nobody owns any more is lifted too. A port started outside
        CartShelf while it rested took our cap for the normal maximum and put it back when it ended, after our own note of it was
        gone: every later game then started at 792 MHz, and a port's clock script works its steps out from the maximum it finds
        (2026-12-23). Only the rest cap's own step counts as left over; any other lower maximum is someone's choice."""
        self.drop()
        if self.in_game or not (self.enabled or self.cap_on):
            return
        self._lift_leftover_cap()
        self._note_game()
        self.speeds.before_game()

    def loading(self, now: float | None = None) -> None:
        """While the shelves load (any number of times): the warm cap goes on once the chip is at WARM_C."""
        now = time.monotonic() if now is None else now
        self._warm_up_at, self._loading_at = None, now
        if not self.cap_on or self.in_game or self.warm_saved is not None or now - self._warm_look < WARM_LOOK_S:
            return
        self._warm_look = now
        temp = self.read_temp()
        if temp is None or temp < WARM_C:
            return
        try:
            ceiling = self._warm_ceiling()
            target = self._step(ceiling) if ceiling else None
            low, top = self._now()
            if target is None or top <= target or target < low:      # (already that low, or a raised minimum: someone's setting)
                return
            self.warm_mark.write_text(f"{top} {target}")             # first: a crash after the write below can still be undone
            self.warm_saved, self.warm_set = top, target
            self.max_path.write_text(str(target))
        except (OSError, ValueError) as exc:
            log.warning("CPU warm cap not set: %s", exc)
            self._lift_warm("")
            return
        log.info("CPU top clock %d MHz while the shelves load: the chip is at %.1f C", target // 1000, temp)
        if not self._exit_hooked:
            atexit.register(self.drop)
            self._exit_hooked = True

    def _warm_ceiling(self) -> int:
        try:
            word = self.warm_test.read_text().strip()
        except OSError:
            return WARM_TOP_KHZ
        return 0 if word == "off" else int(word)

    def _warm_tick(self, now: float) -> None:
        """The shelf is up, the cap still on: off once it has cooled, or after WARM_MOST_S."""
        if now < self._loading_at:                   # the frame a game was started in ends after it, with its time from before the game
            return                                   # (12-28, SP 4: the cap came off at once, the game's length counted as the shelf's)
        if self._warm_up_at is None:
            self._warm_up_at = now
        if now - self._warm_look < WARM_LOOK_S:
            return
        self._warm_look = now
        temp, held = self.read_temp(), now - self._warm_up_at
        if temp is None or temp < COOL_C or held >= WARM_MOST_S:
            self._lift_warm(f"{held:.0f} s after the shelf came up, the chip at {'?' if temp is None else f'{temp:.1f}'} C")

    def _lift_warm(self, when: str) -> None:
        """The warm cap off, if the value is still ours; under a rest cap, that one comes off to the old maximum later."""
        if self.warm_saved is None:
            return
        saved, ours, self.warm_saved, self.warm_set = self.warm_saved, self.warm_set, None, None
        try:
            if self.top_saved is not None and self.top_saved == ours:
                self.top_mark.write_text(str(saved))
                self.top_saved = saved
            elif int(self.max_path.read_text().strip()) == ours:
                self.max_path.write_text(str(saved))
            self.warm_mark.unlink(missing_ok=True)
        except (OSError, ValueError) as exc:
            log.warning("CPU warm cap not lifted: %s", exc)
            return
        if when:
            log.info("CPU top clock back to %d MHz %s", saved // 1000, when)

    def _recover_warm(self) -> None:
        """A warm cap left by a CartShelf that ended without lifting it: taken over, so it ends the usual way."""
        want = self._pair_of(self.warm_mark)
        if want is None:
            return
        saved, ours = want
        if ours < saved and self.top_seen == ours:
            self.warm_saved, self.warm_set, self.top_seen = saved, ours, saved
            if not self._exit_hooked:
                atexit.register(self.drop)
                self._exit_hooked = True
        else:
            self.warm_mark.unlink(missing_ok=True)

    @staticmethod
    def _pair_of(path) -> tuple | None:
        try:
            a, b = (int(x) for x in path.read_text().split())
            return a, b
        except (OSError, ValueError):
            return None

    def _lift_leftover_cap(self) -> None:
        try:
            top = int(self.max_path.read_text().strip())
            if top != self._rest_step():
                return
            stock = self.top_seen or 0
            if stock <= top:                         # (this run never saw the normal one)
                stock = min(int(self.max_path.with_name("cpuinfo_max_freq").read_text().strip()), STOCK_TOP_KHZ)
            if stock > top:
                self.max_path.write_text(str(stock))
                log.warning("CPU top clock was still at the rest cap (%s kHz) before a game: now %s kHz", top, stock)
        except (OSError, ValueError) as exc:         # never in a game's way
            log.warning("CPU top clock not checked before the game: %s", exc)

    def game_over(self) -> None:
        """A game CartShelf stayed open for has ended, however: the minimum and maximum from before it. (Handed over: the start loop.)"""
        self.speeds.after_game("after the game")     # (first: a governor put back may set the speeds itself)
        self._put_back(self._pair(self.game_note), "after the game")

    def others_busy(self, now: float | None = None) -> bool:
        """True when programs other than CartShelf used over BUSY_CORES of a core over about the last LOAD_WINDOW s. Samples at
        most every LOAD_EVERY s (`now` given: the caller's clock; None: judge on the samples there are). Unknown = False."""
        if now is not None and now - self._sampled >= LOAD_EVERY:
            self._sampled = now
            got = self._read_load()
            if got is None:
                self.samples.clear()
            else:
                if self.samples and not self._sane(self.samples[-1], (now, *got)):
                    self.samples.clear()     # a counter jump: start the window again from this sample
                self.samples.append((now, *got))
                while len(self.samples) > 2 and now - self.samples[1][0] >= LOAD_WINDOW:
                    self.samples.pop(0)
        if len(self.samples) < 2:
            return False
        (t0, all0, own0), (t1, all1, own1) = self.samples[0], self.samples[-1]
        if t1 <= t0:
            return False
        cores = self.others = max(0, (all1 - all0) - (own1 - own0)) / self.HZ / (t1 - t0)
        busy = cores > BUSY_CORES
        if busy != self._busy_logged:
            self._busy_logged = busy
            log.info("CPU clocks: %s (others %.2f of a core)", "hands off, another program is working" if busy
                     else "another program's work ended", cores)
        return busy

    CORES = os.cpu_count() or 4

    def _sane(self, old, new) -> bool:
        """Two samples a figure can come from: counters that only grew, and no more than every core's whole time between them.
        (SP 6 2026-12-20, when a game died: "others 649.65 of a core". /proc/stat's "cpu" line sums the cores online, so a core
        taken offline (a port's heat step) or brought back makes it fall or leap.)"""
        dt = new[0] - old[0]
        d_all, d_own = new[1] - old[1], new[2] - old[2]
        return dt > 0 and d_all >= 0 and d_own >= 0 and d_all <= self.CORES * self.HZ * dt * 1.1 + self.HZ

    HZ = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") and "SC_CLK_TCK" in getattr(os, "sysconf_names", {}) else 100

    # -- inside --------------------------------------------------------------------------------------------------------

    def _read_load(self):
        """(everyone's busy ticks, CartShelf's own) or None when unreadable (then nothing counts as busy)."""
        try:
            line = self.stat.read_text().split("\n", 1)[0].split()
            if line[0] != "cpu":
                return None
            v = [int(x) for x in line[1:9]] + [0] * 8
            busy = v[0] + v[1] + v[2] + v[5] + v[6] + v[7]      # user nice system irq softirq steal (not idle, iowait)
            own = self.self_stat.read_text().rsplit(")", 1)[1].split()
            return busy, int(own[11]) + int(own[12])            # utime + stime (all our threads)
        except (OSError, ValueError, IndexError):
            return None

    def _someone_elses_top(self, top: int) -> bool:
        """The maximum is under the highest this run has seen (not our rest cap): someone (a port's heat step) lowered it.
        (Not the hardware's cpuinfo_max_freq: SP 6 2026-12-20, the device's normal maximum sits under it, so no press ever raised
        the floor.)"""
        if top in (self.top_set, self.warm_set):
            return False
        if self.top_seen is None or top > self.top_seen:
            self.top_seen = top
            return False
        return top < self.top_seen

    def _skip(self, why: str | None) -> None:
        """Logs why a press raised no floor, once per change of reason (None = raised / nothing in the way)."""
        if why != self._skip_why:
            self._skip_why = why
            if why:
                log.info("CPU floor not raised: %s", why)

    def _raise(self) -> None:
        try:
            now_min = int(self.min_path.read_text().strip())
            top = int(self.max_path.read_text().strip())
            if self._someone_elses_top(top):
                self._skip(f"someone else lowered the maximum to {top} kHz (highest seen {self.top_seen})")
                return
            floor = min(self.floor, top)
            if now_min >= floor:                     # already that high (someone else's setting): leave it alone
                return
            self.mark.write_text(str(now_min))       # first: a crash after the write below can still be undone
            self.saved = now_min
            self.floor_set = floor
            self.min_path.write_text(str(floor))
            self._skip(None)
        except (OSError, ValueError) as exc:
            self._off(f"raising the CPU minimum failed: {exc}")
            return
        if not self._exit_hooked:
            atexit.register(self.drop)
            self._exit_hooked = True

    @staticmethod
    def _pair(path) -> tuple | None:
        """(minimum, maximum) from a note, or None (no such note, or not a readable one)."""
        try:
            low, top = (int(x) for x in path.read_text().split())
            return (low, top) if 0 < low <= top else None
        except (OSError, ValueError):
            return None

    def _now(self) -> tuple:
        return int(self.min_path.read_text().strip()), int(self.max_path.read_text().strip())

    def _note_normal(self) -> None:
        """Once since power-on: the values before anything of ours or any game (a game still to be cleaned up after: its note's)."""
        try:
            if not self.normal.exists():
                low, top = self._pair(self.game_note) or self._now()
                top = self.warm_saved or top
                self.normal.write_text(f"{low} {top}")
        except (OSError, ValueError) as exc:
            log.warning("CPU clocks: the normal ones not noted: %s", exc)

    def _note_game(self) -> None:
        """Just before a game. An older note stays: its game was never cleaned up after, so today's values may be that game's."""
        try:
            if self._pair(self.game_note) is not None:
                return
            low, top = self._now()
            normal = self._pair(self.normal)
            if normal and low > normal[0]:
                log.warning("CPU minimum was left at %s kHz before a game: %s kHz comes back after it", low, normal[0])
                low = normal[0]
            self.game_note.write_text(f"{low} {top}")
        except (OSError, ValueError) as exc:         # never in a game's way
            log.warning("CPU clocks not noted before the game: %s", exc)

    def _put_back(self, want: tuple | None, when: str) -> None:
        """`want` = (minimum, maximum) written where they differ, then the game's note is gone. The kernel refuses a maximum under the
        minimum, so whichever makes room goes first."""
        if want is None:
            return
        try:
            low, top = self._now()
            if (low, top) != want:
                first, then = (self.min_path, want[0]), (self.max_path, want[1])
                if want[0] > top:
                    first, then = then, first
                for path, value in (first, then):
                    path.write_text(str(value))
                log.warning("CPU clocks put back %s: %s-%s kHz (were left at %s-%s)", when, *want, low, top)
            self.game_note.unlink(missing_ok=True)
        except (OSError, ValueError) as exc:         # (the note stays: tried again at the next rest)
            log.warning("CPU clocks not put back %s: %s", when, exc)

    def _settle(self) -> None:
        """The menu begins to rest, no game, nothing working: what an earlier game left behind goes back, so the rest cap fits."""
        self.speeds.at_rest()
        self._put_back(self._pair(self.game_note), "at rest, after a game that wasn't cleaned up after")
        normal = self._pair(self.normal)
        try:
            low, top = self._now()
            if normal and low > normal[0]:
                self.min_path.write_text(str(normal[0]))
                log.warning("CPU minimum put back to %s kHz at rest (something had left it at %s)", normal[0], low)
            if normal and normal[1] > top == self._rest_step():      # a rest cap whose owner is gone: no press would ever lift it
                self.max_path.write_text(str(normal[1]))
                log.warning("CPU top clock put back to %s kHz at rest (a rest cap was left at %s)", normal[1], top)
        except (OSError, ValueError) as exc:
            log.warning("CPU minimum not checked at rest: %s", exc)

    def _rest_step(self) -> int | None:
        """The rest cap's value on this device (None: every step is higher)."""
        return self._step(self.rest_top)

    def _step(self, ceiling: int) -> int | None:
        """The highest listed step at or under `ceiling` (None: every step is higher)."""
        listed = self.max_path.with_name("scaling_available_frequencies")
        freqs = sorted(int(f) for f in listed.read_text().split()) if listed.is_file() else []
        fits = [f for f in freqs if f <= ceiling]
        return fits[-1] if fits else (ceiling if not freqs else None)

    def _cap(self) -> None:
        try:
            top = int(self.max_path.read_text().strip())
            target = self._rest_step()
            if target is None or top <= target:      # nothing lower to go to, or already that low (someone else's setting)
                return
            low = int(self.min_path.read_text().strip())
            if target < low:                         # (a raised minimum: the cap waits)
                return
            self.top_mark.write_text(str(top))       # first: a crash after the write below can still be undone
            self.top_saved, self.top_set = top, target
            self.max_path.write_text(str(target))
        except (OSError, ValueError) as exc:
            self._cap_off(f"capping the CPU top clock failed: {exc}")
            return
        if not self._exit_hooked:
            atexit.register(self.drop)
            self._exit_hooked = True

    def _recover_top(self) -> None:
        """A rest cap left by a CartShelf that ended without lifting it: lifted now."""
        try:
            if not self.top_mark.is_file():
                return
            old = int(self.top_mark.read_text().strip())
            self.max_path.write_text(str(old))
            self.top_mark.unlink(missing_ok=True)
            log.warning("CPU top clock put back to %s kHz (left capped by the last run)", old)
        except (OSError, ValueError) as exc:
            self._cap_off(f"putting back the last run's CPU top clock failed: {exc}")

    def _cap_off(self, why: str) -> None:
        log.warning("CPU rest cap off for this run: %s", why)
        if self.top_saved is not None:
            saved, self.top_saved, self.top_set = self.top_saved, None, None
            try:
                self.max_path.write_text(str(saved))
                self.top_mark.unlink(missing_ok=True)
            except OSError:
                pass
        self.cap_on = False

    def _recover(self) -> None:
        """A floor left by a CartShelf that ended without putting it back: put it back now."""
        try:
            if not self.mark.is_file():
                return
            old = int(self.mark.read_text().strip())
            self.min_path.write_text(str(old))
            self.mark.unlink(missing_ok=True)
            log.warning("CPU minimum put back to %s kHz (left raised by the last run)", old)
        except (OSError, ValueError) as exc:
            self._off(f"putting back the last run's CPU minimum failed: {exc}")

    def _off(self, why: str) -> None:
        log.warning("CPU floor off for this run: %s", why)
        if self.saved is not None:
            saved, self.saved, self.floor_set = self.saved, None, None
            try:
                self.min_path.write_text(str(saved))
                self.mark.unlink(missing_ok=True)
            except OSError:
                pass
        self.enabled = False


def _chip_temp() -> float | None:
    from .heat_guard import soc_temp
    return soc_temp()


def for_app(cfg) -> Boost:
    """The App's: on only for the RG SP's profile on the device itself."""
    from .config import on_device
    return Boost(getattr(cfg, "profile", "") == "rg34xx-sp" and on_device())
