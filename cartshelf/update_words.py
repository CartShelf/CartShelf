"""One set of words for every update row: CartShelf (System Information), Knulli (System Information) and a port (This game).
owner, 2026-12-15: A checks first ("Check for update"); if there is one the row asks "Download update X?" and A downloads it."""

CHECK = "Check for update"
CHECKING = "Checking..."
CANT = "Can't check now"


def offer(new: str) -> str:
    return f"Download update {new}?"


def downloading(pct: float) -> str:
    return f"Downloading {int(pct)}%"


def latest(have: str) -> str:
    return f"{have} is the latest" if have else "Up to date"
