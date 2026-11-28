"""Run CartShelf's tests and print only what matters: one OK line, or each failure in two lines.

    python tools/dev/test_brief.py [NAME ...] [-k SUBSTRING] [-v]

NAME: test modules / classes / methods as unittest takes them (tests.test_video,
tests.test_video.PortAndDiscVideoTests, ...); none = every tests/test_*.py. -k keeps only tests whose
id contains SUBSTRING. Tests run in this process from the repo root, output buffered (what a passing
test prints is dropped; a failing one's last lines are kept under -v).
Prints:
    OK 26 tests in 4.9 s
or
    FAIL 2 of 26 (1 failed, 1 error) in 4.9 s
    FAIL tests.test_x.T.test_a  tests/test_x.py:86
         AssertionError: 'A cartshelf/a.py' not found in 'PASS: ...'
           | Traceback (most recent call last): ... (its last 15 lines)
    ERROR tests.test_y.T.test_b  tests/test_y.py:40 -> cartshelf/ui.py:812
         KeyError: 'cart'
    rerun: python tools/dev/test_brief.py tests.test_x.T.test_a tests.test_y.T.test_b
(file:line = the test's own line; "->" = where the error was raised, when that's elsewhere.)
Each failure also shows its whole assertion message, the last 15 traceback lines and the last 10 lines
it printed, so it can be fixed without a rerun; -v shows the whole traceback and 40 printed lines.
Short output only when everything passes; every test always runs. Exit 0 all passed, 1 failures,
2 nothing ran (bad name / module that won't import), 3 stopped: the owner picked Game Mode (game_flag.py).
Game Mode is looked for before each test module: the running module finishes, then it stops, says how far it
got, shows the failures so far and lists the modules that didn't run. Never a pass; when AI Mode is back, run the
"rest:" line.
A run that dies (a crash in a test, a killed process) prints nothing, so it says how far it got in two files in
dev_data/ (gitignored; CARTSHELF_TEST_BRIEF_DIR elsewhere), named with its process id so runs of several sessions
never share one: test_brief_last-PID.txt (rewritten before each module: modules and tests done, failures so far)
and test_brief_crash-PID.txt (Python's own traceback of a hard crash). Both are deleted when the run ends normally
(its summary was printed), so what is left belongs to runs that died; files older than 7 days are cleared. The
summary is printed and flushed before Python shuts down, and the process then ends at once, so a crash during
shut-down (Tcl_AsyncDelete, 2026-11-27) can neither eat the summary nor change the exit code (Windows' abort is
exit 3, the same as Game Mode's). No summary and no "STOPPED" line = it died: read the newest
dev_data/test_brief_last-*.txt (and its crash file).
"""
import argparse
import faulthandler
import io
import os
import sys
import time
import traceback
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_flag  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
MSG_MAX = 4000      # the assertion message is shown whole (diffs included) up to this many chars
TB_LINES = 15       # traceback lines shown per failure by default (-v: all)


def progress_dir():
    return Path(os.environ.get("CARTSHELF_TEST_BRIEF_DIR") or REPO / "dev_data")


def own(d, kind):
    """This process's file: test_brief_last-PID.txt / test_brief_crash-PID.txt (never shared between runs)."""
    return d / f"test_brief_{kind}-{os.getpid()}.txt"


def note(text, d=None):
    """Rewrite this run's test_brief_last-PID.txt: how far the run got. Never fails the run."""
    try:
        d = d or progress_dir()
        d.mkdir(parents=True, exist_ok=True)
        own(d, "last").write_text(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n", encoding="utf-8")
    except OSError:
        pass


def tidy(d, done=False):
    """Clear files of runs older than 7 days; done=True also clears this run's own (it ended normally).
    A file another run still holds open is left alone: nothing here can fail the run."""
    try:
        old = time.time() - 7 * 86400
        for f in list(d.glob("test_brief_last-*.txt")) + list(d.glob("test_brief_crash-*.txt")):
            try:
                if f.stat().st_mtime < old or (done and f in (own(d, "last"), own(d, "crash"))):
                    f.unlink()
            except OSError:
                pass
    except OSError:
        pass


def rel(path):
    try:
        return Path(path).resolve().relative_to(REPO).as_posix()
    except ValueError:
        return Path(path).name


def where(tb, method=None):
    """(the test's own frame, the frame the error came from) as 'file:line' strings.
    The test's frame is the one running the test method itself, else the last frame in a test file."""
    frames = traceback.extract_tb(tb)
    own = next((f for f in reversed(frames) if method and f.name == method), None) or \
        next((f for f in reversed(frames) if "/tests/" in Path(f.filename).as_posix()
              or Path(f.filename).name.startswith("test_")), frames[-1] if frames else None)
    last = frames[-1] if frames else None
    at = f"{rel(own.filename)}:{own.lineno}" if own else "?"
    deep = f"{rel(last.filename)}:{last.lineno}" if last and last is not own else ""
    return at, deep


def last_line(exc_type, exc, limit=MSG_MAX):
    text = "".join(traceback.format_exception_only(exc_type, exc)).strip()
    return text if len(text) <= limit else text[:limit] + f" ... ({len(text) - limit} more chars: -v)"


class Result(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.buffer = True
        self.problems = []            # (kind, test id, at, deep, message, traceback text, captured)

    def _add(self, kind, test, err):
        exc_type, exc, tb = err
        while tb is not None and "__unittest" in tb.tb_frame.f_globals:   # skip unittest's own frames, as it does
            tb = tb.tb_next
        at, deep = where(tb, getattr(test, "_testMethodName", None))
        captured = ""
        if self._stdout_buffer is not None:
            captured += self._stdout_buffer.getvalue()
        if self._stderr_buffer is not None:
            captured += self._stderr_buffer.getvalue()
        self.problems.append((kind, test.id(), at, deep, last_line(exc_type, exc),
                              "".join(traceback.format_exception(exc_type, exc, tb)), captured))

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._add("FAIL", test, err)

    def addError(self, test, err):
        super().addError(test, err)
        self._add("ERROR", test, err)

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            kind = "FAIL" if issubclass(err[0], test.failureException) else "ERROR"
            self._add(kind, subtest, err)


def flatten(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from flatten(t)
        else:
            yield t


def by_module(tests):
    """[(module name, [its tests])], in running order. A module that couldn't be loaded counts as its own."""
    out = []
    for t in tests:
        name = t._testMethodName if type(t).__name__ == "_FailedTest" else type(t).__module__
        if not out or out[-1][0] != name:
            out.append((name, []))
        out[-1][1].append(t)
    return out


class UntilGameMode(unittest.TestSuite):
    """One suite (class and module fixtures run once, as always) that ends before a module when Game Mode is on."""

    def __init__(self, groups, flags, result=None, args="", where=None):
        super().__init__(t for _, ts in groups for t in ts)
        self.groups, self.flags, self.left = groups, flags, []
        self.result, self.args, self.total = result, args, sum(len(ts) for _, ts in groups)
        self.where = where              # the progress folder, fixed at the start: a test may change the environment
        self.guard = None               # tests/state_guard.py: module state a test module may leave behind, put back before the next

    def progress(self, i):
        r = self.result
        failed = [p[1] for p in r.problems] if r is not None else []
        note(f"test_brief {self.args}: RUNNING module {i + 1} of {len(self.groups)} ({self.groups[i][0]}); "
             f"{r.testsRun if r is not None else 0} of {self.total} tests done, {len(failed)} failed"
             + "".join(f"\n  failed: {f}" for f in failed)
             + f"\nIf this file is still here, the run died in that module: {own(Path('.'), 'crash').name} may say where.",
             self.where)

    def run(self, result, debug=False):
        self.stepping = True
        return super().run(result, debug)

    def __iter__(self):
        if not getattr(self, "stepping", False):
            yield from super().__iter__()
            return
        try:
            import state_guard          # (tests/ is on sys.path: like the test modules)
        except ImportError:
            state_guard = None
        for i, (_name, tests) in enumerate(self.groups):
            if game_flag.written(self.flags) is not None:
                self.left = self.groups[i:]         # the modules that didn't run
                return
            if state_guard is not None:
                if i == 0:
                    self.guard = state_guard.snapshot()     # as before the first module
                else:
                    state_guard.restore(self.guard)          # what the module before left (scale, cart folders): back
            self.progress(i)
            while tests:
                yield tests.pop(0)          # not kept: a done test frees what it holds, as in a TestSuite


def load(names, keep):
    loader = unittest.TestLoader()
    if str(REPO / "tests") not in sys.path:        # like `python -m unittest discover tests`: ids are test_x.Class.test
        sys.path.insert(0, str(REPO / "tests"))
    suite = loader.loadTestsFromNames(names) if names else loader.discover(str(REPO / "tests"))
    tests = [t for t in flatten(suite) if not keep or keep in t.id()]
    return unittest.TestSuite(tests), len(tests)


def run(names=(), keep=None, verbose=False):
    """Lines to print and the exit code."""
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    nolog = os.environ.get("CARTSHELF_DEV_NOLOG")         # tests of the dev helpers must not fill the log,
    os.environ["CARTSHELF_DEV_NOLOG"] = nolog or "1"      # but this run itself is logged: put back below
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    flags = game_flag.paths()           # once: a test may change the environment
    here = os.getcwd()
    os.chdir(REPO)
    try:
        try:
            suite, n = load(list(names), keep)
        except Exception as exc:          # a test file that won't even compile / import: say where, don't crash
            where_ = f" ({rel(exc.filename)}:{exc.lineno})" if isinstance(exc, SyntaxError) and exc.filename else ""
            tail = ["  | " + l for l in traceback.format_exc().rstrip().splitlines()[-TB_LINES:]]
            return [f"couldn't load the tests: {type(exc).__name__}: {exc}{where_}"] + tail, 2
        if not n:
            return [f"nothing ran: no tests match {' '.join(names) or 'tests/'}" + (f" -k {keep}" if keep else "")], 2
        start = time.perf_counter()
        quiet_out, quiet_err = io.StringIO(), io.StringIO()
        real_out, real_err = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = quiet_out, quiet_err      # module-level prints during the run
        result = Result()     # made after the redirect: unittest echoes a failing test's output to the
                              # stdout it saw at creation; we show that output ourselves, once
        args = " ".join(list(names) + (["-k", keep] if keep else [])) or "(all)"
        where = progress_dir()
        suite = UntilGameMode(by_module(flatten(suite)), flags, result, args, where)
        dump = None
        if not faulthandler.is_enabled():      # the outermost run only (tests of this tool run it inside a run)
            try:
                where.mkdir(parents=True, exist_ok=True)
                dump = open(own(where, "crash"), "w", encoding="utf-8")
                faulthandler.enable(dump, all_threads=True)       # a hard crash still leaves its traceback here
            except OSError:
                dump = None
        try:
            suite.run(result)
        finally:
            sys.stdout, sys.stderr = real_out, real_err
            if dump is not None:
                faulthandler.disable()
                dump.close()
        secs = time.perf_counter() - start
    finally:
        os.chdir(here)
        if nolog is None:
            os.environ.pop("CARTSHELF_DEV_NOLOG", None)
        else:
            os.environ["CARTSHELF_DEV_NOLOG"] = nolog
    skipped = len(result.skipped)
    broken = [p for p in result.problems if p[1].startswith("unittest.loader._FailedTest")]
    left = suite.left
    if broken and not left and len(broken) == len(result.problems) == result.testsRun:
        return [f"couldn't load {p[1].rsplit('.', 1)[-1]}: {p[4]}" for p in broken], 2
    stopped = []
    if left:
        mods = list(dict.fromkeys(name for name, _ in left))
        stopped = [f"STOPPED: Game Mode (the owner is gaming), NOT a pass: {result.testsRun} of {n} tests ran in "
                   f"{secs:.1f} s, {len(result.problems)} failed; {sum(len(t) for _, t in left)} tests in "
                   f"{len(mods)} modules did not run:", "  " + " ".join(mods)]
        if keep or not all(x in sys.modules for x in names):       # parts of modules were asked for: name each test
            mods = [m if type(t).__name__ == "_FailedTest" else t.id() for m, ts in left for t in ts]
        stopped.append("rest: python tools/dev/test_brief.py " + " ".join(mods))
        if not result.problems:
            return stopped, 3
    if not result.problems:
        return [f"OK {result.testsRun} tests in {secs:.1f} s" + (f" ({skipped} skipped)" if skipped else "")], 0
    fails = sum(1 for p in result.problems if p[0] == "FAIL")
    errors = len(result.problems) - fails
    out = [f"FAIL {len(result.problems)} of {result.testsRun} ({fails} failed, {errors} error"
           + ("s" if errors != 1 else "") + f") in {secs:.1f} s" + (f", {skipped} skipped" if skipped else "")]
    for kind, tid, at, deep, msg, tb, captured in result.problems:
        if tid.startswith("unittest.loader._FailedTest"):
            out.append(f"LOAD {tid.rsplit('.', 1)[-1]}: {msg}")
            continue
        out.append(f"{kind} {tid}  {at}" + (f" -> {deep}" if deep else ""))
        out += [f"     {l}" for l in msg.splitlines()]
        tb_lines = tb.rstrip().splitlines()
        out += ["       | " + l for l in (tb_lines if verbose else tb_lines[-TB_LINES:])]
        if captured.strip():
            out += ["       > " + l for l in captured.rstrip().splitlines()[-(40 if verbose else 10):]]
    ids = []
    for p in result.problems:
        tid = p[1].split(" ")[0]                 # subtests: "test_x (k=1)" -> test_x
        if tid not in ids and not tid.startswith("unittest.loader"):
            ids.append(tid)
    if ids:
        out.append("rerun: python tools/dev/test_brief.py " + " ".join(ids))
    return (stopped + out, 3) if stopped else (out, 1)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("names", nargs="*", help="test modules / classes / methods (default: all of tests/)")
    ap.add_argument("-k", dest="keep", help="only tests whose id contains this")
    ap.add_argument("-v", "--verbose", action="store_true", help="whole tracebacks + more captured output")
    a = ap.parse_args(argv)
    where = progress_dir()
    tidy(where)
    lines, code = run(a.names, a.keep, a.verbose)
    print("\n".join(lines), flush=True)
    tidy(where, done=True)          # the summary is out: this run's files are no longer needed
    return code


def finish(code):
    """Flush, then end at once: Python's shut-down (where a test's leftover Tk object crashed it) can't eat the
    summary or change the exit code. Nothing of ours runs at exit; the usage row is written by then."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (OSError, ValueError, AttributeError):
            pass
    os._exit(code if isinstance(code, int) else 1)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _usage import logged
    finish(logged("test_brief", main))
