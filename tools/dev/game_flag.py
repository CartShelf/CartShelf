"""A pause switch for long test runs: RETROSHELF_GAME_FLAG names a file; while it exists, test_brief.py stops between modules."""
import os
from pathlib import Path


def paths():
    env = os.environ.get("RETROSHELF_GAME_FLAG")
    return [Path(env)] if env else []


def written(places=None):
    """When the flag was written (the newest, seconds), None = no flag; 0 = there, but its time can't be read."""
    times = []
    for p in paths() if places is None else places:
        try:
            times.append(p.stat().st_mtime)
        except (FileNotFoundError, NotADirectoryError):
            pass
        except OSError:
            times.append(0)
    return max(times, default=None)
