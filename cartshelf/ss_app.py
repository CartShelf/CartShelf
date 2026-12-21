"""CartShelf's own ScreenScraper developer ID (owner, 2026-12-19: labels from ScreenScraper for everyone).

ScreenScraper's API wants every app to send its developer ID and password (devid / devpassword), asked for once by the
app's maker on their forum; users only add their own free screenscraper.fr account if they want more art a day. So a
release carries CartShelf's ID in `ss_app.key` beside this file. That file is NEVER in git (.gitignore,
tools/dev/push_check.py): tools/dev/ss_app_key.py writes it into a build from the owner's own copy, the source stays
without it. Its contents are only lightly scrambled (any app that sends an ID can be read by its user): it keeps the ID
out of plain-text searches, nothing more. Never logged.

An ID typed on Accounts > ScreenScraper wins over this one (accounts.Accounts.dev_id).
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

KEY_FILE = Path(__file__).with_name("ss_app.key")
_MASK = b"CartShelf-ScreenScraper-app"
_cache: dict = {}


def _mix(data: bytes) -> bytes:
    return bytes(b ^ _MASK[i % len(_MASK)] for i, b in enumerate(data))


def pack(devid: str, devpassword: str) -> str:
    """The key file's text for this ID (tools/dev/ss_app_key.py)."""
    raw = json.dumps({"devid": devid, "devpassword": devpassword}).encode("utf-8")
    return base64.b64encode(_mix(raw)).decode("ascii") + "\n"


def unpack(text: str) -> tuple:
    try:
        raw = json.loads(_mix(base64.b64decode(text.strip())).decode("utf-8"))
        devid, devpassword = raw.get("devid", ""), raw.get("devpassword", "")
        if isinstance(devid, str) and isinstance(devpassword, str):
            return devid, devpassword
    except (ValueError, UnicodeDecodeError, AttributeError):
        pass
    return "", ""


def parse_text(text: str) -> tuple:
    """The owner's private file (Claude Test\\secrets\\screenscraper-dev.txt, owner 2026-12-19): JSON {"devid", "devpassword"},
    or lines "devid = ..." / "devpassword = ..." (":" works too), or just two lines, ID then password."""
    text = text.strip().lstrip("\ufeff")
    try:
        raw = json.loads(text)
        if isinstance(raw, dict):
            return str(raw.get("devid", "")).strip(), str(raw.get("devpassword", "")).strip()
    except ValueError:
        pass
    found, plain = {}, []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.replace(":", "=", 1).partition("=")
        name = key.strip().lower().replace(" ", "").replace("_", "").replace("-", "")
        if sep and name in ("devid", "id", "developerid", "login", "user", "username"):
            found.setdefault("id", value.strip())
        elif sep and name in ("devpassword", "password", "developerpassword", "pass", "pw"):
            found.setdefault("pw", value.strip())
        else:
            plain.append(line)
    if "id" in found and "pw" in found:
        return found["id"], found["pw"]
    if len(plain) == 2:
        return plain[0], plain[1]
    return "", ""


def load(path: Path | None = None) -> tuple:
    """(devid, devpassword) of this build, or ("", "") when it has none. Read once."""
    path = Path(path or KEY_FILE)
    if path not in _cache:
        try:
            _cache[path] = unpack(path.read_text(encoding="ascii"))
        except (OSError, UnicodeDecodeError):
            _cache[path] = ("", "")
    return _cache[path]
