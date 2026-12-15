"""Custom launch settings: a port's own launch options, changed in START > This game (owner, 2026-12-06: "can this be in the
cartshelf 'this game' settings? ... maybe under a sub section called custom launch settings?"; contract:
side-session-notes launch-settings-spec-2026-12-06.md).

Two files in `<ports folder>/.cartshelf/` (the SP: /userdata/roms/ports/.cartshelf/), `<stem>` = the launcher's name without
.sh (Game.sh -> Game):
  <stem>.options.json   the DECLARATION: ships with the port, written by us. What may be set, the words, the defaults.
  <stem>.env            the VALUES: CartShelf writes it, one KEY=value line per option (LF); a port's install may seed it once
                        from the port's old settings (its valid values are shown, not the defaults). The port's .sh parses it
                        (only its known keys and their allowed values, the spec's `while IFS='=' read -r k v` loop); an older
                        port script may source it (`. "$cs_opts"`), so it is written as if a shell ran it.

The .env file may be run by a shell, so nothing reaches it that the declaration doesn't allow AND that doesn't match KEY / VALUE
below (letters, digits and . _ - only: no quotes, spaces, $, `, ;, newlines ...). Names a shell or PortMaster's control.txt
already uses are refused as keys (PATH, IFS, LD_*, ESUDO ...). Nothing in the values file is trusted on read either: a line
that isn't a declared key with one of its choices is the default.

A bad declaration in any way = no section and one log line; never an exception. Nothing here runs during play: the files are
read when This game opens and written when a value changes, in the menu.
"""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from pathlib import Path

from . import safe_fs
from .record import record

log = logging.getLogger(__name__)

TITLE = "Custom launch settings"
FOLDER = ".cartshelf"
DECLARATION = ".options.json"
VALUES = ".env"
VERSION = 1

KEY = re.compile(r"[A-Z][A-Z0-9_]{0,40}")
VALUE = re.compile(r"[A-Za-z0-9._-]{1,32}")
MAX_OPTIONS, MIN_CHOICES, MAX_CHOICES = 16, 2, 12      # (manager, 2026-12-06: StS2 has 13 rows and 11-step sliders)
MAX_BYTES = 64 * 1024          # a declaration or values file bigger than this is not one of ours
LABEL_CHARS, INFO_CHARS = 60, 600

# Names a shell, the dynamic loader or PortMaster's control.txt / device_info.txt use: a port's option may never set them.
RESERVED = frozenset({
    "PATH", "IFS", "HOME", "ENV", "SHELL", "SHELLOPTS", "CDPATH", "PWD", "OLDPWD", "PS1", "PS2", "PS3", "PS4", "PPID", "UID",
    "EUID", "USER", "LOGNAME", "TERM", "TMPDIR", "TZ", "LANG", "LANGUAGE", "HOSTNAME", "MAIL", "OPTIND", "OPTARG", "LINENO",
    "RANDOM", "SECONDS", "HISTFILE", "PROMPT_COMMAND", "POSIXLY_CORRECT", "DISPLAY", "ANALOG_STICKS", "LOWRES",
})
RESERVED_PREFIXES = ("LD_", "LC_", "BASH", "ESUDO", "GPTOKEYB", "DEVICE_", "DISPLAY_", "ASPECT_", "CFW_", "XDG_")

_told: set = set()             # (file, size, mtime): a bad file is logged once, not at every This game


@record
class Option:
    key: str
    label: str
    default: str
    info: str
    choices: tuple             # ((value, label), ...)

    def values(self) -> tuple:
        return tuple(v for v, _ in self.choices)


@record
class Declaration:
    info: str
    options: tuple             # (Option, ...)

    def keys(self) -> tuple:
        return tuple(o.key for o in self.options)


class Bad(ValueError):
    """What is wrong with a declaration (logged, never shown)."""


# -- which files -----------------------------------------------------------------------------------------------------

def is_port(game) -> bool:
    """A port: the Ports system's .sh launcher. Nothing else ever gets the section (a PC Steam / Epic game, a ROM, a program)."""
    return getattr(getattr(game, "system", None), "id", "") == "ports" and str(getattr(game, "path", "")).lower().endswith(".sh")


def files(game) -> tuple | None:
    """(declaration, values) paths for a port: next to its .sh, where CartShelf got the launcher from; None = not a port."""
    if not is_port(game):
        return None
    path = Path(game.path)
    stem = path.name[:-3]
    if not stem or stem.startswith("."):
        return None
    folder = path.parent / FOLDER
    return folder / (stem + DECLARATION), folder / (stem + VALUES)


# -- the declaration ---------------------------------------------------------------------------------------------------

def reserved(key: str) -> bool:
    return key in RESERVED or key.startswith(RESERVED_PREFIXES)


def good_key(key) -> bool:
    return isinstance(key, str) and KEY.fullmatch(key) is not None and not reserved(key)


def good_value(value) -> bool:
    return isinstance(value, str) and VALUE.fullmatch(value) is not None


def _words(raw, what: str, most: int, empty_ok: bool = False) -> str:
    """Display text: a string, its whitespace (newlines too) one space, other control characters dropped, cut to `most`."""
    if raw is None and empty_ok:
        return ""
    if not isinstance(raw, str):
        raise Bad(f"{what} is not text")
    text = " ".join("".join(ch for ch in raw if ch.isprintable() or ch.isspace()).split())
    if not text and not empty_ok:
        raise Bad(f"{what} is empty")
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def parse(data) -> Declaration:
    """A declaration from its JSON value; Bad says why it isn't one."""
    if not isinstance(data, dict):
        raise Bad("not an object")
    version = data.get("version")
    if type(version) is not int or version != VERSION:
        raise Bad(f"version {version!r}, not {VERSION}")
    raw = data.get("options")
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_OPTIONS:
        raise Bad(f"options: a list of 1 to {MAX_OPTIONS}")
    options, keys = [], set()
    for n, o in enumerate(raw, 1):
        if not isinstance(o, dict):
            raise Bad(f"option {n} is not an object")
        key = o.get("key")
        if not good_key(key):
            raise Bad(f"option {n}: key {key!r} not allowed")
        if key in keys:
            raise Bad(f"option {n}: key {key} twice")
        keys.add(key)
        choices = o.get("choices")
        if not isinstance(choices, list) or not MIN_CHOICES <= len(choices) <= MAX_CHOICES:
            raise Bad(f"{key}: choices: a list of {MIN_CHOICES} to {MAX_CHOICES}")
        pairs, seen = [], set()
        for c in choices:
            if not isinstance(c, dict):
                raise Bad(f"{key}: a choice is not an object")
            value = c.get("value")
            if not good_value(value):
                raise Bad(f"{key}: value {value!r} not allowed")
            if value in seen:
                raise Bad(f"{key}: value {value} twice")
            seen.add(value)
            pairs.append((value, _words(c.get("label"), f"{key}={value} label", LABEL_CHARS)))
        default = o.get("default")
        if default not in seen:
            raise Bad(f"{key}: default {default!r} is not one of its choices")
        options.append(Option(key, _words(o.get("label"), f"{key} label", LABEL_CHARS), default,
                              _words(o.get("info"), f"{key} info", INFO_CHARS, empty_ok=True), tuple(pairs)))
    return Declaration(_words(data.get("info"), "info", INFO_CHARS, empty_ok=True), tuple(options))


def _read(path: Path) -> bytes | None:
    """The file's bytes, None when there is none; Bad when it can't be one of ours (not a plain file, too big)."""
    try:
        st = path.stat()
    except OSError:
        return None
    if not path.is_file():
        raise Bad("not a file")
    if st.st_size > MAX_BYTES:
        raise Bad(f"{st.st_size} bytes")
    return path.read_bytes()


def _tell(path: Path, why: str) -> None:
    try:
        st = path.stat()
        mark = (str(path), st.st_size, st.st_mtime_ns)
    except OSError:
        mark = (str(path), None, None)
    if mark not in _told:
        _told.add(mark)
        log.warning("launch settings: %s ignored: %s", path.name, why)


def load_path(path: Path) -> Declaration | None:
    """The declaration in `path`, or None (no file, or a bad one: logged once). Never raises."""
    try:
        raw = _read(path)
        if raw is None:
            return None
        return parse(json.loads(raw.decode("utf-8-sig")))
    except (Bad, ValueError, UnicodeDecodeError, RecursionError, OSError) as exc:
        _tell(path, str(exc).splitlines()[0][:120] if str(exc) else type(exc).__name__)
        return None


def declaration(game) -> Declaration | None:
    """The game's declaration: a port with a good one, else None."""
    where = files(game)
    return None if where is None else load_path(where[0])


# -- the values --------------------------------------------------------------------------------------------------------

def read_values(decl: Declaration, path: Path) -> dict:
    """{key: value} for every option: the file's value where it is a declared key with one of its choices, else the default."""
    out = {o.key: o.default for o in decl.options}
    allowed = {o.key: set(o.values()) for o in decl.options}
    try:
        raw = _read(path)
        text = raw.decode("utf-8-sig") if raw is not None else ""
    except (Bad, OSError, UnicodeDecodeError):
        return out
    for line in text.split("\n"):
        key, eq, value = line.rstrip("\r").partition("=")
        if eq and key in allowed and value in allowed[key] and good_key(key) and good_value(value):
            out[key] = value
    return out


def render(decl: Declaration, values: dict) -> bytes:
    """The values file: every declared option, in order, `KEY=value\\n`. ValueError if anything isn't allowed (never written)."""
    lines = []
    for o in decl.options:
        value = values.get(o.key, o.default)
        if not good_key(o.key) or not good_value(value) or value not in o.values():
            raise ValueError(f"{o.key}: value not allowed")
        lines.append(f"{o.key}={value}\n")
    extra = set(values) - set(decl.keys())
    if extra:
        raise ValueError(f"{len(extra)} undeclared key(s)")
    return "".join(lines).encode("ascii")


def write_values(decl: Declaration, path: Path, values: dict) -> None:
    """Writes the values file atomically: a temporary file in the same folder, flushed, then renamed over it. Raises
    ValueError (nothing written) for anything not allowed, OSError when the disk says no (the old file stays)."""
    data = render(decl, values)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        safe_fs.replace(tmp, path)      # (os.replace, retried while Windows holds the file a moment)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def set_value(game, key: str, value: str) -> bool:
    """One option changed in the menu: the whole file written again, only when the value is new. True = written."""
    where = files(game)
    decl = None if where is None else load_path(where[0])
    if decl is None or key not in decl.keys():
        return False
    values = read_values(decl, where[1])
    if values.get(key) == value and where[1].exists():
        return False
    values[key] = value
    write_values(decl, where[1], values)
    return True


# -- the menu ----------------------------------------------------------------------------------------------------------

def game_row(app, game):
    """This game's "Custom launch settings" row: only for a port with a good declaration."""
    decl = declaration(game)
    if decl is None:
        return None
    from .menus import submenu
    return submenu(TITLE, lambda: page(app, game), f"{game.title}'s own options, used the next time it starts.")


def page(app, game):
    """One row per option: Left / Right picks, and it is saved at once. The section's words are the page's paragraph; a row's
    words are its help line. Values: the .env's valid ones (a seeded file too), else the default; a bad line stays in the file
    until the next change writes it again. Many options (StS2: 13) scroll like other long pages (manager, 2026-12-06)."""
    from .menus import Item, Menu
    decl = declaration(game)
    menu = Menu(TITLE, [])
    if decl is None:                     # gone or broken since This game opened
        menu.paragraph = ("This game has no launch settings now.",)
        return menu
    where = files(game)
    values = read_values(decl, where[1])

    def saver(key):
        def save(value):
            try:
                if set_value(game, key, value):
                    values[key] = value
            except (OSError, ValueError) as exc:
                log.warning("launch settings: %s not saved: %s", key, type(exc).__name__)
                app.notify("Couldn't save that setting", 3)
        return save

    def row(o):
        return Item(o.label, "choice", options=list(o.choices), help=o.info,
                    get=lambda: values.get(o.key, o.default), set=saver(o.key))
    menu.items = [row(o) for o in decl.options]
    if decl.info:
        menu.paragraph = (decl.info,)
    return menu
