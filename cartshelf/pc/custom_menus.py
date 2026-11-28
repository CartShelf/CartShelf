"""Menus for the user's own programs and the "+" bay on the PC build (owner, 2026-11-22; mock-ups approved:
"+" = a dashed empty bay at the end of the Systems page, programs shown as 7A). Programs are shown through custom
folders (folders.py, functionality session); "+" offers Add a program (asks which folder) / New custom folder.

Pages are plain menus.Menu / menus.Item, so they look like every other CartShelf page. The App wires them
in at three places (hooks owned by the functionality session; each is one call into this file):
  A on the "+" bay (shelf id ADD_ID)        -> add_menu(app)
  START on one of the user's programs        -> game_items (Rename / Change picture) + leave_items (Remove or uninstall...)
  build_shelves keeps the "+" bay even when empty -> always_shown(system_id)
Picking a file uses Windows' own Open dialog (comdlg32 via ctypes: no new library in the exe); a path
can be typed instead with the on-screen keyboard (controller).
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from . import custom

log = logging.getLogger(__name__)

ADD_ID = "add"   # the "+" bay's shelf id


def add_system():
    """The "+" bay's shelf: last on the PC Systems page."""
    from ..systems import System
    return System(ADD_ID, "Add", "+", "port", (90, 92, 104), (), recursive=False)


def add_bay_picture(path: Path, size=(300, 366)) -> Path:
    """The "+" bay (owner's pick A, 2026-11-22): an empty dashed bay with a +, drawn in code, saved where the
    PC Systems page looks first (the launcher-icon folder in the data dir). Never shipped as a file."""
    import pygame
    if path.is_file():
        return path
    from ..add_system import drawing
    s = drawing(size)
    path.parent.mkdir(parents=True, exist_ok=True)
    pygame.image.save(s, str(path))
    return path


def always_shown(system_id: str) -> bool:
    """Kept on the Systems page with no games: the "+" bay (folders show themselves, folders.py)."""
    return system_id == ADD_ID


def subtitle(shelf) -> str | None:
    """The line under a shelf's name on the Systems page, where it isn't "N games"."""
    if getattr(shelf, "id", "") == ADD_ID:
        return "programs, folders, systems"
    return None


# -- refreshing after a change -------------------------------------------------------------------------

def refresh(app, notice: str = "") -> None:
    """Pick up a change: the PC system list (user shelves) and a rescan, then a short message."""
    from .. import pc
    from ..systems import for_build
    pc._DATA[0] = app.cfg.data_dir   # (pc.setup sets it at start-up; never rely on that here)
    app.systems = pc.visible_systems(for_build("pc"))
    app.scan_systems = app.systems
    app.rescan()
    if notice:
        app.notify(notice, 3)


def _try(app, job, done: str) -> bool:
    try:
        job()
    except (ValueError, KeyError, OSError) as exc:
        app.notify(str(exc), 4)
        return False
    refresh(app, done)
    return True


# -- Windows' own Open dialog -------------------------------------------------------------------------------

PROGRAMS_FILTER = "Programs and shortcuts\0*.exe;*.lnk;*.url\0All files\0*.*\0\0"
PICTURES_FILTER = "Pictures\0*.png;*.jpg;*.jpeg\0\0"


def pick_file(title: str, file_filter: str, owner=None) -> str | None:
    """Windows' Open dialog (blocks until closed); the chosen path, or None (cancelled / not Windows)."""
    if not sys.platform.startswith("win"):
        return None
    import ctypes
    from ctypes import wintypes

    class OPENFILENAMEW(ctypes.Structure):
        _fields_ = [("lStructSize", wintypes.DWORD), ("hwndOwner", wintypes.HWND), ("hInstance", wintypes.HINSTANCE),
                    ("lpstrFilter", wintypes.LPCWSTR), ("lpstrCustomFilter", wintypes.LPWSTR),
                    ("nMaxCustFilter", wintypes.DWORD), ("nFilterIndex", wintypes.DWORD),
                    ("lpstrFile", wintypes.LPWSTR), ("nMaxFile", wintypes.DWORD),
                    ("lpstrFileTitle", wintypes.LPWSTR), ("nMaxFileTitle", wintypes.DWORD),
                    ("lpstrInitialDir", wintypes.LPCWSTR), ("lpstrTitle", wintypes.LPCWSTR),
                    ("Flags", wintypes.DWORD), ("nFileOffset", wintypes.WORD), ("nFileExtension", wintypes.WORD),
                    ("lpstrDefExt", wintypes.LPCWSTR), ("lCustData", wintypes.LPARAM), ("lpfnHook", ctypes.c_void_p),
                    ("lpTemplateName", wintypes.LPCWSTR), ("pvReserved", ctypes.c_void_p),
                    ("dwReserved", wintypes.DWORD), ("FlagsEx", wintypes.DWORD)]
    buf = ctypes.create_unicode_buffer(1024)
    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.hwndOwner = owner
    ofn.lpstrFilter = file_filter
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = len(buf)
    ofn.lpstrTitle = title
    # OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR | OFN_NODEREFERENCELINKS (keep a .lnk as the .lnk)
    ofn.Flags = 0x1000 | 0x800 | 0x8 | 0x100000
    try:
        ok = ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn))
    except OSError as exc:
        log.warning("file picker failed: %s", exc)
        return None
    return buf.value if ok and buf.value else None


# -- Windows' own folder picker (2026-11-22; for the first-start ROM folder setup and anywhere a folder is chosen) --

FOS_PICKFOLDERS, FOS_FORCEFILESYSTEM, FOS_PATHMUSTEXIST = 0x20, 0x40, 0x800
_CLSID_FILEOPENDIALOG = "{DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7}"
_IID_IFILEOPENDIALOG = "{D57C7288-D4AD-4768-BE02-9D969532D960}"
_CANCELLED = -2147023673   # HRESULT_FROM_WIN32(ERROR_CANCELLED) = 0x800704C7
# vtable slots (IUnknown 0-2, IModalWindow::Show 3, IFileDialog ...; IShellItem::GetDisplayName 5)
_RELEASE, _SHOW, _SET_OPTIONS, _GET_OPTIONS, _SET_TITLE, _GET_RESULT, _ITEM_NAME = 2, 3, 9, 10, 17, 20, 5
_SIGDN_FILESYSPATH = -2147123200   # 0x80058000 as a signed int


class _Cancelled(Exception):
    """The user closed the folder picker."""


def _com():
    import ctypes
    from ctypes import wintypes
    ole32 = ctypes.windll.ole32
    ole32.CoInitialize(None)    # S_FALSE when already initialised on this thread: fine

    def guid(text):
        g = (ctypes.c_byte * 16)()
        if ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(g)) != 0:
            raise OSError(f"bad GUID {text}")
        return g
    return ctypes, wintypes, ole32, guid


def _method(ctypes, obj, slot, restype, *argtypes):
    """Method `slot` of COM object `obj` (a c_void_p) as a callable taking the remaining arguments."""
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    fn = proto(vtbl[slot])
    return lambda *a: fn(obj, *a)


def _open_folder_dialog(ctypes, ole32, guid):
    """A FileOpenDialog COM object set to pick folders (caller releases it)."""
    dialog = ctypes.c_void_p()
    hr = ole32.CoCreateInstance(ctypes.byref(guid(_CLSID_FILEOPENDIALOG)), None, 1,   # CLSCTX_INPROC_SERVER
                                ctypes.byref(guid(_IID_IFILEOPENDIALOG)), ctypes.byref(dialog))
    if hr != 0 or not dialog:
        raise OSError(f"FileOpenDialog not available ({hr})")
    get_opts = _method(ctypes, dialog, _GET_OPTIONS, ctypes.c_long, ctypes.POINTER(ctypes.c_uint))
    set_opts = _method(ctypes, dialog, _SET_OPTIONS, ctypes.c_long, ctypes.c_uint)
    opts = ctypes.c_uint()
    get_opts(ctypes.byref(opts))
    set_opts(opts.value | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST)
    return dialog


def _pick_folder_modern(title: str, owner=None) -> str | None:
    """Windows Vista+ "Select Folder" dialog (IFileOpenDialog + FOS_PICKFOLDERS). Raises _Cancelled on Cancel,
    OSError if the dialog can't be used."""
    ctypes, wintypes, ole32, guid = _com()
    dialog = _open_folder_dialog(ctypes, ole32, guid)
    release = _method(ctypes, dialog, _RELEASE, ctypes.c_ulong)
    try:
        _method(ctypes, dialog, _SET_TITLE, ctypes.c_long, ctypes.c_wchar_p)(title)
        hr = _method(ctypes, dialog, _SHOW, ctypes.c_long, ctypes.c_void_p)(owner)
        if hr == _CANCELLED:
            raise _Cancelled()
        if hr != 0:
            raise OSError(f"folder picker failed ({hr})")
        item = ctypes.c_void_p()
        if _method(ctypes, dialog, _GET_RESULT, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(item)) != 0:
            raise OSError("no folder returned")
        try:
            name = ctypes.c_wchar_p()
            hr = _method(ctypes, item, _ITEM_NAME, ctypes.c_long, ctypes.c_int,
                         ctypes.POINTER(ctypes.c_wchar_p))(_SIGDN_FILESYSPATH, ctypes.byref(name))
            if hr != 0 or not name.value:
                raise OSError("not a folder on disk")
            path = name.value
            ole32.CoTaskMemFree(name)
            return path
        finally:
            _method(ctypes, item, _RELEASE, ctypes.c_ulong)()
    finally:
        release()


def _pick_folder_classic(title: str, owner=None) -> str | None:
    """The older "Browse For Folder" dialog (SHBrowseForFolderW): the fallback."""
    ctypes, wintypes, ole32, guid = _com()

    class BROWSEINFOW(ctypes.Structure):
        _fields_ = [("hwndOwner", wintypes.HWND), ("pidlRoot", ctypes.c_void_p), ("pszDisplayName", wintypes.LPWSTR),
                    ("lpszTitle", wintypes.LPCWSTR), ("ulFlags", wintypes.UINT), ("lpfn", ctypes.c_void_p),
                    ("lParam", wintypes.LPARAM), ("iImage", ctypes.c_int)]
    shell32 = ctypes.windll.shell32
    shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    name = ctypes.create_unicode_buffer(260)
    info = BROWSEINFOW(owner, None, ctypes.cast(name, wintypes.LPWSTR), title, 0x0001 | 0x0040, None, 0, 0)
    pidl = shell32.SHBrowseForFolderW(ctypes.byref(info))   # BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE
    if not pidl:
        return None
    path = ctypes.create_unicode_buffer(1024)
    ok = shell32.SHGetPathFromIDListW(ctypes.c_void_p(pidl), path)
    ole32.CoTaskMemFree(ctypes.c_void_p(pidl))
    return path.value if ok and path.value else None


def pick_folder(title: str = "Pick a folder", owner=None) -> str | None:
    """Windows' own folder picker (blocks until closed): the chosen folder, or None (cancelled / not Windows).
    The modern "Select Folder" dialog; the classic "Browse For Folder" one if that can't be used."""
    if not sys.platform.startswith("win"):
        return None
    try:
        return _pick_folder_modern(title, owner)
    except _Cancelled:
        return None
    except (OSError, AttributeError, ValueError) as exc:
        log.info("modern folder picker unavailable (%s): the classic one", exc)
    try:
        return _pick_folder_classic(title, owner)
    except (OSError, AttributeError, ValueError) as exc:
        log.warning("folder picker failed: %s", exc)
        return None


def _window():
    try:
        import pygame
        return pygame.display.get_wm_info().get("window")
    except Exception:
        return None


# -- pages ----------------------------------------------------------------------------------------------------

def add_menu(app):
    """The "+" bay (owner, 2026-11-22: custom folders replace "Add a shelf")."""
    from .. import add_system
    from ..menus import Menu, new_folder_page, submenu
    rows = [
        submenu("Add a program", lambda: add_program_page(app),
                "Put any program (.exe), shortcut (.lnk) or internet shortcut (.url) on the Systems page or in a folder."),
        submenu("New custom folder", lambda: new_folder_page(app),
                "A folder on the Systems page for any games and programs: name it and pick its colour."),
    ]
    if add_system.offered(app):
        rows.append(submenu(add_system.TITLE, lambda: add_system.page(app), add_system.HELP))
    return Menu("Add", rows)


NEW_FOLDER = "+new"


WHERE = [("systems", "Systems page"), ("folder", "In a folder"), ("both", "Both")]
WHERE_HELP = "The Systems page, next to your consoles, or inside one of your folders."


def add_program_page(app, folder_id: str | None = None):
    """"+" > Add a program, on one page (owner's pick A, 2026-11-25): the program's card (A = Windows' picker, Y = type where it is), its name and where it
    shows (dim until there is a program; the folder's rows only when it goes in one), and the big button. It stays open when adding fails."""
    from .. import folders
    from ..menus import Item, Menu
    found = [(f["id"], f["name"]) for f in folders.load(app.cfg.data_dir)["folders"]]
    options = found + [(NEW_FOLDER, "New folder...")]
    pick = folder_id if folder_id in dict(found) else (found[0][0] if found else NEW_FOLDER)
    state = {"target": "", "name": "", "folder": pick, "new": "My programs", "where": "folder" if folder_id in dict(found) else "systems",
             "icon": None, "said": ""}

    def take(target: str) -> None:
        """A program was picked or typed: shown with its icon, its name filled in, the cursor on the button."""
        target = str(target).strip().strip('"')
        if not target:
            return
        why = custom.refused(target)
        if why:
            state["said"] = "".join(ch for ch in why if ch.isprintable())
            again()
            return
        if state["name"] in ("", Path(state["target"]).stem):           # (a name of one's own stays)
            state["name"] = Path(target).stem
        state["target"], state["said"] = target, ""
        try:
            state["icon"] = custom.program_icon(Path(target))
        except Exception:  # noqa: BLE001 - an odd icon is never worth the page
            log.info("no icon for the picked program", exc_info=True)
            state["icon"] = None
        again()
        menu.sel = len(menu.items) - 1

    def browse():
        take(pick_file("Pick a program", PROGRAMS_FILTER, _window()) or "")

    def type_it():
        app.open_keyboard("Where the program is", state["target"], take)

    def add():
        page = app.menu
        app.menu = None
        if not added():
            app.menu = page                                  # nothing typed is lost

    def added() -> bool:
        def job():
            if state["where"] == "systems":
                key = custom.add_program(app.cfg.data_dir, None, state["target"], state["name"])
            else:
                key = custom.add_to_folder(app.cfg.data_dir, state["target"], None if state["folder"] == NEW_FOLDER else state["folder"],
                                           state["new"], state["name"])
            custom.set_where(app.cfg.data_dir, key, state["where"])
        return _try(app, job, f"Added {title()}")

    def title() -> str:
        return state["name"].strip() or Path(state["target"]).stem

    def none_yet() -> bool:
        return not state["target"]

    def again():
        menu.items[:] = rows()
        menu.load()

    def put(key, anew=False):
        def to(v):
            state[key] = v
            if anew:
                again()
        return to

    def card():
        if none_yet():
            return None, "Program", "None picked yet"
        return state["icon"], title(), state["target"]

    def rows():
        out = [
            Item("Choose..." if none_yet() else "Change...", action=browse, alt=type_it, alt_words="Type the path", card=card,
                 help=state["said"] or "Opens Windows' own picker. No mouse? Type where the program is."),
            Item("Name", "text", get=lambda: state["name"], set=put("name"), off=none_yet, help="What it is called on the shelf."),
            Item("Show it on", "choice", options=WHERE, get=lambda: state["where"], set=put("where", True), off=none_yet, help=WHERE_HELP)]
        if state["where"] != "systems" and not none_yet():
            out.append(Item("Folder", "choice", options=options, get=lambda: state["folder"], set=put("folder", True), help="Which of your folders it goes in."))
            if state["folder"] == NEW_FOLDER:
                out.append(Item("New folder's name", "text", get=lambda: state["new"], set=put("new"), help="What the new folder is called."))
        return out + [Item("Add it", action=add, off=none_yet, says=lambda: "Pick a program first" if none_yet() else f"Add {title()}",
                           help="Puts it on the Systems page." if state["where"] == "systems" else "Puts it in the folder." if state["where"] == "folder"
                           else "Puts it on the Systems page and in the folder.")]
    menu = Menu("Add a program", rows(), form=True)
    return menu


def where_item(app, game):
    """This program > Show it on."""
    from ..menus import Item, Menu, add_to_folder
    data, key = app.cfg.data_dir, game.key

    def put(word):
        now = custom.where_of(data, key)
        if word == now:
            return
        inside = custom.folders_of(data, key)
        if word == "systems" and inside:                    # owner's word through the manager: ask, then take it out
            names = ", ".join(n for _, n in inside[:3]) + (" ..." if len(inside) > 3 else "")

            def yes():
                custom.leave_folders(data, key)
                custom.set_where(data, key, "systems")
            app.open_submenu(_confirm(app, "Only on the Systems page?", f"It leaves {names}.", "Take it out", lambda: _try(app, yes, "On the Systems page")))
            return
        if word != "systems" and not inside:                # in no folder yet: which one? (none picked: it stays on the Systems page)
            custom.set_where(data, key, word)
            app.open_submenu(add_to_folder(app, game))
            return
        custom.set_where(data, key, word)
        app.notify(dict(WHERE)[word], 2)
        app.build_shelves()
    return Item("Show it on", "choice", options=WHERE, get=lambda: custom.where_of(data, key), set=put, help="The Systems page, or inside your folders.")


def _confirm(app, title: str, words: str, do: str, yes):
    from ..menus import ask_first

    def go():
        app.menu = None
        yes()
    return ask_first(app, title, [words], do, go, "")


def game_items(app, game) -> list:
    """START on one of the user's programs: Rename, Change picture (leave_items: the last row)."""
    from ..menus import Item, Menu, submenu
    data, key = app.cfg.data_dir, game.key

    def picture_page():
        def use(path):
            """A picked or typed picture (one row, owner 2026-11-25: A = Windows' picker, Y = type it)."""
            path = str(path or "").strip().strip('"')
            if not path:
                return
            p = Path(path)
            try:
                ok = p.suffix.lower() in (".png", ".jpg", ".jpeg") and p.is_file()
            except (OSError, ValueError):
                ok = False
            if not ok:
                app.notify("".join(ch for ch in f"No picture there: {path}" if ch.isprintable()), 4)
                return
            if _try(app, lambda: custom.set_picture(data, key, path), "Picture changed"):
                app.menu = None

        def typed():
            app.open_keyboard("Where the picture is", "", use)
        return Menu("Change picture", [
            Item("Its own icon", action=lambda: _try(app, lambda: custom.set_picture(data, key, None), "Its own icon"),
                 close=True),
            Item("My picture...", action=lambda: use(pick_file("Pick a picture", PICTURES_FILTER, _window())), alt=typed, alt_words="Type the path",
                 help="A .png or .jpg of your own: Windows' file picker. No mouse? Y: type where it is."),
        ])
    return [
        Item("Rename", "text", get=lambda: game.title,
             set=lambda v: _try(app, lambda: custom.rename_program(data, key, v), "Renamed"),
             help="What the shelf calls it."),
        submenu("Change picture", picture_page, "Its own icon, or your own picture."),
        where_item(app, game),
    ]


def leave_items(app, game) -> list:
    """The last row for one of the user's programs: Remove or uninstall... (pc/uninstall.py; owner 2026-11-23)."""
    from . import uninstall
    data, key = app.cfg.data_dir, game.key
    return uninstall.program_items(app, game, lambda: _confirm(
        app, f"Remove {uninstall._short(game.title)}?", "It leaves CartShelf and its folders. The program stays installed.", "Remove it",
        lambda: _try(app, lambda: custom.remove_program(data, key), "Removed")))
