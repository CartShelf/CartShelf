"""Profile CartShelf's start-up (App.__init__) on the PC, the way the diagnostics time it.

    python tools/profile_startup.py [DATA_COPY] [--fresh] [--top N]

DATA_COPY: a folder to use as the data dir (default: <scratch>/retroshelf-profile). The first  [RENAME-STEP2]
run copies dev_data into it (its config.json points at your library and keeps
the label cache); later runs reuse it, so caches built by the first run (tinted badges) count,
like a second boot on the device. --fresh starts from a new copy. Prints App()'s time, then the
top entries by cumulative and by own time, plus the stat / listdir counts.

The device's own number is in Ports > CartShelf Diagnostics ("CartShelf start-up time",
diagnostics.startup(): time around App(cfg, headless=True)). 2026-11-21: 16.5 s there before
the badge cache, 6.1 s after; on the PC App() 1.96 s -> 0.89 s (library scan 0.39 s).
"""
import cProfile
import io
import os
import pstats
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    top = int(sys.argv[sys.argv.index("--top") + 1]) if "--top" in sys.argv else 30
    args = [a for a in args if not a.isdigit()]
    data = Path(args[0]) if args else Path(tempfile.gettempdir()) / "retroshelf-profile"  # RENAME-STEP2
    if "--fresh" in sys.argv and data.exists():
        shutil.rmtree(data)
    if not data.exists():
        shutil.copytree(ROOT / "dev_data", data, ignore=shutil.ignore_patterns("*.log"))
    from cartshelf.app import App
    from cartshelf.config import load_config
    cfg = load_config(None, str(data), dry_run=True, windowed=True, scale=1)
    pr = cProfile.Profile()
    t0 = time.perf_counter()
    pr.enable()
    App(cfg, headless=True)
    pr.disable()
    took = time.perf_counter() - t0
    print(f"App() took {took:.2f} s   (data: {data})")
    for order in ("cumulative", "tottime"):
        s = io.StringIO()
        pstats.Stats(pr, stream=s).sort_stats(order).print_stats(top)
        print(s.getvalue())
    stats = pstats.Stats(pr).stats
    for name in ("stat", "listdir", "scandir"):
        calls = [(v[1], v[3]) for k, v in stats.items() if k[2] == f"<built-in method nt.{name}>"
                 or k[2] == f"<built-in method posix.{name}>"]
        if calls:
            print(f"os.{name}: {sum(c for c, _ in calls)} calls, {sum(t for _, t in calls):.3f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
