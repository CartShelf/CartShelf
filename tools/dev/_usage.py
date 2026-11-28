"""Usage log for the dev helpers: one CSV line per run, to check they really save tokens.

    from _usage import logged          # in a helper's  if __name__ == "__main__":
    sys.exit(logged("push_check", main))

Columns of tools/dev/usage_log.csv (gitignored): time, helper, session, out_chars, seconds, exit.
session = $CARTSHELF_SESSION, else $CLAUDE_CODE_HOST_SESSION_ID (the desktop app's local_... id),
else blank. out_chars counts what the helper printed (stdout + stderr): a stand-in for the tokens a
session reads. CARTSHELF_DEV_NOLOG=1 turns logging off (tests). A failed log write never fails the
helper. Any helper (also Shell Studio's) may use logged() or log() directly.
"""
import csv
import os
import sys
import time
from datetime import datetime
from pathlib import Path

LOG = Path(os.environ.get("CARTSHELF_DEV_LOG", Path(__file__).resolve().parent / "usage_log.csv"))
FIELDS = ["time", "helper", "session", "out_chars", "seconds", "exit"]


class _Count:
    """Pass-through stream that counts characters written."""

    def __init__(self, stream):
        self.stream, self.chars = stream, 0

    def write(self, text):
        self.chars += len(text)
        return self.stream.write(text)

    def __getattr__(self, name):
        return getattr(self.stream, name)


def session() -> str:
    return os.environ.get("CARTSHELF_SESSION") or os.environ.get("CLAUDE_CODE_HOST_SESSION_ID", "")


def log(helper: str, out_chars: int, seconds: float, code, path: Path | None = None) -> None:
    if os.environ.get("CARTSHELF_DEV_NOLOG"):
        return
    path = Path(path or LOG)
    try:
        new = not path.exists()
        with open(path, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(FIELDS)
            w.writerow([datetime.now().isoformat(timespec="seconds"), helper, session(),
                        out_chars, f"{seconds:.2f}", code])
    except OSError:
        pass


def logged(helper: str, main, argv=None) -> int:
    """Run main(argv), log the run, return its exit code (also for --help / argparse errors)."""
    out, err = _Count(sys.stdout), _Count(sys.stderr)
    sys.stdout, sys.stderr = out, err
    start, code = time.perf_counter(), 1
    try:
        code = main(argv) if argv is not None else main()
    except SystemExit as stop:
        if stop.code is None or isinstance(stop.code, int):
            code = stop.code or 0
        else:   # SystemExit("message"): print it here, so it's counted, and exit 1 like Python would
            print(stop.code, file=sys.stderr)
            code = 1
    finally:
        sys.stdout, sys.stderr = out.stream, err.stream
        log(helper, out.chars + err.chars, time.perf_counter() - start, code)
    return code
