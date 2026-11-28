"""CartShelf Scrape Helper: a Windows PC tool that puts cart art (and videos where the
source allows it) onto a CartShelf SD card.

    python -m scrapehelper            the window
    python -m scrapehelper --help     command-line use (tests, scripting)
"""
# the version shown is CartShelf's: the helper comes in the same release (setup, zip) and has no numbering of its own
# (manager, 2026-11-25: the window said v0.1.0 beside CartShelf 0.9.0)
from cartshelf import __version__ as VERSION  # noqa: E402,F401
