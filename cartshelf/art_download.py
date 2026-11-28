"""Whether this build downloads art (owner, 2026-11-25: the paid Android and TV builds don't; "If a user wants their art on android they will need
to use our free PC tool"). The downloading and its menus are cartshelf/scraper.py and cartshelf/art_menus.py; android/stage.py leaves both out
of the Android app, so there they aren't hidden but missing. The SP and the PC have them as always.
"""
from __future__ import annotations

import importlib


def menus():
    """cartshelf.art_menus, or None where this build has no art download."""
    try:
        return importlib.import_module(f"{__package__}.art_menus")
    except ImportError:
        return None


def there() -> bool:
    return menus() is not None
