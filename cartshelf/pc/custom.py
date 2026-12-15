"""The user's own shelves and programs on the PC build (owner, 2026-11-22): e.g. Photoshop on an "Apps" shelf.

Saved in <data_dir>/custom_shelves.json:
  {"shelves": [{"id": "u1", "name": "Apps", "colour": [70, 90, 150],
                "programs": [{"id": "p1", "name": "Notepad", "target": "C:\\\\...\\\\notepad.exe",
                              "picture": null}]}]}
A program is any .exe, a Windows shortcut (.lnk) or an internet shortcut (.url); it's opened with Windows'
own "open" (launcher.open_uri), so CartShelf stays open. Removing an entry only edits this file: the
program itself is never touched.

Custom folders (owner, 2026-11-22; folders.py, functionality session): folders REPLACE the user's own shelves.
Programs are stored here (new ones on the hidden storage shelf "programs") and SHOWN through the folders the user
puts them in; no user-* shelf appears on the Systems page any more (pc.visible_systems leaves them out, but they
stay registered in systems.EXTRA so the library and its cache keep the programs, keys unchanged). `migrate` turns
each old shelf into a folder of the same name, colour and programs, once ("folders_done" in this file).

Its picture (owner picked 7A): the program's own icon (pc/icons.py, read at runtime, never shipped) or the
user's own picture. An icon (or an icon-like picture: near-square, see-through corners) goes to the art pipeline
as kind "icon": whole on every cart shape, on discs above the hub (owner, 2026-11-23; label_fit.Icon). Any other
picture is FITTED INSIDE our Deck-style cart's label with padding (never cropped there), composed here at that
label's shape, kind "alt" (label_fit's EXACT path). Cached in <data_dir>/cache/custom_labels/, rebuilt when the
program or picture changes. No picture: a printed title label on the Deck shell.
"""
from __future__ import annotations

import json
import logging
import os
import struct
from pathlib import Path

log = logging.getLogger(__name__)

FILE = "custom_shelves.json"
PROGRAM_EXTS = (".exe", ".lnk", ".url")
PREFIX = "user-"                 # shelf ids: user-u1, user-u2 ... (never clash with a console's id)
DEFAULT_COLOUR = (70, 90, 150)
STORE = "programs"               # the hidden shelf new programs are stored on (shelf id "user-programs")
LABEL_BG = (30, 32, 40)          # the label paper behind an icon
PAD = 0.14                       # empty space round the icon, as a share of the label's shorter side
LABEL_H = 600                    # label pictures are made this tall (exact shape, sharp when scaled down)


# -- the file -------------------------------------------------------------------------------------------

def path_for(data_dir) -> Path:
    return Path(data_dir) / FILE


def load(data_dir) -> dict:
    """The saved shelves; a missing or broken file = none (a broken file is left alone, never overwritten
    by load)."""
    from .. import safe_fs
    try:
        data = safe_fs.read_json(path_for(data_dir))
    except FileNotFoundError:
        return {"shelves": []}
    except (OSError, ValueError) as exc:
        log.warning("%s unreadable, shown as empty: %s", FILE, exc)
        return {"shelves": [], "broken": True}
    from .. import old_paths
    data, moved = old_paths.remap(data, data_dir)               # a picture saved in the folder of the old name (2026-11-30)
    shelves = [s for s in data.get("shelves", []) if isinstance(s, dict) and s.get("id") and s.get("name")]
    for s in shelves:
        s["programs"] = [p for p in s.get("programs", []) if isinstance(p, dict) and p.get("id") and p.get("target")]
    out = {"shelves": shelves, "folders_done": bool(data.get("folders_done"))}
    if moved:
        old_paths.said(FILE, moved, old_paths.old_folder(data_dir))
        try:
            save(data_dir, out)
        except (OSError, ValueError) as exc:
            log.warning("%s: the moved paths couldn't be saved (used for this run): %s", FILE, exc)
    return out


def save(data_dir, data: dict) -> None:
    if data.get("broken"):
        raise ValueError(f"{FILE} is damaged: fix or delete it first")
    path = path_for(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    out = {"shelves": data["shelves"]}
    if data.get("folders_done"):
        out["folders_done"] = True
    tmp.write_text(json.dumps(out, indent=1), encoding="utf-8")
    from .. import safe_fs
    safe_fs.replace(tmp, path)   # Windows may hold the file for a moment


def _new_id(taken, letter: str) -> str:
    n = 1
    while f"{letter}{n}" in taken:
        n += 1
    return f"{letter}{n}"


def _shelf(data, shelf_id):
    raw = shelf_id[len(PREFIX):] if shelf_id.startswith(PREFIX) else shelf_id
    for s in data["shelves"]:
        if s["id"] == raw:
            return s
    raise KeyError(shelf_id)


# -- shelves ----------------------------------------------------------------------------------------------

def add_shelf(data_dir, name: str, colour=DEFAULT_COLOUR) -> str:
    """A new, empty shelf; returns its shelf id ("user-u1")."""
    name = name.strip()
    if not name:
        raise ValueError("A shelf needs a name")
    data = load(data_dir)
    sid = _new_id({s["id"] for s in data["shelves"]}, "u")
    data["shelves"].append({"id": sid, "name": name, "colour": list(colour), "programs": []})
    save(data_dir, data)
    return PREFIX + sid


def rename_shelf(data_dir, shelf_id: str, name: str) -> None:
    if not name.strip():
        raise ValueError("A shelf needs a name")
    data = load(data_dir)
    _shelf(data, shelf_id)["name"] = name.strip()
    save(data_dir, data)


def set_shelf_colour(data_dir, shelf_id: str, colour) -> None:
    data = load(data_dir)
    _shelf(data, shelf_id)["colour"] = [int(c) for c in colour][:3]
    save(data_dir, data)


def remove_shelf(data_dir, shelf_id: str) -> None:
    """Removes the shelf and its entries from CartShelf only; no program is touched."""
    data = load(data_dir)
    shelf = _shelf(data, shelf_id)
    data["shelves"].remove(shelf)
    save(data_dir, data)


# -- programs ---------------------------------------------------------------------------------------------

def refused(target) -> str:
    """Why this can't be added, or ""."""
    target = Path(str(target).strip().strip('"'))
    if target.suffix.lower() not in PROGRAM_EXTS:
        return "Pick a program (.exe), a shortcut (.lnk) or an internet shortcut (.url)"
    try:
        return "" if target.is_file() else f"Not found: {target}"
    except (OSError, ValueError):
        return f"Can't be read: {target}"


def add_program(data_dir, shelf_id: str | None, target, name: str | None = None) -> str:
    """Store a program (.exe / .lnk / .url); returns the game key. shelf_id None = the hidden storage shelf
    (the folders way: the caller then puts the key in a folder, see add_to_folder)."""
    target = Path(str(target).strip().strip('"'))
    if why := refused(target):
        raise ValueError(why)
    data = load(data_dir)
    if shelf_id is None:
        if not any(sh["id"] == STORE for sh in data["shelves"]):
            data["shelves"].append({"id": STORE, "name": "Programs", "colour": list(DEFAULT_COLOUR), "programs": []})
        shelf_id = STORE
    shelf = _shelf(data, shelf_id)
    pid = _new_id({p["id"] for s in data["shelves"] for p in s["programs"]}, "p")
    shelf["programs"].append({"id": pid, "name": (name or "").strip() or target.stem, "target": str(target),
                              "picture": None, "where": "folder"})
    save(data_dir, data)
    return f"{PREFIX}{shelf['id']}:{pid}"


def _program(data, key: str):
    shelf_part, _, pid = key.partition(":")
    shelf = _shelf(data, shelf_part)
    for p in shelf["programs"]:
        if p["id"] == pid:
            return shelf, p
    raise KeyError(key)


def rename_program(data_dir, key: str, name: str) -> None:
    if not name.strip():
        raise ValueError("A program needs a name")
    data = load(data_dir)
    _program(data, key)[1]["name"] = name.strip()
    save(data_dir, data)


def set_picture(data_dir, key: str, picture) -> None:
    """The user's own picture for this entry (a .png / .jpg path), or None = the program's own icon."""
    data = load(data_dir)
    _program(data, key)[1]["picture"] = str(picture) if picture else None
    save(data_dir, data)


def remove_program(data_dir, key: str) -> None:
    """Takes the entry out of CartShelf (and out of every folder); the program itself is never touched."""
    data = load(data_dir)
    shelf, prog = _program(data, key)
    shelf["programs"].remove(prog)
    save(data_dir, data)
    from .. import folders
    for f in folders.load(data_dir)["folders"]:
        if key in f["games"]:
            folders.remove(data_dir, f["id"], key)


def add_to_folder(data_dir, target, folder_id: str | None, new_name: str = "", name: str | None = None) -> str:
    """"+" > Add a program: store it and put it in a folder (folder_id None = a new folder called new_name)."""
    from .. import folders
    key = add_program(data_dir, None, target, name)
    if folder_id is None:
        folders.new(data_dir, new_name.strip() or "My programs", None, [key])
    else:
        folders.add(data_dir, folder_id, key)
    return key


# -- where a program shows (owner, 2026-11-23): "systems" (the Systems page), "folder" or "both". A program from before has no word: in folders
WHERE = ("systems", "folder", "both")


def _word(prog: dict) -> str:
    got = prog.get("where")
    return got if got in WHERE else "folder"


def where(prog: dict, inside: bool) -> str:
    """Where it shows, worked out of the word and the folders (they can't get apart): in no folder = on the Systems page (else it could not be
    reached), whatever the word says; in a folder and the word is "systems" = both."""
    word = _word(prog)
    return "systems" if not inside else "both" if word == "systems" else word


def where_of(data_dir, key: str) -> str:
    try:
        return where(_program(load(data_dir), key)[1], bool(folders_of(data_dir, key)))
    except KeyError:
        return "folder"


def set_where(data_dir, key: str, word: str) -> None:
    if word not in WHERE:
        raise ValueError(word)
    data = load(data_dir)
    _program(data, key)[1]["where"] = word
    save(data_dir, data)


def folders_of(data_dir, key: str) -> list:
    """[(folder id, name)] of the folders it is in."""
    from .. import folders
    return [(f["id"], f["name"]) for f in folders.load(data_dir)["folders"] if key in f["games"]]


def leave_folders(data_dir, key: str) -> None:
    from .. import folders
    for fid, _ in folders_of(data_dir, key):
        folders.remove(data_dir, fid, key)


PAGE = "prog-"                   # a program's place on the Systems page: PAGE + its game key


def page_shelves(data_dir, by_key: dict) -> list:
    """[(shelf id, name, colour, game)] of the programs shown on the Systems page, in the order they were added."""
    from .. import folders
    out, held = [], {k for f in folders.load(data_dir)["folders"] for k in f["games"]}
    for s in load(data_dir)["shelves"]:
        colour = tuple(int(c) for c in (s.get("colour") or DEFAULT_COLOUR))[:3]
        for p in s["programs"]:
            game = by_key.get(f"{PREFIX}{s['id']}:{p['id']}")
            if game is not None and where(p, game.key in held) != "folder":
                out.append((f"{PAGE}{game.key}", game.title, colour, game))
    return out


def picture_stamp(game) -> tuple:
    """Changes when a program's picture does, or when its id is another program's now."""
    import os
    try:
        at = os.stat(game.label).st_mtime_ns if game.label else 0
    except OSError:
        at = 0
    return game.uri, game.title, str(game.label), at, tuple(str(p) for _, p in game.choices)


def page_picture(data_dir, shelf_id: str, height: int):
    """Its picture on the Systems page, `height` tall at its own shape; None = not one of these, or no picture."""
    import pygame
    if not str(shelf_id).startswith(PAGE):
        return None
    try:
        path = raw_picture(data_dir, _program(load(data_dir), shelf_id[len(PAGE):])[1])
        img = pygame.image.load(str(path)) if path else None
    except (KeyError, OSError, pygame.error):
        return None
    if img is None:
        return None
    img = img.convert_alpha() if pygame.display.get_surface() else img
    if img.get_flags() & pygame.SRCALPHA:
        box = img.get_bounding_rect(min_alpha=8)
        img = img.subsurface(box) if box.w and box.h else img
    from .. import consoles, scale
    if scale.finer(height, consoles.BASE_H) > 1 and img.get_height() <= 2 * height:      # its own pixels, as the consoles (consoles.load_picture)
        return img.copy()
    w = max(1, round(img.get_width() * height / img.get_height()))
    out = pygame.Surface((w, height), pygame.SRCALPHA)
    out.blit(pygame.transform.smoothscale(img, (w, height)), (0, 0))
    return out


BACKUP_SUFFIX = ".bak-before-folders"


def _backup(path: Path) -> None:
    """A copy of `path` beside it (FILE.bak-before-folders), made once and never overwritten."""
    import shutil
    dst = path.with_name(path.name + BACKUP_SUFFIX)
    if path.is_file() and not dst.exists():
        shutil.copy2(path, dst)


def migrate(data_dir) -> int:
    """Once: every old user shelf (not the storage shelf) becomes a folder with the same name, colour and
    programs; the shelf itself stays as the programs' storage. Returns how many folders were made."""
    data = load(data_dir)
    if data.get("folders_done") or data.get("broken"):
        return 0
    from .. import folders
    _backup(path_for(data_dir))                       # the old shelves file as it was (owner: keep a backup)
    _backup(folders.path_for(data_dir))               # and any folders already made
    made = 0
    for sh in data["shelves"]:
        if sh["id"] == STORE:
            continue
        keys = [f"{PREFIX}{sh['id']}:{p['id']}" for p in sh["programs"]]
        colour = tuple(int(c) for c in (sh.get("colour") or DEFAULT_COLOUR))[:3]
        folders.from_program_shelf(data_dir, sh["name"], colour, keys)
        made += 1
    data["folders_done"] = True
    if data["shelves"] or path_for(data_dir).is_file():
        save(data_dir, data)
    log.info("custom shelves -> folders: %d made", made)
    return made


# -- what CartShelf shows ----------------------------------------------------------------------------------

def is_user_shelf(shelf_id: str) -> bool:
    return str(shelf_id).startswith(PREFIX)


def is_user_game(game) -> bool:
    return is_user_shelf(getattr(game.system, "id", ""))


def systems(data_dir) -> tuple:
    """A System per user shelf (its programs stand there as their plain icons), in the order they were added."""
    from .. import shapes
    from ..systems import System
    out = []
    for s in load(data_dir)["shelves"]:
        colour = tuple(int(c) for c in (s.get("colour") or DEFAULT_COLOUR))[:3]
        name = "Program" if s["id"] == STORE else s["name"]          # (the hidden storage shelf: what its programs are called)
        out.append(System(PREFIX + s["id"], name, name[:5].upper(), shapes.PLAIN, colour, (), recursive=False))
    return tuple(out)


def games(data_dir) -> dict:
    """library.scan source: {user shelf id: [LinkGame]}, each with its label picture (label_of)."""
    from ..library import LinkGame
    by_id = {s.id: s for s in systems(data_dir)}
    out = {}
    for s in load(data_dir)["shelves"]:
        system = by_id[PREFIX + s["id"]]
        found = []
        for p in s["programs"]:
            key = f"{system.id}:{p['id']}"
            kind, label = label_of(data_dir, p) or ("label", None)
            choices = ((kind, label),) if label else ()
            if kind == "alt":                                # its plain shape: the picture itself, without the label's paper
                raw = raw_picture(data_dir, p)
                choices += (("raw", raw),) if raw and raw != label else ()
            found.append(LinkGame(system, Path(p["target"]), p.get("name") or Path(p["target"]).stem, label, key,
                                  kind, choices, uri=p["target"]))
        out[system.id] = found
    return out


def shelf_pictures(data_dir, shelf_ids) -> None:
    """The Systems page's picture for each user shelf: our own Deck-style drawing ("CartShelf" on its screen),
    copied into the launcher-icon folder the PC Systems page already reads first."""
    import shutil
    from .icons import folder
    src = deck_drawing()
    if src is None:
        return
    out = folder(data_dir)
    out.mkdir(parents=True, exist_ok=True)
    for sid in shelf_ids:
        dst = out / f"{sid}.png"
        if not dst.is_file() or dst.stat().st_size != src.stat().st_size:
            shutil.copy2(src, dst)


def deck_drawing() -> Path | None:
    """Our Deck-style drawing with "CartShelf" on its screen (assets/consoles_drawn/ports.png: since 2026-11-22
    every build shows "CartShelf" only, one icon set)."""
    from ..config import PROJECT_ROOT
    p = PROJECT_ROOT / "assets" / "consoles_drawn" / "ports.png"
    return p if p.is_file() else None


# -- label pictures -------------------------------------------------------------------------------------------

def label_shape() -> float:
    """Width / height of the Deck-style shell's label (art.label_size for "port")."""
    from ..art import label_size
    w, h = label_size("port", 1000)
    return w / h


def fit_inside(img, size, pad: float = PAD, background=LABEL_BG):
    """`img` scaled to fit inside `size` with padding (never cropped, any shape), centred on plain paper."""
    import pygame
    from .. import one_pixel  # noqa: F401 - the guard round pygame's smoothscale
    w, h = size
    room_w, room_h = max(1, w - 2 * round(min(w, h) * pad)), max(1, h - 2 * round(min(w, h) * pad))
    iw, ih = img.get_size()
    k = min(room_w / iw, room_h / ih)
    sw, sh = max(1, round(iw * k)), max(1, round(ih * k))
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    out.fill((*background, 255))
    out.blit(pygame.transform.smoothscale(img.convert_alpha() if pygame.display.get_surface() else img, (sw, sh)),
             ((w - sw) // 2, (h - sh) // 2))
    return out


def _unlink(*files) -> None:
    for f in files:
        try:
            f.unlink(missing_ok=True)
        except OSError as exc:                                           # held by another program: next time
            log.info("%s not removed: %s", f.name, exc)


def label_of(data_dir, prog: dict):
    """(kind, path) of a program's label picture, made when missing or out of date; None if there's no picture.
    "icon": the program's own icon, or an icon-like picture of the user's, kept as it is: label_fit.Icon fits it whole
    into each cart shape's own label (owner, 2026-11-23). "alt": any other picture of the user's, fitted inside the
    Deck's label. Two file names, so a library remembered from before this never shows one as the other."""
    import pygame
    from ..label_fit import icon_like
    own = bool(prog.get("picture"))
    source = Path(prog["picture"] if own else prog["target"])
    out_dir = Path(data_dir) / "cache" / "custom_labels"
    files = {"icon": out_dir / f"{prog['id']}.icon.png", "alt": out_dir / f"{prog['id']}.png"}
    stamp = out_dir / f"{prog['id']}.from"
    try:
        was = stamp.read_text(encoding="utf-8").split("\n")
    except (OSError, ValueError):                                        # none, held for a moment, or not ours
        was = []
    had = was[1] if len(was) > 1 and was[1] in files else "alt"      # a stamp from before has no kind: the Deck's
    try:
        st = source.stat()
    except OSError:                                                  # program moved: keep its last picture
        return next(((k, files[k]) for k in (had, "icon", "alt") if files[k].is_file()), None)
    key = f"{source}|{st.st_mtime_ns}|{st.st_size}"
    if len(was) > 1 and was[0] == key and files[had].is_file():
        _unlink(*(f for k, f in files.items() if k != had and f.is_file()))   # (not at once: a library remembered
        return had, files[had]                                                # from before may still show it)
    img = None
    try:
        img = pygame.image.load(str(source)) if own else program_icon(source)
    except (pygame.error, OSError, ValueError) as exc:
        log.info("no picture for %s: %s", prog.get("name"), exc)
    if img is None:
        _unlink(*files.values(), stamp)
        return None
    kind = "icon" if not own or icon_like(img) else "alt"
    if kind == "alt":
        img = fit_inside(img, (max(1, round(LABEL_H * label_shape())), LABEL_H))
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        pygame.image.save(img, str(files[kind]))
        stamp.write_text(f"{key}\n{kind}", encoding="utf-8")
    except (pygame.error, OSError) as exc:                               # a full disk: this program has no picture,
        log.warning("picture of %s not saved: %s", prog.get("name"), exc)   # the others do
        _unlink(files[kind], stamp)
        return None
    return kind, files[kind]


def raw_picture(data_dir, prog: dict) -> Path | None:
    """The program's picture with nothing round it (the plain-icon shape): its icon, or the user's own picture as it is;
    the last one kept if that file is gone; None if there's none."""
    got = label_of(data_dir, prog)
    if got is None:
        return None
    own = Path(prog["picture"]) if prog.get("picture") else None
    return own if got[0] == "alt" and own is not None and own.is_file() else got[1]


def program_icon(path: Path):
    """The program's own icon as a pygame Surface (trimmed), or None. A .lnk shows its target's icon,
    a .url its IconFile."""
    import pygame
    from . import icons
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".lnk":
        p = lnk_icon_source(p) or p
    elif ext == ".url":
        p = url_icon_source(p)
        if p is None:
            return None
    got = icons.exe_icon_rgba(p)
    if not got or not got[2]:
        return None
    img = pygame.image.frombuffer(bytes(got[2]), (got[0], got[1]), "RGBA").copy()
    return icons._trim(img)


def url_icon_source(path: Path) -> Path | None:
    """An internet shortcut's IconFile= (its [InternetShortcut] section), if that file exists."""
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().lower().startswith("iconfile="):
                icon = Path(line.split("=", 1)[1].strip().strip('"'))
                return icon if icon.is_file() else None
    except OSError:
        pass
    return None


def lnk_icon_source(path: Path) -> Path | None:
    """A Windows shortcut's icon file (its IconLocation, else its target's local path), read from the
    .lnk itself (MS-SHLLINK layout: header, optional ID list, LinkInfo, string data). None if unreadable."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    try:
        if len(data) < 76 or struct.unpack_from("<I", data, 0)[0] != 0x4C:
            return None
        flags = struct.unpack_from("<I", data, 20)[0]
        pos = 76
        if flags & 0x01:                                  # HasLinkTargetIDList
            pos += 2 + struct.unpack_from("<H", data, pos)[0]
        local = None
        if flags & 0x02:                                  # HasLinkInfo
            info_size, header_size, info_flags = struct.unpack_from("<III", data, pos)
            if info_flags & 0x01:                         # VolumeIDAndLocalBasePath
                base_off = struct.unpack_from("<I", data, pos + 16)[0]
                end = data.index(b"\0", pos + base_off)
                local = data[pos + base_off:end].decode("mbcs" if os.name == "nt" else "latin-1", "replace")
                if header_size >= 0x24:                   # a Unicode base path too
                    uoff = struct.unpack_from("<I", data, pos + 28)[0]
                    if uoff:
                        uend = pos + uoff
                        while data[uend:uend + 2] != b"\0\0":
                            uend += 2
                        local = data[pos + uoff:uend].decode("utf-16-le", "replace")
            pos += info_size
        unicode = bool(flags & 0x80)                      # IsUnicode
        strings = {}
        for bit, name in ((0x04, "name"), (0x08, "relpath"), (0x10, "workdir"), (0x20, "args"), (0x40, "icon")):
            if flags & bit:
                n = struct.unpack_from("<H", data, pos)[0]
                pos += 2
                size = n * 2 if unicode else n
                raw = data[pos:pos + size]
                strings[name] = raw.decode("utf-16-le" if unicode else "mbcs" if os.name == "nt" else "latin-1",
                                           "replace")
                pos += size
        for candidate in (strings.get("icon"), local):
            if candidate:
                c = Path(os.path.expandvars(candidate))
                if c.is_file():
                    return c
    except (struct.error, ValueError, IndexError):
        return None
    return None
