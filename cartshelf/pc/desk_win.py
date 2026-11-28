"""PC: the Windows calls of the background mode (pc/background.py). Only our own window is moved; other windows are looked at
(positions, styles, no titles) and, on the user's own double click, minimised or put back. Nothing in Windows is changed."""
from __future__ import annotations

import ctypes
from ctypes import wintypes as w
from typing import NamedTuple

P = ctypes.c_void_p
LR = ctypes.c_ssize_t
BOTTOM = 1
NOMOVE, NOSIZE, NOZORDER, NOACTIVATE, FRAME, SHOW, NOOWNER = 0x2, 0x1, 0x4, 0x10, 0x20, 0x40, 0x200
TOOL, APP, CLICKTHROUGH = 0x80, 0x40000, 0x20
TRAY_MSG = 0x8001
NOT_COUNTED = ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd")


class Monitor(NamedTuple):
    id: str              # Windows' own path for this monitor: stays when displays are renumbered
    number: int
    rect: tuple          # left, top, right, bottom
    work: tuple          # without the taskbar
    main: bool

    @property
    def name(self) -> str:
        l, t, r, b = self.rect
        return f"Display {self.number}, {r - l} x {b - t}" + (" (main)" if self.main else "")


class _POS(ctypes.Structure):
    _fields_ = [("hwnd", w.HWND), ("after", w.HWND), ("x", ctypes.c_int), ("y", ctypes.c_int), ("cx", ctypes.c_int),
                ("cy", ctypes.c_int), ("flags", w.UINT)]


class _MON(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("rect", w.RECT), ("work", w.RECT), ("flags", w.DWORD), ("device", w.WCHAR * 32)]


class _DEV(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("name", w.WCHAR * 32), ("string", w.WCHAR * 128), ("flags", w.DWORD), ("id", w.WCHAR * 128),
                ("key", w.WCHAR * 128)]


class _ICON(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("hwnd", w.HWND), ("id", w.UINT), ("flags", w.UINT), ("msg", w.UINT), ("icon", w.HICON),
                ("tip", w.WCHAR * 128), ("state", w.DWORD), ("mask", w.DWORD), ("info", w.WCHAR * 256), ("version", w.UINT),
                ("title", w.WCHAR * 64), ("iflags", w.DWORD), ("guid", ctypes.c_byte * 16), ("balloon", w.HICON)]


PROC = ctypes.WINFUNCTYPE(LR, w.HWND, w.UINT, w.WPARAM, w.LPARAM, ctypes.c_size_t, ctypes.c_size_t)


EVENT = ctypes.WINFUNCTYPE(None, P, w.DWORD, P, w.LONG, w.LONG, w.DWORD, w.DWORD)


def at_bottom(pos) -> None:
    """A change of our window's place (WINDOWPOS): its order becomes "at the bottom" before Windows does it."""
    if pos.flags & NOZORDER or pos.after != BOTTOM:
        pos.after = BOTTOM
        pos.flags = (pos.flags & ~NOZORDER) | NOOWNER


class Desk:
    def __init__(self):
        self.u = u = ctypes.WinDLL("user32", use_last_error=True)
        self.com, self.dwm, self.shell = ctypes.WinDLL("comctl32"), ctypes.WinDLL("dwmapi"), ctypes.WinDLL("shell32")
        for name in ("GetForegroundWindow", "GetWindow", "CreatePopupMenu", "LoadIconW", "LoadCursorW", "SetCursor", "MonitorFromWindow"):
            getattr(u, name).restype = P
        u.GetWindow.argtypes = [P, w.UINT]
        u.GetAncestor.restype, u.GetAncestor.argtypes = P, [P, w.UINT]
        u.GetDesktopWindow.restype = P
        u.SetWinEventHook.restype = P
        u.SetWinEventHook.argtypes = [w.DWORD, w.DWORD, P, EVENT, w.DWORD, w.DWORD, w.DWORD]
        u.UnhookWinEvent.argtypes = [P]
        for name in ("IsIconic", "IsZoomed", "IsWindowVisible", "IsWindow", "IsWindowEnabled", "SetForegroundWindow", "DestroyMenu"):
            getattr(u, name).argtypes = [P]
        u.GetWindowRect.argtypes = [P, P]
        u.GetClassNameW.argtypes = [P, w.LPWSTR, ctypes.c_int]
        u.GetWindowLongPtrW.argtypes, u.GetWindowLongPtrW.restype = [P, ctypes.c_int], LR
        u.SetWindowLongPtrW.argtypes = [P, ctypes.c_int, LR]
        u.GetClassLongPtrW.argtypes, u.GetClassLongPtrW.restype = [P, ctypes.c_int], ctypes.c_size_t
        u.SendMessageW.argtypes, u.SendMessageW.restype = [P, w.UINT, w.WPARAM, w.LPARAM], LR
        u.PostMessageW.argtypes = [P, w.UINT, w.WPARAM, w.LPARAM]
        u.FindWindowExW.argtypes, u.FindWindowExW.restype = [P, P, w.LPCWSTR, w.LPCWSTR], P
        u.SetWindowPos.argtypes = [P, P, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]
        u.ShowWindowAsync.argtypes = [P, ctypes.c_int]
        u.GetWindowThreadProcessId.argtypes = [P, P]
        u.AppendMenuW.argtypes = [P, w.UINT, ctypes.c_size_t, w.LPCWSTR]
        u.TrackPopupMenu.argtypes = [P, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, P, P]
        u.LoadIconW.argtypes = u.LoadCursorW.argtypes = [P, P]
        u.SetCursor.argtypes = [P]
        u.MonitorFromWindow.argtypes = [P, w.DWORD]
        u.GetMonitorInfoW.argtypes = [P, P]
        u.EnumDisplayDevicesW.argtypes = [w.LPCWSTR, w.DWORD, P, w.DWORD]
        self.dwm.DwmGetWindowAttribute.argtypes = [P, w.DWORD, P, w.DWORD]
        self.com.SetWindowSubclass.argtypes = [P, PROC, ctypes.c_size_t, ctypes.c_size_t]
        self.com.RemoveWindowSubclass.argtypes = [P, PROC, ctypes.c_size_t]
        self.com.DefSubclassProc.argtypes, self.com.DefSubclassProc.restype = [P, w.UINT, w.WPARAM, w.LPARAM], LR
        self.shell.Shell_NotifyIconW.argtypes = [w.DWORD, P]
        self.taskbar_made = u.RegisterWindowMessageW("TaskbarCreated")
        self.tell, self.hooked, self.icon = None, None, None
        self.arrow = lambda: False
        self._proc, self._event = PROC(self._message), EVENT(self._shown)          # kept: Windows calls them
        self.events = None

    # -- displays
    def monitors(self) -> list:
        out = []
        kind = ctypes.WINFUNCTYPE(w.BOOL, P, P, P, w.LPARAM)

        @kind
        def each(handle, _dc, _rect, _data):
            m = self._info(handle)
            if m is not None:
                out.append(m)
            return True
        self.u.EnumDisplayMonitors.argtypes = [P, P, kind, w.LPARAM]
        self.u.EnumDisplayMonitors(None, None, each, 0)
        return sorted(out, key=lambda m: m.number)

    def _info(self, handle):
        i = _MON(size=ctypes.sizeof(_MON))
        if not self.u.GetMonitorInfoW(handle, ctypes.byref(i)):
            return None
        d = _DEV(size=ctypes.sizeof(_DEV))
        ident = d.id if self.u.EnumDisplayDevicesW(i.device, 0, ctypes.byref(d), 1) else ""
        digits = "".join(c for c in i.device if c.isdigit())
        return Monitor(ident or i.device, int(digits or 0), (i.rect.left, i.rect.top, i.rect.right, i.rect.bottom),
                       (i.work.left, i.work.top, i.work.right, i.work.bottom), bool(i.flags & 1))

    def monitor_of(self, hwnd):
        return self._info(self.u.MonitorFromWindow(hwnd, 2))

    # -- our window
    def rect(self, h) -> tuple:
        r = w.RECT()
        self.u.GetWindowRect(h, ctypes.byref(r))
        return r.left, r.top, r.right, r.bottom

    def taskbars(self) -> list:
        """The taskbars' places (l, t, r, b)."""
        out = []
        for name in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            h, n = None, 0
            while n < 16:
                n += 1
                h = self.u.FindWindowExW(None, h, name, None)
                if not h:
                    break
                out.append(self.rect(h))
        return out

    def auto_hides(self) -> bool:
        """"Automatically hide the taskbar" is on (SHAppBarMessage, ABM_GETSTATE: asked, never set)."""
        data = (ctypes.c_ulonglong * 8)()                 # APPBARDATA; its size first
        ctypes.cast(data, ctypes.POINTER(ctypes.c_uint))[0] = 48
        try:
            return bool(self.shell.SHAppBarMessage(4, ctypes.byref(data)) & 1)
        except OSError:
            return False

    def foreground(self):
        return self.u.GetForegroundWindow()

    def attach(self, hwnd, tell, arrow=lambda: False) -> bool:
        """Kept behind everything from now on; not in Alt-Tab or the taskbar. `tell(kind, x, y)`: what the window hears. `arrow()`: the mouse over
        it is the normal arrow now."""
        if self.hooked is not None and self.hooked[0] == hwnd:
            return True
        self.detach()
        self.tell, self.arrow = tell, arrow
        if not self.com.SetWindowSubclass(hwnd, self._proc, 1, 0):
            return False
        ex = self.u.GetWindowLongPtrW(hwnd, -20)
        self.hooked = (hwnd, ex)
        self._tool(hwnd)
        # another program's window was shown (0x8002) or the order of the windows changed (0x8004, told for the desktop): comes through our own
        # message loop, nothing is put into other programs
        self.events = self.u.SetWinEventHook(0x8002, 0x8004, None, self._event, 0, 0, 2)
        return True

    def _shown(self, _hook, event, hwnd, obj, child, _thread, _when) -> None:
        try:
            desktop = self.u.GetDesktopWindow()
            if (event == 0x8004 and hwnd == desktop
                    or event == 0x8002 and hwnd and not obj and not child and self.u.GetAncestor(hwnd, 1) == desktop):
                self.tell("shown", 0, 0)
        except Exception:  # noqa: BLE001 - never into Windows' own code
            pass

    def _unlisten(self) -> None:
        events, self.events = self.events, None
        if events:
            self.u.UnhookWinEvent(events)

    def under(self, hwnd, area) -> list:
        """The windows that count and lie BELOW ours: there should be none."""
        out, n, h = [], 0, self.u.GetWindow(hwnd, 2)
        while h and n < 3000:
            n += 1
            if self._counts(h, area):
                out.append(h)
            h = self.u.GetWindow(h, 2)
        return out

    def _tool(self, hwnd) -> None:
        ex = self.u.GetWindowLongPtrW(hwnd, -20)
        self.u.SetWindowLongPtrW(hwnd, -20, (ex | TOOL) & ~APP)

    def sink(self, hwnd) -> None:
        """Down where it is, as it is."""
        self.u.SetWindowPos(hwnd, BOTTOM, 0, 0, 0, 0, NOMOVE | NOSIZE | NOACTIVATE)

    def place(self, hwnd, rect) -> None:
        self._tool(hwnd)
        l, t, r, b = rect
        self.u.SetWindowPos(hwnd, BOTTOM, l, t, r - l, b - t, NOACTIVATE | FRAME | SHOW)

    def detach(self) -> None:
        self.tray_off()
        self._unlisten()
        if self.hooked is not None:
            hwnd, ex = self.hooked
            self.hooked = None
            if self.u.IsWindow(hwnd):
                self.com.RemoveWindowSubclass(hwnd, self._proc, 1)
                self.u.SetWindowLongPtrW(hwnd, -20, ex)
                self.u.SetWindowPos(hwnd, None, 0, 0, 0, 0, NOMOVE | NOSIZE | NOACTIVATE | FRAME | NOZORDER)

    def show_at(self, hwnd, rect, focus=True) -> None:
        """A normal window again, its corner where `rect` has it (None = where it is)."""
        l, t, _, _ = rect or (0, 0, 0, 0)
        self.u.SetWindowPos(hwnd, None, l, t, 0, 0, NOSIZE | SHOW | (0 if rect else NOMOVE) | (0 if focus else NOACTIVATE))
        if focus:
            self.u.SetForegroundWindow(hwnd)

    def show_quiet(self, title: str, corner) -> None:
        """One of our own small windows, shown in front without taking the focus."""
        self.u.FindWindowW.restype, self.u.FindWindowW.argtypes = P, [w.LPCWSTR, w.LPCWSTR]
        h = self.u.FindWindowW(None, title)
        if h:
            self.u.SetWindowPos(h, -1, corner[0], corner[1], 0, 0, NOSIZE | NOACTIVATE | SHOW)

    def pointed(self) -> bool:
        try:
            if self.arrow():
                self.u.SetCursor(self.u.LoadCursorW(None, 32512))
                return True
        except Exception:  # noqa: BLE001 - never into Windows' own code
            pass
        return False

    def _message(self, h, msg, wp, lp, _id, _ref):
        if msg == 0x85 and self.hooked is not None:              # WM_NCPAINT: this window has nothing round it to paint
            return 0
        if msg == 0x86 and self.hooked is not None:              # WM_NCACTIVATE: else Windows paints its old caption strip over the top (owner)
            lp = -1                                              # -1: paint nothing
        if msg == 0x20 and lp & 0xffff == 1 and self.hooked is not None and self.pointed():       # WM_SETCURSOR inside the window: SDL would set its
            return 1                                             # own (a hidden) one, also when the window isn't used
        r = self.com.DefSubclassProc(h, msg, wp, lp)
        try:
            if msg == 0x82:                                      # the window is gone: nothing of ours may stay on it
                self.com.RemoveWindowSubclass(h, self._proc, 1)
                if self.hooked is not None and self.hooked[0] == h:
                    self.hooked = None
                    self._unlisten()
            elif msg == 0x46 and lp:                               # WM_WINDOWPOSCHANGING, after SDL has seen it
                at_bottom(_POS.from_address(lp))
            elif msg in (0x200, 0x201, 0x202, 0x203, 0x204):     # move, left, its release, left (double), right
                x, y = ctypes.c_short(lp & 0xffff).value, ctypes.c_short(lp >> 16 & 0xffff).value
                self.tell({0x200: "move", 0x202: "up", 0x204: "right"}.get(msg, "left"), x, y)
            elif msg == 0x2A3:                                   # the mouse has left the window (onto another one, the taskbar)
                self.tell("away", 0, 0)
            elif msg in (0x7E, 0x2E0) or msg == 0x1A and wp == 0x2F:       # displays, scale, work area
                self.tell("layout", 0, 0)
            elif msg == 0x16 and wp:                             # Windows is ending the session
                self.tell("end", 0, 0)
            elif msg == TRAY_MSG and lp & 0xffff in (0x202, 0x205):
                self.tell("tray", 0, 0)
            elif msg == self.taskbar_made:
                self.tell("taskbar", 0, 0)
        except Exception:  # noqa: BLE001 - never into Windows' own code
            pass
        return r

    # -- other windows
    def _class(self, h) -> str:
        b = ctypes.create_unicode_buffer(64)
        self.u.GetClassNameW(h, b, 64)
        return b.value

    def in_front(self, hwnd, area) -> list:
        """The windows in front of ours that count, the frontmost last."""
        out, n, h = [], 0, self.u.GetWindow(hwnd, 3)
        while h and n < 3000:
            n += 1
            if self._counts(h, area):
                out.append(h)
            h = self.u.GetWindow(h, 3)
        return out

    def frame(self, h):
        """What is drawn of a window (without its invisible borders), or None. In real pixels, as our own rects are."""
        r = w.RECT()
        if self.dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0 or r.left >= r.right or r.top >= r.bottom:
            return None
        return r.left, r.top, r.right, r.bottom

    def zoomed(self, h) -> bool:
        return bool(self.u.IsZoomed(h))

    def monitor_rect(self, h):
        m = self.monitor_of(h)
        return m.rect if m is not None else None

    def box(self, h) -> tuple:
        """Where a window is for counting. A maximised one is on its own display only, whatever its borders say (owner, 2026-11-23: 13 px of a
        maximised browser's invisible border lay on the other display)."""
        seen = self.frame(h)
        r = seen or self.rect(h)
        if seen is None or self.zoomed(h):
            m = self.monitor_rect(h)
            if m is not None:
                r = max(r[0], m[0]), max(r[1], m[1]), min(r[2], m[2]), min(r[3], m[3])
        return r

    def _counts(self, h, area) -> bool:
        u = self.u
        if not u.IsWindowVisible(h) or u.IsIconic(h):
            return False
        ex = u.GetWindowLongPtrW(h, -20)
        if ex & CLICKTHROUGH or ex & TOOL and not ex & APP:
            return False
        cloak = w.DWORD(0)
        if self.dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(cloak), 4) == 0 and cloak.value:
            return False
        r = self.box(h)
        if min(r[2], area[2]) - max(r[0], area[0]) < 2 or min(r[3], area[3]) - max(r[1], area[1]) < 2:
            return False
        return self._class(h) not in NOT_COUNTED

    def owner_pid(self, h) -> int:
        p = w.DWORD()
        self.u.GetWindowThreadProcessId(h, ctypes.byref(p))
        return p.value

    def iconic(self, h) -> bool:
        return bool(self.u.IsWindow(h) and self.u.IsIconic(h))

    def may_minimise(self, h) -> bool:
        return bool(self.u.GetWindowLongPtrW(h, -16) & 0x20000 and self.u.IsWindowEnabled(h) and not self.u.GetWindow(h, 4))

    def minimise(self, h) -> bool:
        return bool(self.u.ShowWindowAsync(h, 7))

    def put_back(self, h) -> bool:
        return bool(self.u.ShowWindowAsync(h, 4))

    def double_click(self) -> float:
        return self.u.GetDoubleClickTime() / 1000

    # -- the icon by the clock
    def tray_on(self, hwnd, tip: str) -> bool:
        icon = (self.u.SendMessageW(hwnd, 0x7F, 2, 0) or self.u.GetClassLongPtrW(hwnd, -34) or self.u.GetClassLongPtrW(hwnd, -14)
                or self.u.LoadIconW(None, P(32512)))
        d = _ICON(size=ctypes.sizeof(_ICON), hwnd=hwnd, id=1, flags=1 | 2 | 4, msg=TRAY_MSG, icon=icon, tip=tip)
        self.tray_off()
        if self.shell.Shell_NotifyIconW(0, ctypes.byref(d)):
            self.icon = d
        return self.icon is not None

    def tray_off(self) -> None:
        d, self.icon = self.icon, None
        if d is not None:
            self.shell.Shell_NotifyIconW(2, ctypes.byref(d))

    def popup(self, hwnd, rows) -> int:
        """Windows' own menu at the mouse: the chosen row's place in `rows` or -1. The first row is only a heading."""
        m = self.u.CreatePopupMenu()
        for i, words in enumerate(rows):
            self.u.AppendMenuW(m, 0x3 if i == 0 else 0, i + 1, words)
        p = w.POINT()
        self.u.GetCursorPos(ctypes.byref(p))
        self.u.SetForegroundWindow(hwnd)                        # (else a click beside it doesn't close it)
        got = self.u.TrackPopupMenu(m, 0x100 | 0x80 | 0x20, p.x, p.y, 0, hwnd, None)
        self.u.PostMessageW(hwnd, 0, 0, 0)
        self.u.DestroyMenu(m)
        return got - 1


CAPTION = 0x00CA0000           # SDL's ordinary window: title bar, system menu, minimise; not resizable


def work_of(where=None):
    """(the work area of the display at `where` (x, y, w, h; None = the main one), what an ordinary window's frame takes there), both l, t, r, b in
    real pixels; None = not known."""
    u = ctypes.WinDLL("user32")
    it = next((m for m in Desk().monitors() if (m.main if where is None else m.rect[:2] == tuple(where[:2]))), None)
    if it is None:
        return None
    u.AdjustWindowRectExForDpi.argtypes = [P, w.DWORD, w.BOOL, w.DWORD, w.UINT]
    u.GetDpiForSystem.restype = w.UINT
    dpi, r = 0, w.RECT(0, 0, 0, 0)
    try:
        shcore, x, y = ctypes.WinDLL("shcore"), w.UINT(), w.UINT()
        u.MonitorFromPoint.restype, u.MonitorFromPoint.argtypes = P, [w.POINT, w.DWORD]
        shcore.GetDpiForMonitor.argtypes = [P, ctypes.c_int, P, P]
        here = u.MonitorFromPoint(w.POINT(it.rect[0] + 1, it.rect[1] + 1), 2)
        if shcore.GetDpiForMonitor(here, 0, ctypes.byref(x), ctypes.byref(y)) == 0:
            dpi = x.value
    except (OSError, AttributeError):
        pass
    if not u.AdjustWindowRectExForDpi(ctypes.byref(r), CAPTION, False, 0, dpi or u.GetDpiForSystem() or 96):
        return None
    return it.work, (-r.left, -r.top, r.right, r.bottom)
