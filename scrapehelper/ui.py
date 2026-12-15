"""The helper's window: a five-step guide (owner-approved 2026-11-22; look A "Shelf", dark).

  1 What you want     pictures / video previews, which shelves, video size + loop length
  2 Accounts & place  the SD card or this PC's CartShelf; the user's own keys / log-ins
  3 Space check       per shelf and in total AFTER trimming, + time, vs the free space
  4 Download          one at a time, below-normal priority, waits while CartShelf.exe runs;
                      stoppable, and a new run skips what's there (resumable)
  5 Done              what to do next; Ports not found -> double-click to search by another name

tkinter (built into Python, so the frozen .exe needs nothing more). Logic lives in plan.py,
jobs.py and formatter.py; this file only shows it.
"""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from cartshelf.scraper import Accounts

from . import VERSION, boxart, cards, covers, devkeys, formatter, jobs, plan, problems, sgdb, shapeart, store, tidy, trailers, ui_extra, ui_games, ui_saves

log = logging.getLogger(__name__)

LOOKS = {
    # name: background, panel, text, dim text, accent, button, button text, line
    "shelf": dict(bg="#18181e", panel="#1e202a", fg="#f0ece2", dim="#9698a0", accent="#f0ba50",
                  button="#f0ece2", button_fg="#18181e", line="#3c3e48", field="#2a2c36"),
    "light": dict(bg="#f3f3f5", panel="#ffffff", fg="#202024", dim="#6a6a72", accent="#5a82c8",
                  button="#5a82c8", button_fg="#ffffff", line="#d8d8de", field="#ffffff"),
    "cream": dict(bg="#f0ece2", panel="#faf8f2", fg="#18181e", dim="#6e7078", accent="#e06250",
                  button="#18181e", button_fg="#f0ece2", line="#d8d2c4", field="#ffffff"),
}
LOOK_NAMES = {"shelf": "Shelf (dark)", "light": "Light", "cream": "Cream"}
FONT = "Segoe UI"
RED, GREEN = "#e06250", "#5aaa8c"
STEPS = ("What you want", "Accounts & place", "Space check", "Download", "Done")


def _logo_image(bg: str):
    """CartShelf's own code-drawn logo (cartshelf/logo.py) as a Tk picture."""
    try:
        import io
        import base64
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        from . import carts
        carts.init()
        import pygame
        from cartshelf import logo
        pic = logo.draw(0.26)
        back = pygame.Surface(pic.get_size())
        back.fill(tuple(int(bg[i:i + 2], 16) for i in (1, 3, 5)))
        back.blit(pic, (0, 0))
        buf = io.BytesIO()
        pygame.image.save(back, buf, "logo.png")
        return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
    except Exception:
        return None


ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)      # app_icon.SIZES (a test keeps them the same)
APP_ID = "CartShelf.ScrapeHelper"


def _icon(n: int):
    """The helper's own icon (walnut with the gold down-arrow, cartshelf/app_icon.py: the same drawing
    as the .exe's .ico) at n x n, as a Tk picture."""
    import base64
    import io
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    from . import carts
    carts.init()
    import pygame
    from cartshelf import app_icon
    buf = io.BytesIO()
    pygame.image.save(app_icon.draw(n, helper=True), buf, "icon.png")
    return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))


def window_icon(root) -> bool:
    """Owner, 2026-11-23: the helper's own icon on the window and the taskbar, not Tk's feather.
    Never fails (False = Tk's own icon stays)."""
    try:
        images = [_icon(n) for n in ICON_SIZES]
        root.iconphoto(True, *images)
        root._cartshelf_icons = images          # Tk drops pictures Python no longer holds
        return True
    except Exception:
        return False


def app_id() -> bool:
    """Its own taskbar entry (and so its own icon) when run from Python instead of the .exe."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        return ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID) == 0
    except Exception:
        return False


def work_area(root) -> tuple:
    """(x, y, width, height) of the main screen without the taskbar, then what the window's frame adds:
    (sides, title bar and bottom)."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            r, m = wintypes.RECT(), ctypes.windll.user32.GetSystemMetrics
            if ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0):     # SPI_GETWORKAREA
                side = m(32) + m(92)                        # size frame + padded border
                return r.left, r.top, r.right - r.left, r.bottom - r.top, 2 * side, m(4) + 2 * side
        except Exception:
            pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight() - 80, 0, 0


class _Scroll:
    """A column of a fixed width that scrolls only when it doesn't fit: otherwise no scroll bar at all."""

    def __init__(self, page, width, bg):
        self.canvas = tk.Canvas(page, width=width, height=1, bg=bg, highlightthickness=0, bd=0)
        self.canvas.pack(side="left", fill="y", pady=(0, 10))
        self.bar = ttk.Scrollbar(page, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.inner = ttk.Frame(self.canvas, style="Bg.TFrame")
        self.canvas.create_window(0, 0, window=self.inner, anchor="nw", width=width)
        self.canvas.bind("<Configure>", self.fit)
        self.inner.bind("<Configure>", self.fit)

    def _tall(self):
        return self.inner.winfo_reqheight() - 10        # the last panel's own gap below: the canvas has one

    @property
    def needed(self) -> bool:
        return self._tall() > self.canvas.winfo_height()

    def fit(self, event=None):
        self.canvas.configure(scrollregion=(0, 0, 1, self._tall()))
        if self.needed:
            if not self.bar.winfo_manager():
                self.bar.pack(side="left", fill="y", pady=(0, 10), after=self.canvas)
        else:
            self.bar.pack_forget()
            self.canvas.yview_moveto(0)

    def watch(self, widget=None):
        """The wheel scrolls anywhere over the column, and Tab brings an option into view."""
        widget = widget or self.inner
        if widget.winfo_class() != "TCombobox":         # its own wheel picks a value
            widget.bind("<MouseWheel>", self.wheel)
        widget.bind("<FocusIn>", self.reveal, add="+")
        for c in widget.winfo_children():
            self.watch(c)

    def wheel(self, event):
        if self.needed:
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def reveal(self, event):
        w = event.widget
        if not self.needed or not hasattr(w, "winfo_rooty"):
            return
        top = w.winfo_rooty() - self.inner.winfo_rooty()
        seen, high = self.canvas.canvasy(0), self.canvas.winfo_height()
        total = self._tall()
        if top < seen:
            self.canvas.yview_moveto(max(0, top - 10) / total)
        elif top + w.winfo_height() > seen + high:
            self.canvas.yview_moveto((top + w.winfo_height() + 10 - high) / total)


class Window:
    def __init__(self, root: tk.Tk, settings: store.Settings | None = None, look: str | None = None):
        self.root = root
        self.settings = settings or store.Settings()
        self.look = look or self.settings["look"]
        if self.look not in LOOKS:
            self.look = "shelf"
        self.c = LOOKS[self.look]
        self.cards: list = []
        self.runner = None
        self.job = None
        self.jobs_done: list = []
        self.rows: list = []
        self.totals = None
        self.free = 0
        self.counting = False
        self._timer = None          # the next _tick
        self._inbox: list = []      # worker threads leave UI updates here; _tick runs them
        self.step = 0
        self.guide_on = False
        self.extra = None           # "choose" | "send": a page opened from step 5
        self.run_sids: list = []    # the shelves of the last run (Choose covers lists their games)
        root.title("CartShelf Helper")
        root.configure(bg=self.c["bg"])
        self.k = max(1.0, root.winfo_fpixels("1i") / 96)       # Windows display scaling
        self._style()
        self._build()
        self._open_size()
        self.refresh_cards()
        self.direct = self._returning()          # owner's click rule (2026-11-28): straight to "Ready to download"
        self.show(2 if self.direct else 0)
        self.title_bar = dark_title_bar(root, self.c["bg"], dark=self.look == "shelf")
        self.icon = window_icon(root)
        root.bind("<Destroy>", self._closed, add="+")
        self._tick()

    def _closed(self, event):
        """The window is going: its timer goes too (Tk would call it with nothing left to call)."""
        if event.widget is self.root and self._timer:
            self.root.after_cancel(self._timer)
            self._timer = None
        if event.widget is self.root and getattr(self, "ff_after", None):
            self.root.after_cancel(self.ff_after)      # the FFmpeg progress too (the download itself is a daemon thread)
            self.ff_after = None

    def px(self, n):
        return int(n * self.k)

    def _open_size(self):
        """As tall as step 1 needs (spacing doesn't shrink with the text at 100 % scaling), never bigger
        than the screen's work area: step 1 scrolls on a screen that small."""
        self.root.update_idletasks()
        need = 10 + self.what.inner.winfo_reqheight()          # 10 = the body's own top edge
        need += sum(w.winfo_reqheight() for w in self.root.winfo_children()
                    if w is not self.body and w.winfo_manager() == "pack")
        x, y, aw, ah, edge, bar = work_area(self.root)
        most_w, most_h = aw - edge, ah - bar
        w, h = min(self.px(1080), most_w), min(max(self.px(740), need), most_h)
        self.root.minsize(min(self.px(1000), most_w), min(self.px(724), most_h))
        # always centred: Windows places each new window lower than the last, Back / Next ended below the screen
        self.root.geometry(f"{w}x{h}+{x + (aw - edge - w) // 2}+{y + (ah - bar - h) // 2}")

    # -- look -------------------------------------------------------------------------------
    def _style(self):
        c = self.c
        st = ttk.Style(self.root)
        st.theme_use("clam")
        st.configure(".", background=c["panel"], foreground=c["fg"], font=(FONT, 10),
                     bordercolor=c["line"], lightcolor=c["panel"], darkcolor=c["panel"],
                     troughcolor=c["field"], fieldbackground=c["field"], insertcolor=c["fg"])
        st.configure("Bg.TFrame", background=c["bg"])
        st.configure("Card.TFrame", background=c["panel"], relief="flat")
        st.configure("TLabel", background=c["panel"], foreground=c["fg"])
        st.configure("Bg.TLabel", background=c["bg"])
        st.configure("Title.TLabel", background=c["bg"], font=(FONT, 17, "bold"))
        st.configure("Sub.TLabel", background=c["bg"], foreground=c["dim"])
        st.configure("Page.TLabel", background=c["bg"], font=(FONT, 15, "bold"))
        st.configure("Head.TLabel", font=(FONT, 11, "bold"), foreground=c["accent"])
        st.configure("Dim.TLabel", foreground=c["dim"], font=(FONT, 9))
        st.configure("Big.TLabel", font=(FONT, 14, "bold"))
        st.configure("Warn.TLabel", foreground=RED, font=(FONT, 10, "bold"))
        st.configure("Ok.TLabel", foreground=GREEN, font=(FONT, 10, "bold"))
        st.configure("Why.TLabel", background=c["bg"], foreground=c["accent"], font=(FONT, 11, "bold"))
        st.configure("Link.TLabel", foreground=c["accent"], font=(FONT, 9, "underline"))
        for name, bg, fg in (("On", c["accent"], c["button_fg"]), ("Done", c["line"], c["fg"]),
                             ("Off", c["panel"], c["dim"])):
            st.configure(f"Step{name}.TLabel", background=bg, foreground=fg, padding=(14, 6),
                         font=(FONT, 10, "bold" if name == "On" else "normal"))
        st.configure("TButton", background=c["field"], foreground=c["fg"], borderwidth=1,
                     focusthickness=0, padding=(10, 4))
        st.map("TButton", background=[("active", c["line"]), ("disabled", c["panel"])],
               foreground=[("disabled", c["dim"])])
        st.configure("Go.TButton", background=c["button"], foreground=c["button_fg"],
                     font=(FONT, 11, "bold"), padding=(18, 7), borderwidth=0)
        st.map("Go.TButton", background=[("active", c["accent"]), ("disabled", c["line"])],
               foreground=[("disabled", c["dim"])])
        self._indicators(st)
        st.configure("TEntry", fieldbackground=c["field"], foreground=c["fg"], padding=4)
        st.configure("TCombobox", fieldbackground=c["field"], foreground=c["fg"],
                     background=c["field"], arrowcolor=c["fg"], padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", c["field"])],
               foreground=[("readonly", c["fg"])], selectbackground=[("readonly", c["field"])],
               selectforeground=[("readonly", c["fg"])])
        self.root.option_add("*TCombobox*Listbox.background", c["field"])
        self.root.option_add("*TCombobox*Listbox.foreground", c["fg"])
        st.configure("Horizontal.TProgressbar", background=c["accent"], troughcolor=c["field"],
                     bordercolor=c["line"], thickness=12)
        st.configure("Treeview", background=c["field"], fieldbackground=c["field"],
                     foreground=c["fg"], rowheight=self.px(24), borderwidth=0)
        st.configure("Treeview.Heading", background=c["panel"], foreground=c["dim"],
                     font=(FONT, 9, "bold"), relief="flat")
        st.map("Treeview", background=[("selected", c["line"])], foreground=[("selected", c["fg"])])

    INDICATOR = 22        # px at 100 % scaling (owner, 2026-11-22: "about 2x", clear on / off)

    def _indicators(self, st):
        """Big, clear check boxes and radio buttons (clam's are tiny): drawn once as pictures at this
        screen's scale; on = a filled amber box / dot with a dark tick, off = an obvious outline,
        disabled = dimmed. The row lights up while it has keyboard focus."""
        c = self.c
        size, gap = self.px(self.INDICATOR), self.px(10)
        imgs = self._indicator_imgs = {}
        for kind in ("check", "radio"):
            for state in ("off", "on", "off_dis", "on_dis"):
                imgs[kind, state] = _indicator(kind, state, size, gap, c)
        for kind, widget in (("check", "Checkbutton"), ("radio", "Radiobutton")):
            name = f"Big.{widget}.indicator"
            if name not in st.element_names():
                st.element_create(name, "image", imgs[kind, "off"],
                                  ("disabled", "selected", imgs[kind, "on_dis"]),
                                  ("disabled", imgs[kind, "off_dis"]),
                                  ("selected", imgs[kind, "on"]), sticky="w")
            st.layout(f"T{widget}", [(f"{widget}.padding", {"sticky": "nswe", "children": [
                (name, {"side": "left", "sticky": ""}),
                (f"{widget}.label", {"side": "left", "sticky": "w"})]})])
            st.configure(f"T{widget}", background=c["panel"], foreground=c["fg"], padding=(4, 3),
                         font=(FONT, 11))
            st.map(f"T{widget}", background=[("focus", c["field"]), ("active", c["panel"])],
                   foreground=[("disabled", c["dim"])])

    def _panel(self, parent, title=None, **pack):
        f = ttk.Frame(parent, style="Card.TFrame", padding=(16, 10, 16, 12))
        f.pack(**({"fill": "x", "pady": (0, 10)} | pack))
        if title:
            ttk.Label(f, text=title, style="Head.TLabel").pack(anchor="w", pady=(0, 6))
        return f

    def _link(self, parent, text, url, command=None):
        lab = ttk.Label(parent, text=text, style="Link.TLabel", cursor="hand2")
        lab.bind("<Button-1>", lambda e: command() if command else webbrowser.open(url))
        return lab

    def _check(self, parent, text, var, note="", command=None):
        box = ttk.Checkbutton(parent, text=text, variable=var, command=command or self._changed)
        box.pack(anchor="w", fill="x")
        if note:                    # the note under it toggles it too: the whole row is clickable
            lab = ttk.Label(parent, text=note, style="Dim.TLabel", cursor="hand2", justify="left",
                            wraplength=self.px(330))     # the left column is 400 wide, boxes and edges off
            lab.pack(anchor="w", padx=(self.px(self.INDICATOR + 14), 0), pady=(0, 4))
            lab.bind("<Button-1>", lambda e: box.invoke())
        return box

    # -- frame ------------------------------------------------------------------------------
    def _build(self):
        top = ttk.Frame(self.root, style="Bg.TFrame", padding=(20, 14, 20, 4))
        top.pack(fill="x")
        self._logo = _logo_image(self.c["bg"])
        if self._logo:
            ttk.Label(top, image=self._logo, style="Bg.TLabel").pack(side="left", padx=(0, 12))
        words = ttk.Frame(top, style="Bg.TFrame")
        words.pack(side="left")
        ttk.Label(words, text="CartShelf Helper", style="Title.TLabel").pack(anchor="w")
        ttk.Label(words, text="Art, saves and achievements for CartShelf",
                  style="Sub.TLabel").pack(anchor="w")
        ttk.Label(top, text=f"v{VERSION}", style="Sub.TLabel").pack(side="right", anchor="n")

        # the tab strip (owner 2026-12-01, Helper mock-up 1 v2 option A): Art = the steps below, unchanged
        self.tabs_f = ttk.Frame(self.root, style="Bg.TFrame", padding=(20, 8, 20, 2))
        self.tabs_f.pack(fill="x")
        self.tab = "art"
        self.tab_labels = {}
        st, c = ttk.Style(self.root), self.c
        st.configure("TabOn.TLabel", background=c["accent"], foreground=c["button_fg"], padding=(18, 8),
                     font=(FONT, 11, "bold"))
        st.configure("TabOff.TLabel", background=c["panel"], foreground=c["fg"], padding=(18, 8), font=(FONT, 11))
        for name, text in (("art", "Art"), ("saves", "Saves & achievements"), ("games", "Games")):
            lab = ttk.Label(self.tabs_f, text=text, style="TabOff.TLabel", cursor="hand2", takefocus=True)
            lab.pack(side="left", padx=(0, 10))
            lab.bind("<Button-1>", lambda e, n=name: self.show_tab(n))
            lab.bind("<Return>", lambda e, n=name: self.show_tab(n))
            self.tab_labels[name] = lab

        bar = self.steps_f = ttk.Frame(self.root, style="Bg.TFrame", padding=(20, 6, 20, 4))
        bar.pack(fill="x")
        self.pills = []
        for i, name in enumerate(STEPS):
            lab = ttk.Label(bar, text=f"{i + 1}  {name}", style="StepOff.TLabel")
            lab.pack(side="left", padx=(0, 10))
            self.pills.append(lab)

        head = self.head_f = ttk.Frame(self.root, style="Bg.TFrame", padding=(20, 8, 20, 0))
        head.pack(fill="x")
        self.page_title = ttk.Label(head, text="", style="Page.TLabel")
        self.page_title.pack(anchor="w")
        self.page_sub = ttk.Label(head, text="", style="Sub.TLabel")
        self.page_sub.pack(anchor="w")

        foot = self.foot_f = ttk.Frame(self.root, style="Bg.TFrame", padding=(20, 6, 20, 14))
        foot.pack(side="bottom", fill="x")
        self.back = ttk.Button(foot, text="‹  Back", command=lambda: self.show(self.step - 1))
        self.back.pack(side="left")
        self.next = ttk.Button(foot, text="Next  ›", style="Go.TButton", command=self.forward)
        self.next.pack(side="right")
        self.foot_note = ttk.Label(foot, text="", style="Why.TLabel")
        self.foot_note.pack(side="right", padx=12)

        self.body = ttk.Frame(self.root, style="Bg.TFrame", padding=(20, 10, 20, 0))
        self.body.pack(fill="both", expand=True)
        self.send_buttons = []                    # (button, reason) for Send to your phone: greyed without a place
        self.ff_parts, self.ff_fetch, self.ff_after = [], None, None   # the FFmpeg line(s), its download, its timer
        self.pages = [self._page_what(), self._page_place(), self._page_space(),
                      self._page_download(), self._page_done()]
        self.guide = self._page_guide()
        self.choose_page = ui_extra.ChoosePage(self)
        self.send_page = ui_extra.SendPage(self)
        self._send_ready()
        self._own_clip_shelves()
        self.tidy_page = ui_extra.TidyPage(self)
        self.saves_page = ui_saves.SavesPage(self)
        self.games_page = ui_games.GamesPage(self)      # owner's pick B (2026-12-02): copy games PC <-> SD, two columns
        self._tab_look()

    def _new_page(self):
        return ttk.Frame(self.body, style="Bg.TFrame")

    # -- 1 what ---------------------------------------------------------------------------------
    def _page_what(self):
        page = self._new_page()
        s = self.settings
        self.v = {k: tk.BooleanVar(value=bool(s[k])) for k in
                  ("art", "videos", "covers", "shapes", "tidy", "replace", "sound", "keep_originals")}
        self.v_quality = tk.StringVar(value=s["quality"] if s["quality"] in formatter.PROFILES else "small")
        self.v_length = tk.StringVar(value=f"{s['length']} s")
        groups = set(s["groups"] or plan.GROUPS)
        self.v_groups = {g: tk.BooleanVar(value=g in groups) for g in plan.GROUPS}

        self.what = _Scroll(page, self.px(400), self.c["bg"])
        left = self.what.inner
        right = ttk.Frame(page, style="Bg.TFrame")
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))

        f = self._panel(left, "Get")
        self._check(f, "Cart pictures", self.v["art"], "covers, labels, cart photos")
        self._check(f, "Video previews", self.v["videos"], "trimmed to a short loop that skips the logos")
        self._check(f, "Art for every label shape", self.v["shapes"],
                    "a wide or tall picture only where a crop would cut too much (the logo is never cut)")
        self._check(f, "Animated covers when there's no video", self.v["covers"],
                    "moving covers from SteamGridDB; your own clips win")
        self._check(f, "Fit what's already there", self.v["tidy"],
                    "makes your Skraper / own pictures and videos the right size")
        self._check(f, "Replace pictures I already have", self.v["replace"])

        f = self._panel(left, "Video size")
        for p in (formatter.SMALL, formatter.PC):
            rb = ttk.Radiobutton(f, text=p.label, value=p.name, variable=self.v_quality, command=self._changed)
            rb.pack(anchor="w", fill="x")
            lab = ttk.Label(f, text=f"{p.box[0]} px wide at most, {p.fps} fps", style="Dim.TLabel", cursor="hand2")
            lab.pack(anchor="w", padx=(self.px(self.INDICATOR + 14), 0), pady=(0, 4))
            lab.bind("<Button-1>", lambda e, rb=rb: rb.invoke())
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=(4, 2))
        ttk.Label(row, text="Loop length").pack(side="left")
        box = ttk.Combobox(row, textvariable=self.v_length, state="readonly", width=6,
                           values=[f"{n} s" for n in formatter.LENGTHS])
        box.pack(side="left", padx=8)
        box.bind("<<ComboboxSelected>>", lambda e: self._changed())
        self.size_note = ttk.Label(row, text="", style="Dim.TLabel")
        self.size_note.pack(side="left")
        self._check(f, "Keep sound", self.v["sound"], "CartShelf plays previews silent")
        self._check(f, "Keep the original videos too", self.v["keep_originals"])

        f = self._panel(right, "Shelves", fill="both", expand=True)
        self.notices = [self._notice(right, f, 500)]
        for g, text in plan.GROUPS.items():
            self._check(f, text, self.v_groups[g])
        ttk.Label(f, text="Steam: CartShelf on this PC plays each game's trailer straight from Steam.",
                  style="Dim.TLabel").pack(anchor="w", pady=(10, 0))
        ttk.Label(f, text="Ports get carts made from SteamGridDB covers, and animated covers where there are "
                  "some.",
                  style="Dim.TLabel", wraplength=self.px(520), justify="left").pack(anchor="w", pady=(6, 0))
        ttk.Label(f, text="Your own clips: put a video named like the game's ROM file in its shelf's folder.",
                  wraplength=self.px(520), justify="left").pack(anchor="w", pady=(12, 4))
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x")
        self.own_shelf = tk.StringVar()
        self.own_box = ttk.Combobox(row, textvariable=self.own_shelf, state="readonly", width=30)
        self.own_box.pack(side="left")
        self.own_open = ttk.Button(row, text="Open its folder", command=self.open_own_clips)
        self.own_open.pack(side="left", padx=(6, 0))
        self._link(row, "How to make or record one", "", command=self.show_guide).pack(side="left", padx=(12, 0))
        self.own_ids = []
        self.what.watch()
        self._changed()
        return page

    # -- the "Use your own clips" guide (owner, 2026-11-23) ----------------------------------------
    GUIDE = ("Use your own clips", "For every ROM shelf and Ports. Works without any account.")

    def _page_guide(self):
        page = self._new_page()
        self.guide_col = _Scroll(page, self.px(400), self.c["bg"])
        left = self.guide_col.inner
        right = ttk.Frame(page, style="Bg.TFrame")
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))

        def say(f, text, dim=False, wrap=360):
            ttk.Label(f, text=text, style="Dim.TLabel" if dim else "TLabel", wraplength=self.px(wrap),
                      justify="left").pack(anchor="w", pady=(0, 6))

        f = self._panel(left, "Add a clip")
        say(f, "1.  Open the shelf's folder (list on the right).")
        say(f, "2.  Copy the clip in and name it exactly like the game's ROM file:")
        say(f, "      ROM:  Super Game (USA).gba\n      Clip:  Super Game (USA).mp4")
        say(f, "3.  In CartShelf: START › Rescan games. The clip plays after you rest on the game for a second.")
        say(f, "Any short video you are allowed to use is fine: MP4, MKV, WebM or AVI. Several discs: name it "
               "like the .m3u file.", True)
        f = self._panel(left, "Let the helper fit it")
        say(f, "On step 1 choose Video previews and Fit what's already there. The helper cuts each clip to a "
               "short, silent loop.")
        say(f, "Fit replaces the clip in the folder. Keep your own copy, or choose Keep the original videos too.", True)
        f = self._panel(left, "Send to your phone")
        say(f, "Art and fitted clips for CartShelf on Android: by cable or card, checked.", True)
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x")
        b = ttk.Button(row, text="Send to your phone...", command=self.show_send)
        b.pack(side="left")
        why = ttk.Label(row, text="", style="Why.TLabel", background=self.c["panel"])
        why.pack(side="left", padx=(10, 0))
        self.send_buttons.append((b, why))
        self.guide_col.watch()

        f = self._panel(right, "No clips yet? Record one in RetroArch on your PC")
        for text in ("1.  Start the game and open RetroArch's Quick Menu.",
                     "2.  Choose Start Recording, then go back to the game.",
                     "3.  Play for about 20 seconds.",
                     "4.  Open the Quick Menu again and choose Stop Recording.",
                     "5.  Copy the video out of RetroArch's recordings folder and rename it."):
            say(f, text, wrap=470)
        say(f, "RetroArch adds the date to the name, so it always needs renaming. No Start Recording? Any other "
               "screen recorder is fine.", True, 470)
        f = self._panel(right, "Shelf folders", fill="both", expand=True)
        say(f, "Not supported: Steam (it plays its own trailers) and Minecraft. Not yet: Epic and your own "
               "programs.", True, 470)
        self.clip_open = ttk.Button(f, text="Open this folder", command=self.open_clips)
        self.clip_open.pack(side="bottom", anchor="e", pady=(6, 0))
        self.clip_list = ttk.Treeview(f, columns=("shelf", "folder"), show="headings", height=2, selectmode="browse")
        for col, text, w in (("shelf", "Shelf", 220), ("folder", "Folder", 200)):
            self.clip_list.heading(col, text=text, anchor="w")
            self.clip_list.column(col, width=self.px(w), anchor="w")
        sb = ttk.Scrollbar(f, orient="vertical", command=self.clip_list.yview)
        self.clip_list.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.clip_list.pack(fill="both", expand=True)
        self.clip_list.bind("<<TreeviewSelect>>", lambda e: self._clip_button())
        self.clip_list.bind("<Double-1>", lambda e: self.open_clips())
        return page

    def show_guide(self):
        place = self.place()
        self.clip_list.delete(*self.clip_list.get_children())
        from cartshelf import systems
        for s in (cards.systems_for(place) if place else systems.SYSTEMS):
            self.clip_list.insert("", "end", iid=s.id, values=(s.name, f"videos\\{s.id}"))
        for page in self.pages:
            page.pack_forget()
        self.guide.pack(fill="both", expand=True)
        self.guide_on = True
        self.page_title.configure(text=self.GUIDE[0])
        self.page_sub.configure(text=self.GUIDE[1])
        self._clip_button()
        self._buttons()

    def _open_extra(self, name, page, title):
        for p in (*self.pages, self.guide, self.choose_page.page, self.send_page.page, self.tidy_page.page):
            p.pack_forget()
        page.pack(fill="both", expand=True)
        self.guide_on, self.extra = False, name
        self.page_title.configure(text=title[0])
        self.page_sub.configure(text=title[1])
        self._buttons()

    def show_choose(self):
        if self.place() is None or (self.runner is not None and self.runner.is_alive()):
            return
        self._open_extra("choose", self.choose_page.page, ui_extra.ChoosePage.TITLE)
        self.choose_page.show()

    def show_send(self):
        if self.place() is None:              # the button is greyed then, with the reason beside it
            return
        self._open_extra("send", self.send_page.page, ui_extra.SendPage.TITLE)
        self.send_page.show()

    def _own_clip_shelves(self):
        """Step 1's own-clips row: the place's shelves, opened in one click (owner's click rule, 2026-11-28)."""
        if not hasattr(self, "own_box"):
            return
        place = self.place()
        from cartshelf import systems
        self.own_ids = [s.id for s in (cards.systems_for(place) if place else systems.SYSTEMS)]
        names = {s.id: s.name for s in (cards.systems_for(place) if place else systems.SYSTEMS)}
        self.own_box.configure(values=[names[i] for i in self.own_ids])
        if self.own_shelf.get() not in names.values() and self.own_ids:
            self.own_box.current(0)
        self.own_open.configure(state="normal" if place else "disabled")

    def open_own_clips(self):
        values = list(self.own_box.cget("values"))
        if self.own_shelf.get() in values:
            self._open_videos(self.own_ids[values.index(self.own_shelf.get())])

    def _send_ready(self):
        """Send to your phone needs a place: without one its buttons are greyed and say why (no message box)."""
        ok = self.place() is not None
        for b, why in getattr(self, "send_buttons", []):
            b.configure(state="normal" if ok else "disabled")
            why.configure(text="" if ok else "Pick where your files are on step 2 first")

    def _clip_button(self):
        ready = bool(self.place() and self.clip_list.selection())
        self.clip_open.configure(state="normal" if ready else "disabled")

    def open_clips(self):
        if self.clip_list.selection():
            self._open_videos(self.clip_list.selection()[0])

    def want(self) -> plan.Want:
        settings = formatter.VideoSettings(
            profile=formatter.PROFILES[self.v_quality.get()],
            seconds=int(self.v_length.get().split()[0]),
            sound=self.v["sound"].get(), keep_originals=self.v["keep_originals"].get())
        return plan.Want(art=self.v["art"].get(), videos=self.v["videos"].get(), tidy=self.v["tidy"].get(),
                         covers=self.v["covers"].get(), shapes=self.v["shapes"].get(),
                         replace=self.v["replace"].get(),
                         groups={g for g, v in self.v_groups.items() if v.get()}, settings=settings)

    def _notice(self, parent, above, wrap):
        """The FFmpeg line (owner, 2026-11-23; 2026-11-28: not bundled, fetched on first need, inline: Get it / Not now),
        shown above `above` while a chosen option needs it and there is none."""
        box = tk.Frame(parent, bg=RED)
        f = ttk.Frame(box, style="Card.TFrame", padding=(12, 8, 12, 10))
        f.pack(fill="both", expand=True, padx=(self.px(4), 0))
        head = ttk.Label(f, text=problems.NO_FFMPEG, style="Warn.TLabel")
        head.pack(anchor="w")
        text = ttk.Label(f, text="", font=(FONT, 9), wraplength=self.px(wrap), justify="left")
        text.pack(anchor="w", pady=(2, 0))
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=(6, 0))
        get = ttk.Button(row, text="Get it", style="Go.TButton", command=self.get_ffmpeg)
        get.pack(side="left")
        later = ttk.Button(row, text="Not now", command=self.ffmpeg_not_now)
        later.pack(side="left", padx=(8, 0))
        bar = ttk.Progressbar(row, mode="determinate", length=self.px(220))
        said = ttk.Label(row, text="", font=(FONT, 9))
        said.pack(side="left", padx=(10, 0))
        self.ff_parts.append({"box": box, "head": head, "get": get, "later": later, "bar": bar, "said": said})
        return box, text, above

    def _show_notices(self):
        from cartshelf import ffmpeg_get
        self.no_ffmpeg = problems.needs_ffmpeg(self.want()) and not formatter.find_ffmpeg()
        fetching = self.ff_fetch is not None and self.ff_fetch.is_alive()
        quiet = ffmpeg_get.choice() == "not now" and not fetching
        for (box, text, above), parts in zip(self.notices, self.ff_parts):
            if self.no_ffmpeg or fetching:
                text.configure(text=problems.ffmpeg_quiet() if quiet else ffmpeg_get.ASK + " " + problems.ffmpeg_help())
                box.configure(bg=self.c["line"] if quiet else RED)
                (parts["head"].pack_forget if quiet else lambda: parts["head"].pack(anchor="w", before=text))()
                (parts["later"].pack_forget if quiet or fetching else
                 lambda: parts["later"].pack(side="left", padx=(8, 0), after=parts["get"]))()
                parts["get"].configure(state="disabled" if fetching else "normal")
                (parts["bar"].pack(side="left", padx=(10, 0), before=parts["said"]) if fetching else parts["bar"].pack_forget())
                box.pack(side="top", fill="x", pady=(0, 10), before=above)
            else:
                box.pack_forget()

    def get_ffmpeg(self):
        """The user's Yes: FFmpeg-Builds' pinned file, checked, into CartShelf PC's data folder (cartshelf/ffmpeg_get.py)."""
        from cartshelf import ffmpeg_get
        if self.ff_fetch is not None and self.ff_fetch.is_alive():
            return
        ffmpeg_get.set_choice("yes")
        self.ff_fetch = ffmpeg_get.Fetch()
        self.ff_fetch.start()
        self._show_notices()
        self._ffmpeg_progress()

    def ffmpeg_not_now(self):
        from cartshelf import ffmpeg_get
        ffmpeg_get.set_choice("not now")          # remembered: no videos, nothing else changes; "Get it" stays there
        self._show_notices()

    def _ffmpeg_progress(self):
        f = self.ff_fetch
        if f is None:
            return
        words = {"downloading": f"{f.done / 1e6:.0f} of {f.total / 1e6:.0f} MB", "checking": "Checking it...",
                 "unpacking": "Unpacking..."}.get(f.state, f.message)
        for parts in self.ff_parts:
            parts["bar"].configure(maximum=max(1, f.total), value=f.done)
            parts["said"].configure(text=words)
        if self.ff_after:
            self.root.after_cancel(self.ff_after)      # one timer at a time
        self.ff_after = None
        if f.is_alive():
            self.ff_after = self.root.after(200, self._ffmpeg_progress)
            return
        self._show_notices()                      # done: the line goes; failed: Get it again, with the sentence
        for parts in self.ff_parts:
            parts["said"].configure(text=f.message)
        self.rows = []                            # the estimate changes with trimmed videos
        self._buttons()

    def _changed(self):
        w = self.want()
        self._show_notices()
        self.size_note.configure(text=f"≈ {w.settings.mb:.1f} MB a video")
        self.rows = []          # the space check counts again
        if getattr(self, "step", None) == 2 and not (self.guide_on or self.extra):
            self._recount()                 # the choices strip on the download page: the estimate follows
        self._buttons()

    def _recount(self):
        if self.counting:
            self.again = True               # counted again when this count is done (it used the old choices)
        else:
            self._count()

    # -- 2 place + accounts ---------------------------------------------------------------------
    def _page_place(self):
        page = self._new_page()
        left = ttk.Frame(page, style="Bg.TFrame", width=self.px(470))
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        right = ttk.Frame(page, style="Bg.TFrame")
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))

        f = self._panel(left, "Where should the files go?")
        self.v_place = tk.StringVar(value=self.settings["place"] or "card")
        ttk.Radiobutton(f, text="The handheld's SD card (in this PC)", value="card", variable=self.v_place,
                        command=self._place_changed).pack(anchor="w")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", padx=(self.px(24), 0), pady=(4, 8))
        self.card_var = tk.StringVar()
        self.card_box = ttk.Combobox(row, textvariable=self.card_var, state="readonly", width=24)
        self.card_box.pack(side="left", fill="x", expand=True)
        self.card_box.bind("<<ComboboxSelected>>", lambda e: self._place_changed())
        ttk.Button(row, text="Find", width=6, command=self.refresh_cards).pack(side="left", padx=(6, 0))
        ttk.Button(row, text="Folder...", command=self.pick_folder).pack(side="left", padx=(6, 0))
        ttk.Radiobutton(f, text="CartShelf on this PC", value="pc", variable=self.v_place,
                        command=self._place_changed).pack(anchor="w")
        self.place_info = ttk.Label(f, text="", style="Dim.TLabel", wraplength=self.px(400), justify="left")
        self.place_info.pack(anchor="w", padx=(self.px(24), 0), pady=(4, 0))

        f = self._panel(right, "Your accounts (optional)")
        ttk.Label(f, text="None are needed to carry on. Free, and yours: we never see them. Without any, box "
                  "art still comes from libretro (RetroArch's free pictures).", style="Dim.TLabel",
                  wraplength=self.px(520), justify="left").pack(anchor="w", pady=(0, 8))
        ttk.Label(f, text="SteamGridDB key (Ports covers)").pack(anchor="w")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=(2, 2))
        self.key_var = tk.StringVar(value=self.settings["sgdb_key"])
        ttk.Entry(row, textvariable=self.key_var, show="•", width=34).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Check", width=7, command=self.check_key).pack(side="left", padx=(6, 0))
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=(0, 10))
        self._link(row, "Get your free key", store.SGDB_KEY_PAGE).pack(side="left")
        self.key_info = ttk.Label(row, text="", style="Dim.TLabel")
        self.key_info.pack(side="left", padx=(10, 0))

        ttk.Label(f, text="ScreenScraper account (labels, cart photos, video previews)").pack(anchor="w")
        grid = ttk.Frame(f, style="Card.TFrame")
        grid.pack(fill="x", pady=(2, 2))
        self.ss_user = tk.StringVar()
        self.ss_pass = tk.StringVar()
        ttk.Label(grid, text="User name").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.ss_entries = [ttk.Entry(grid, textvariable=self.ss_user, width=24),
                           ttk.Entry(grid, textvariable=self.ss_pass, show="•", width=24)]
        self.ss_entries[0].grid(row=0, column=1, sticky="w", pady=2)
        ttk.Label(grid, text="Password").grid(row=1, column=0, sticky="w", padx=(0, 8))
        self.ss_entries[1].grid(row=1, column=1, sticky="w", pady=2)
        self.ss_info = ttk.Label(f, text="", style="Dim.TLabel", wraplength=self.px(520), justify="left")
        self.ss_info.pack(anchor="w", pady=(2, 8))
        row = self.more_row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x")
        self.more_b = ttk.Button(row, text="More accounts  ▾", command=self.toggle_more)
        self.more_b.pack(side="left")
        self._link(row, "Prefer a full scraping tool? Skraper", store.SKRAPER_PAGE).pack(side="left", padx=(12, 0))
        # owner's click rule (2026-11-28): these open in place, no window of their own; saved with the rest on Next
        self.more_f = ttk.Frame(f, style="Card.TFrame")
        ttk.Label(self.more_f, text="TheGamesDB gives box art with a free API key from them. If you have your own "
                  "ScreenScraper developer access, it goes here too.", style="Dim.TLabel",
                  wraplength=self.px(520), justify="left").grid(row=0, column=0, columnspan=2, sticky="w", pady=(8, 6))
        self.more_vars, self.more_rows = {}, {}
        for i, (k, label, secret) in enumerate(MORE_FIELDS, 1):
            lab = ttk.Label(self.more_f, text=label)
            lab.grid(row=i, column=0, sticky="w", pady=2, padx=(0, 8))
            v = self.more_vars[k] = tk.StringVar()
            e = ttk.Entry(self.more_f, textvariable=v, show="•" if secret else "", width=24)
            e.grid(row=i, column=1, sticky="w", pady=2)
            self.more_rows[k] = (lab, e)
            if k.startswith("ss_dev"):
                v.trace_add("write", lambda *a: self._ss_status(self._typed_accounts()))
        acc_panel = f                             # its texts wrap to the panel's real width (a small window cut them)
        acc_panel.bind("<Configure>", lambda e: [
            w.configure(wraplength=max(120, e.width - 40)) for w in (*acc_panel.winfo_children(),
                                                                     *self.more_f.winfo_children())
            if isinstance(w, ttk.Label) and str(w.cget("wraplength")) not in ("", "0")], add="+")
        return page

    def _more_keys(self) -> list:
        """The More-accounts fields this build shows: a build with its own ScreenScraper developer access hides those."""
        return [k for k in self.more_vars if not (devkeys.has_developer() and k.startswith("ss_dev"))]

    def toggle_more(self, show=None):
        show = not self.more_f.winfo_manager() if show is None else show
        if show:
            for k, (lab, e) in self.more_rows.items():
                (lab.grid if k in self._more_keys() else lab.grid_remove)()
                (e.grid if k in self._more_keys() else e.grid_remove)()
            self.more_f.pack(fill="x", after=self.more_row)
        else:
            self.more_f.pack_forget()
        self.more_b.configure(text="More accounts  ▴" if show else "More accounts  ▾")

    def _typed_accounts(self):
        """The place's accounts with what is typed on this page now (not saved yet)."""
        place = self.place()
        acc = Accounts.load(place.data / "accounts.json") if place else Accounts()
        for k in self._more_keys():
            setattr(acc, k, self.more_vars[k].get().strip())
        return acc

    def refresh_cards(self):
        found = cards.find_cards()
        saved = self.settings["card"]
        if saved and cards.looks_like_card(Path(saved)) and \
                all(os.path.normcase(str(c.root)) != os.path.normcase(saved) for c in found):
            found.append(cards.Card(Path(saved), "Folder"))
        self.set_cards(found)

    def set_cards(self, found, choose=None):
        self.cards = found
        self.card_box["values"] = [c.describe() for c in found]
        if found:
            idx = 0
            for i, c in enumerate(found):
                if os.path.normcase(str(c.root)) == os.path.normcase(choose or self.settings["card"] or ""):
                    idx = i
            self.card_box.current(idx)
        else:
            self.card_var.set("")
        self._place_changed()

    def pick_folder(self):
        d = filedialog.askdirectory(title="The SD card (the drive with roms and system folders)")
        if not d:
            return
        if not cards.looks_like_card(Path(d)):
            messagebox.showwarning("Not a card", "That folder has no roms and system folders. Pick "
                                   "the SD card's SHARE drive (the one Windows can open).")
            return
        found = [c for c in self.cards if os.path.normcase(str(c.root)) != os.path.normcase(d)]
        self.v_place.set("card")
        self.set_cards(found + [cards.Card(Path(d), "Folder")], d)

    def place(self):
        if self.v_place.get() == "pc":
            return cards.pc_place()
        i = self.card_box.current()
        return self.cards[i] if 0 <= i < len(self.cards) else None

    def _place_changed(self):
        place = self.place()
        if self.v_place.get() == "pc":
            text = (f"Saves into {place.data}. " + (f"Games from {place.roms}." if place.roms_dir else
                    "No ROM folder found (none in CartShelf's settings or ES-DE): set one in CartShelf "
                    "first (Games & Library > ROM folder)."))
        elif place:
            self.settings["card"] = str(place.root)
            text = f"Saves onto the card, in {place.data}."
        else:
            text = "No card found. Put the SD card in, then press Find (or pick a folder)."
        self.place_info.configure(text=text)
        acc = Accounts.load(place.data / "accounts.json") if place else Accounts()
        self.ss_user.set(acc.ss_user)
        self.ss_pass.set(acc.ss_password)
        for k in self.more_vars:
            self.more_vars[k].set(getattr(acc, k))
        if any(self.more_vars[k].get() for k in self._more_keys()):
            self.toggle_more(True)              # something is saved there: shown, not hidden behind a click
        self._ss_status(acc)
        self.rows = []
        self._send_ready()
        self._own_clip_shelves()
        self._buttons()

    def accounts(self):
        """The place's accounts + the helper's own developer access (never saved to the place)."""
        place = self.place()
        acc = Accounts.load(place.data / "accounts.json") if place else Accounts()
        return devkeys.for_run(acc)

    def _ss_status(self, acc):
        """Greyed out unless developer access exists (a private build, the owner's local file, or the
        user's own developer details in More accounts): the public build ships none (owner's rule)."""
        ready = devkeys.has_developer() or acc.ss_ready
        for e in self.ss_entries:
            e.configure(state="normal" if ready else "disabled")
        if ready:
            self.ss_info.configure(text="ScreenScraper is ready: video previews for the retro systems.")
        else:
            self.ss_info.configure(text="Coming soon: needs developer access. Until then: box art from "
                                        "libretro, Ports carts, and animated covers from SteamGridDB.")

    def _save_accounts(self):
        place = self.place()
        if not place:
            return
        acc = Accounts.load(place.data / "accounts.json")
        user, pw = self.ss_user.get().strip(), self.ss_pass.get()
        more = {k: self.more_vars[k].get().strip() for k in self._more_keys()}
        if (user, pw) != (acc.ss_user, acc.ss_password) or any(getattr(acc, k) != v for k, v in more.items()):
            acc.ss_user, acc.ss_password = user, pw
            for k, v in more.items():
                setattr(acc, k, v)
            try:
                acc.save()
            except OSError as exc:
                messagebox.showwarning("Accounts", f"Could not save the ScreenScraper account: {exc}")

    def check_key(self):
        key = self.key_var.get().strip()
        if not key:
            self.key_info.configure(text="Paste your key first")
            return
        self.key_info.configure(text="Checking...")

        def work():
            try:
                ok = sgdb.Client(key, store.cache_dir()).check_key()
                text = "Key works" if ok else "Key refused"
            except sgdb.SGDBError as exc:
                text = str(exc)
            self._inbox.append(lambda: self.key_info.configure(text=text))
        self._save_settings()
        threading.Thread(target=work, daemon=True).start()

    # -- 3 space --------------------------------------------------------------------------------
    def _page_space(self):
        page = self._new_page()
        # owner's click rule (2026-11-28): step 1's choices here too, so a returning user downloads from this page
        strip = ttk.Frame(page, style="Card.TFrame", padding=(16, 10, 16, 10))
        strip.pack(side="top", fill="x", pady=(0, 10))
        ttk.Label(strip, text="Get", style="Head.TLabel").pack(side="left", padx=(0, 12))
        for key, text in (("art", "Cart pictures"), ("videos", "Video previews"), ("shapes", "Shape art"),
                          ("covers", "Animated covers"), ("tidy", "Fit what's there")):
            ttk.Checkbutton(strip, text=text, variable=self.v[key], command=self._changed).pack(side="left", padx=(0, 10))
        labels = {"small": "Small videos", "pc": "PC-quality videos"}      # step 1 has the full words
        self.size_box = ttk.Combobox(strip, values=list(labels.values()), state="readonly", width=17)
        self.size_box.set(labels[self.v_quality.get()])
        self.size_box.pack(side="right")
        self.size_box.bind("<<ComboboxSelected>>", lambda e: (
            self.v_quality.set(next(k for k, v in labels.items() if v == self.size_box.get())), self._changed()))
        self.v_quality.trace_add("write", lambda *a: self.size_box.set(labels.get(self.v_quality.get(), "")))
        right = ttk.Frame(page, style="Bg.TFrame", width=self.px(300))
        right.pack(side="right", fill="y", padx=(14, 0))           # packed first: a small window narrows the list
        right.pack_propagate(False)
        left = ttk.Frame(page, style="Bg.TFrame")
        left.pack(side="left", fill="both", expand=True)
        self.notices.append(self._notice(page, left, 920))
        self._show_notices()

        f = self._panel(left, fill="both", expand=True)
        cols = ("on", "shelf", "games", "pics", "videos", "shapes", "size", "note")
        self.space = ttk.Treeview(f, columns=cols, show="headings", selectmode="none")
        for col, text, w, anchor in (("on", "", 30, "center"), ("shelf", "Shelf", 170, "w"),
                                     ("games", "Games", 55, "e"), ("pics", "New pictures", 90, "e"),
                                     ("videos", "Videos", 58, "e"), ("shapes", "Shape art", 72, "e"),
                                     ("size", "Size", 66, "e"),
                                     ("note", "", 140, "w")):
            self.space.heading(col, text=text, anchor=anchor)
            give = {"note": 20, "shelf": 110}              # a small window: these give way, the numbers stay whole
            self.space.column(col, width=self.px(w), anchor=anchor, stretch=col in give,
                              minwidth=self.px(give.get(col, w)))
        self.space.tag_configure("off", foreground=self.c["dim"])
        self.space.tag_configure("total", font=(FONT, 10, "bold"))
        self.space.pack(fill="both", expand=True)
        self.space.bind("<Button-1>", self._toggle_row)
        self.space.bind("<Configure>", self._fit_columns, add="+")
        self.assume = ttk.Label(f, text="", style="Dim.TLabel", wraplength=self.px(560), justify="left")
        self.assume.pack(anchor="w", pady=(8, 0))

        f = self._panel(right, "Saving to", fill="both", expand=True)
        self.where = ttk.Label(f, text="", wraplength=self.px(260), justify="left")
        self.where.pack(anchor="w", pady=(0, 4))
        self._link(f, "Change place or accounts", "", command=lambda: self.show(1)).pack(anchor="w", pady=(0, 10))
        grid = ttk.Frame(f, style="Card.TFrame")
        grid.pack(fill="x")
        ttk.Label(grid, text="Needs", style="Dim.TLabel").grid(row=0, column=0, sticky="w")
        self.need_l = ttk.Label(grid, text="", style="Big.TLabel")
        self.need_l.grid(row=0, column=1, sticky="e", padx=(20, 0))
        self.spare_l = ttk.Label(grid, text="", style="Dim.TLabel")
        self.spare_l.grid(row=1, column=0, columnspan=2, sticky="w")
        ttk.Label(grid, text="Free", style="Dim.TLabel").grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.free_l = ttk.Label(grid, text="", style="Big.TLabel")
        self.free_l.grid(row=2, column=1, sticky="e", padx=(20, 0), pady=(6, 0))
        grid.columnconfigure(1, weight=1)
        self.fill = tk.Canvas(f, height=self.px(14), bg=self.c["field"], highlightthickness=0)
        self.fill.pack(fill="x", pady=(10, 10))
        self.verdict = ttk.Label(f, text="", wraplength=self.px(260), justify="left")
        self.verdict.pack(anchor="w")
        self.time_l = ttk.Label(f, text="", style="Dim.TLabel", wraplength=self.px(250), justify="left")
        self.time_l.pack(anchor="w", pady=(8, 0))
        return page

    def _fit_columns(self, event=None):
        """A small window: Shelf and the note give way (Tk keeps every column's width otherwise), the numbers stay whole."""
        t = self.space
        width = event.width if event is not None else t.winfo_width()
        fixed = sum(int(t.column(c, "width")) for c in t["columns"] if c not in ("shelf", "note"))
        shelf = max(self.px(110), min(self.px(170), width - fixed - self.px(20)))
        t.column("shelf", width=shelf)
        t.column("note", width=max(self.px(20), width - fixed - shelf - 4))

    def _count(self):
        if self.counting:
            return
        place, want = self.place(), self.want()
        self.counting = True
        self.totals = None
        self.space.delete(*self.space.get_children())
        self.space.insert("", "end", values=("", "Counting your games...", "", "", "", "", "", ""))
        has_key = bool(self.key_var.get().strip())
        acc = self.accounts()

        def work():
            try:
                rows = plan.count(place, want, acc, has_key)
                err = ""
            except OSError as exc:
                rows, err = [], str(exc)
            free = place.free_bytes()
            self._inbox.append(lambda: self._counted(rows, free, err))
        threading.Thread(target=work, daemon=True).start()

    def _counted(self, rows, free, err):
        self.counting = False
        if getattr(self, "again", False):
            self.again = False
            self._count()
            return
        self.rows, self.free = rows, free
        if err:
            messagebox.showwarning("Couldn't read the games", err)
        self._show_space()

    def _toggle_row(self, event):
        iid = self.space.identify_row(event.y)
        for r in self.rows:
            if r.sid == iid:
                r.on = not r.on
                self._show_space()
                return

    def _show_space(self):
        want, place = self.want(), self.place()
        t = self.space
        t.delete(*t.get_children())
        if not self.rows:
            t.insert("", "end", values=("", "No games found here for the shelves you picked.", "", "", "", "", "", ""))
        for r in self.rows:
            vids = (r.new_videos + (r.tidy_videos if want.tidy else 0)) if want.videos else 0
            t.insert("", "end", iid=r.sid, tags=() if r.on else ("off",),
                     values=("✓" if r.on else "", r.name, r.games, r.new_pics if want.art else 0,
                             vids, (r.new_wide + r.new_tall + r.new_compose) if want.shapes else 0, plan.nice_mb(r.mb(want)), r.note))
        tot = self.totals = plan.totals(self.rows, want, self.free)
        on = [r for r in self.rows if r.on]
        t.insert("", "end", iid="_total", tags=("total",),
                 values=("", "All shelves", sum(r.games for r in on),
                         sum(r.new_pics for r in on) if want.art else 0,
                         sum(r.new_videos + (r.tidy_videos if want.tidy else 0) for r in on) if want.videos else 0,
                         sum(r.new_wide + r.new_tall + r.new_compose for r in on) if want.shapes else 0,
                         plan.nice_mb(tot.mb), ""))
        prof = want.settings.profile
        self.assume.configure(text=(
            f"Estimates after trimming: about {prof.pic_mb:.2f} MB a picture and {want.settings.mb:.1f} MB "
            f"a {want.settings.seconds} s video ({prof.label.lower()}{', with sound' if want.settings.sound else ''}). "
            "Real sizes vary" + (", and videos saved untrimmed are bigger" if self.no_ffmpeg and want.videos else "")
            + ". Click a shelf to leave it out."))
        self.where.configure(text=place.describe() if place else "")
        self.need_l.configure(text=plan.nice_mb(tot.need_mb))
        self.spare_l.configure(text=f"{plan.nice_mb(tot.mb)} + 10% spare")
        self.free_l.configure(text=plan.nice_mb(tot.free_mb))
        self.fill.update_idletasks()
        w = max(1, self.fill.winfo_width())
        self.fill.delete("all")
        share = min(1.0, tot.need_mb / tot.free_mb) if tot.free_mb else 1.0
        self.fill.create_rectangle(0, 0, int(w * share), self.px(14), width=0,
                                   fill=GREEN if tot.fits else RED)
        if not tot.fits:
            self.verdict.configure(style="Warn.TLabel", text=(
                f"Won't fit: {plan.nice_mb(tot.need_mb - tot.free_mb)} short. Leave out some shelves, "
                "pick Small videos or a shorter loop, or free some space."))
        else:
            self.verdict.configure(style="Ok.TLabel", text="Fits.")
        self.time_l.configure(text=f"Time: {plan.nice_time(tot.seconds)} (one at a time, with pauses; "
                                   "it updates while it runs).")
        self._buttons()

    # -- 4 download -----------------------------------------------------------------------------
    def _page_download(self):
        page = self._new_page()
        f = self._panel(page)
        self.now_l = ttk.Label(f, text="", style="Big.TLabel")
        self.now_l.pack(anchor="w")
        self.now_sub = ttk.Label(f, text="", style="Dim.TLabel")
        self.now_sub.pack(anchor="w", pady=(2, 8))
        self.bar = ttk.Progressbar(f, mode="determinate", maximum=1)
        self.bar.pack(fill="x")
        self.count_l = ttk.Label(f, text="")
        self.count_l.pack(anchor="w", pady=(8, 10))
        boxes = ttk.Frame(f, style="Card.TFrame")
        boxes.pack(fill="x")
        self.counters = {}
        for key, text, colour in (("got", "Got", GREEN), ("had", "Already had", self.c["dim"]),
                                  ("missing", "Not found", self.c["accent"]), ("failed", "Failed", RED)):
            b = tk.Frame(boxes, bg=self.c["field"], padx=self.px(16), pady=self.px(8))
            b.pack(side="left", padx=(0, 10))
            n = tk.Label(b, text="0", bg=self.c["field"], fg=colour, font=(FONT, 18, "bold"))
            n.pack(anchor="w")
            tk.Label(b, text=text, bg=self.c["field"], fg=self.c["dim"], font=(FONT, 9)).pack(anchor="w")
            self.counters[key] = n
        self.stop = ttk.Button(boxes, text="Stop", command=self.cancel)
        self.stop.pack(side="right")
        self.paused_l = ttk.Label(f, text="Taking it easy: one at a time, with a short pause between, at low "
                                  "priority. It waits while CartShelf is running.", style="Dim.TLabel")
        self.paused_l.pack(anchor="w", pady=(10, 0))
        return page

    def start(self):
        place, want = self.place(), self.want()
        self.settings["ran_once"] = True
        self._save_settings()
        self._save_accounts()
        rows = [r for r in self.rows if r.on]
        sids = [r.sid for r in rows if r.sid != "ports"]
        self.run_sids = sids
        key = self.settings["sgdb_key"]
        acc = self.accounts()
        todo = []
        gate = plan.Gate(cancelled=lambda: bool(self.job and self.job.cancelled), on_wait=self._paused)
        if want.art and key and any(r.sid == "ports" for r in rows):
            todo.append(("Ports carts", lambda: jobs.PortsJob(
                place, sgdb.Client(key, store.cache_dir()), self.settings["queries"], want.replace, gate=gate)))
        if sids and (want.art or want.videos):
            todo.append(("Pictures and videos", lambda: jobs.RetroJob(
                place, acc, systems=sids, art=want.art, videos=want.videos, replace=want.replace,
                settings=want.settings, gate=gate)))
        art_sids = [r.sid for r in rows if r.sid in boxart.SYSTEMS]
        if want.art and key and art_sids:      # after libretro: only the games it couldn't help
            todo.append(("Box art from SteamGridDB", lambda: boxart.BoxArtJob(
                place, sgdb.Client(key, store.cache_dir()), covers.games_for(place, art_sids),
                want.replace, self.settings["queries"], gate=gate)))
        link_sids = [r.sid for r in rows if r.sid in boxart.LINK_SYSTEMS]
        if want.art and key and link_sids:     # Epic: Epic's own art wins, SteamGridDB is the fallback
            todo.append(("Epic covers from SteamGridDB", lambda: boxart.LinkArtJob(
                place, sgdb.Client(key, store.cache_dir()), covers.games_for(place, link_sids),
                want.replace, gate=gate)))
        if want.videos and any(r.sid == "ports" for r in rows):      # before the covers: they fill what's left
            todo.append(("Steam trailers for Ports", lambda: trailers.TrailersJob(
                place, trailers.games_for(place), settings=want.settings, replace=want.replace,
                queries=self.settings["queries"], gate=gate)))
        cover_sids = [r.sid for r in rows if r.new_covers or want.replace or (r.sid == "ports" and r.new_trailers)]
        if want.covers and key and cover_sids:
            todo.append(("Animated covers", lambda: covers.CoversJob(
                place, sgdb.Client(key, store.cache_dir()), covers.games_for(place, cover_sids),
                settings=want.settings, replace=want.replace, queries=self.settings["queries"], gate=gate)))
        shape_sids = [r.sid for r in rows if r.new_wide or r.new_tall or r.new_compose]
        if want.shapes and key and shape_sids:   # after the other art: it fits what they brought
            todo.append(("Art for every label shape", lambda: shapeart.ShapeArtJob(
                place, sgdb.Client(key, store.cache_dir()), covers.games_for(place, shape_sids, with_steam=True),
                theme=tidy.load_theme(place), queries=self.settings["queries"], gate=gate)))
        if want.tidy and rows:
            since = time.time()
            todo.append(("Fitting what's there", lambda: formatter.FormatJob(
                place, pictures=want.art or want.tidy, videos=want.videos,
                fresh=formatter.fresh_files(place, since), systems=[r.sid for r in rows],
                settings=want.settings, gate=gate)))
        self.jobs_done = []
        self.started = time.monotonic()
        self._run(todo, place)

    def _run(self, todo, place=None):
        since = time.time()

        def work():
            try:
                for name, make in todo:
                    self.job = make()
                    self.job_name = name
                    try:
                        self.job.run()
                    except Exception as exc:       # the Done page says so; the other steps still run
                        log.warning("%s ended early (%s)", name, type(exc).__name__)
                        self.job.stopped(exc)
                    self.jobs_done.append(self.job)
                    if self.job.cancelled:
                        break
            finally:
                if place is not None:      # every picture this run wrote: the only ones it may delete later
                    try:
                        tidy.record_fresh(place, since)
                    except OSError:
                        pass
                    try:                   # step 5 says how many games could use a look on the Choose page
                        from . import choose
                        self.need_look = len(choose.rows(place, self.run_sids))
                    except Exception:
                        self.need_look = None
                self._inbox.append(lambda: self.show(4))
        self.job_name = ""
        self.runner = threading.Thread(target=work, daemon=True)
        self.runner.start()
        self._buttons()

    def _paused(self, busy):
        self._busy = busy

    def cancel(self):
        if self.job:
            self.job.cancel()

    def _totals(self):
        got = had = missing = failed = 0
        for j in self.jobs_done + ([self.job] if self.job and self.job not in self.jobs_done else []):
            p = j.progress
            for e in getattr(j, "earlier", ()):      # the same job's pictures, before its videos
                got += e.found
                had += e.skipped
                missing += e.missing
                failed += e.errors
            st = getattr(j, "stats", None)
            if st:
                got += st["pictures"] + st["videos"]
                had += st["kept"]
                failed += st["failed"]
            else:
                got += p.found
                had += p.skipped
                missing += p.missing
                failed += p.errors
        return got, had, missing, failed

    def poll(self):
        """Run what worker threads left for the UI (Tk must only be touched here)."""
        while self._inbox:
            self._inbox.pop(0)()

    def _tick(self):
        self.poll()
        job = self.job
        if job is not None and self.step == 3:
            p = job.progress
            self.bar.configure(maximum=max(1, p.total), value=p.done)
            self.now_l.configure(text=p.current or self.job_name)
            self.now_sub.configure(text=self.job_name if p.current else "")
            elapsed = time.monotonic() - getattr(self, "started", time.monotonic())
            self.count_l.configure(text=f"{p.done} of {p.total}" + (f"  ·  {plan.nice_time(elapsed)} so far"
                                                                     if elapsed > 60 else ""))
            for key, n in zip(("got", "had", "missing", "failed"), self._totals()):
                self.counters[key].configure(text=str(n))
            if getattr(self, "_busy", False):
                self.paused_l.configure(text="Paused while CartShelf is running. It carries on by itself.")
        if self.runner is not None and not self.runner.is_alive():
            self.runner = None
            self._buttons()
        self._timer = self.root.after(250, self._tick)

    # -- 5 done -----------------------------------------------------------------------------------
    def _page_done(self):
        page = self._new_page()
        f = self._panel(page)
        self.done_l = ttk.Label(f, text="", style="Ok.TLabel")
        self.done_l.pack(anchor="w")
        self.next_l = ttk.Label(f, text="", wraplength=self.px(900), justify="left")
        self.next_l.pack(anchor="w", pady=(6, 0))
        self.trouble = ttk.Frame(f, style="Card.TFrame")       # "Problems", only when there are any
        f = self._panel(page, "More")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x")
        self.choose_b = ttk.Button(row, text="Choose covers...", command=self.show_choose)
        self.choose_b.pack(side="left")
        self.choose_l = ttk.Label(row, text="", style="Dim.TLabel")
        self.choose_l.pack(side="left", padx=(10, 0))
        b = ttk.Button(row, text="Send to your phone...", command=self.show_send)
        b.pack(side="right")
        why = ttk.Label(row, text="", style="Why.TLabel", background=self.c["panel"])
        why.pack(side="right", padx=(0, 10))
        self.send_buttons.append((b, why))
        f = self._panel(page, "Ports", fill="both", expand=True)
        cols = ("game", "found", "result")
        self.tree = ttk.Treeview(f, columns=cols, show="headings", selectmode="browse")
        for col, text, w in (("game", "Port", 220), ("found", "SteamGridDB game", 260), ("result", "Result", 220)):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=self.px(w), anchor="w")
        self.tree.tag_configure("miss", foreground=self.c["accent"])
        self.tree.tag_configure("kept", foreground=self.c["dim"])
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._port_name())
        self.tree.bind("<Double-1>", lambda e: self.port_entry.focus_set())
        bottom = ttk.Frame(f, style="Card.TFrame")       # packed before the list: a short window keeps these in view
        bottom.pack(side="bottom", fill="x", pady=(6, 0), before=self.tree)
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(side="bottom", fill="x", pady=(6, 0), before=self.tree)
        ttk.Label(row, text="Wrong game or not found? Choose the port, fix its name:", style="Dim.TLabel").pack(side="left")
        self.port_name = tk.StringVar()
        self.port_entry = ttk.Entry(row, textvariable=self.port_name, width=30, state="disabled")
        self.port_entry.pack(side="left", padx=(8, 0))
        self.port_entry.bind("<Return>", self.fix_search)
        self.port_go = ttk.Button(row, text="Search again", command=self.fix_search, state="disabled")
        self.port_go.pack(side="left", padx=(6, 0))
        row = bottom
        ttk.Button(row, text="Open the Ports videos folder", command=self.open_videos).pack(side="right")
        ttk.Button(row, text="Delete art not in use...", command=self.tidy_up).pack(side="right", padx=(0, 8))
        return page

    def _fill_done(self):
        got, had, missing, failed = self._totals()
        stopped = any(j.cancelled for j in self.jobs_done)
        self.done_l.configure(text=("Stopped. " if stopped else "Done. ")
                              + f"{got} new or fitted, {had} you already had, {missing} not found"
                              + (f", {failed} failed" if failed else "") + ".")
        place = self.place()
        if place and place.kind == "pc":
            nxt = "Next: in CartShelf on this PC, START › Rescan games."
        else:
            nxt = "Next: put the SD card back in the handheld, then START › Rescan games."
        if stopped:
            nxt += " Run it again any time: it carries on and skips what's already there."
        self.next_l.configure(text=nxt)
        self._fill_problems(failed, stopped)
        n = getattr(self, "need_look", None)
        self.choose_l.configure(text=("" if n is None else "Every game has a cover." if not n else
                                      f"{n} games have no cover or only a guess: pick one, or leave them."))
        self.tree.delete(*self.tree.get_children())
        for j in self.jobs_done:
            for row in getattr(j, "results", []):
                if "stem" not in row:          # Epic covers: not a port
                    continue
                tag = ("" if row["status"] == "cart made" else
                       "kept" if row["status"] == "already has a cart" else "miss")
                self.tree.insert("", "end", iid="port:" + row["stem"], tags=(tag,),
                                 values=(row["title"], row.get("game", ""), row["status"]))

    def _fill_problems(self, failed, stopped):
        for w in self.trouble.winfo_children():
            w.destroy()
        found, tools = problems.lines(self.jobs_done, failed), problems.ffmpeg_line(self.jobs_done)
        if not found and not tools:
            self.trouble.pack_forget()
            return
        tk.Frame(self.trouble, bg=self.c["line"], height=1).pack(fill="x", pady=(10, 8))
        ttk.Label(self.trouble, text="Problems", style="Head.TLabel").pack(anchor="w", pady=(0, 4))
        for text in found + ([tools] if tools else []):
            lab = ttk.Label(self.trouble, text=text, wraplength=self.px(920), justify="left")
            if text == tools:
                lab.configure(foreground=RED)
            lab.pack(anchor="w", pady=(0, 2))
        if found and not stopped:
            ttk.Label(self.trouble, text="Run it again any time: it carries on and skips what's already there.",
                      style="Dim.TLabel").pack(anchor="w", pady=(4, 0))
        self.trouble.pack(fill="x")

    def _port_name(self):
        """The chosen port's search name, ready to change inline (owner's click rule, 2026-11-28: no pop-up)."""
        sel = self.tree.selection()
        ok = bool(sel and sel[0].startswith("port:")) and not self.runner
        if ok:
            stem = sel[0][5:]
            self.port_name.set(self.settings["queries"].get(stem) or jobs.QUERY.get(stem) or jobs.search_name(stem))
        self.port_entry.configure(state="normal" if ok else "disabled")
        self.port_go.configure(state="normal" if ok else "disabled")

    def fix_search(self, _event=None):
        sel = self.tree.selection()
        if not sel or not sel[0].startswith("port:") or self.runner:
            return
        stem = sel[0][5:]
        name = self.port_name.get().strip()
        if not name:
            return
        self.settings["queries"][stem] = name.strip()
        self.settings.save()
        place, key = self.place(), self.settings["sgdb_key"]
        if place and key:
            self.jobs_done = []
            self._run([("Ports carts", lambda: jobs.PortsJob(
                place, sgdb.Client(key, store.cache_dir()), self.settings["queries"], True, only={stem}))])
            self.show(3)

    def tidy_up(self):
        """The helper's own pictures nothing uses now, and its clips of games that are gone, as a list to untick from
        (owner: an action, never a default; 2026-11-28: a list, "Clips too")."""
        place = self.place()
        if not place or self.runner:
            return
        self._open_extra("tidy", self.tidy_page.page, ui_extra.TidyPage.TITLE)
        self.tidy_page.looking()

        def work():
            try:
                theme = tidy.load_theme(place)
                shelves = cards.systems_for(place)
                games = covers.games_for(place, [s.id for s in shelves] +
                                         sorted({g.system.id for g in covers.link_games(place)}) + ["steam"],
                                         with_steam=True)   # Steam's hero / logo files count as in use
                names = {s.id: s.name for s in shelves} | {g.system.id: g.system.name for g in games}
                items, err = tidy.unused_items(place, theme, games), ""
            except Exception as exc:          # never a crash: say what went wrong
                items, names, err = [], {}, str(exc)
            self._inbox.append(lambda: self.tidy_page.fill(place, items, names, err))
        threading.Thread(target=work, daemon=True).start()

    def open_videos(self):
        self._open_videos("ports")

    def _open_videos(self, sid: str):
        place = self.place()
        if not place:
            return
        d = place.data / "videos" / sid
        try:
            d.mkdir(parents=True, exist_ok=True)
            os.startfile(str(d))  # noqa: S606 - Windows Explorer on the user's own folder
        except (OSError, AttributeError) as exc:
            messagebox.showwarning("Videos folder", str(exc))

    # -- moving between steps ---------------------------------------------------------------------
    TITLES = (("What do you want?", "Pick what to get, for which shelves, and how big. You can change it later."),
              ("Accounts and place", "Where the files go, and your own free accounts."),
              ("Will it fit?", "An estimate before anything downloads. Nothing is saved until you press Download."),
              ("Downloading", "You can stop any time: the next run carries on and skips what you have."),
              ("Done", ""))
    READY = ("Ready to download", "Your last choices. Change any of them here; the estimate follows.")

    def _returning(self) -> bool:
        """A run was started here before and its place is still found: open on the download page, not step 1."""
        place = self.place()
        return bool(self.settings["ran_once"]) and place is not None and \
            (place.kind != "pc" or place.roms_dir is not None) and any(v.get() for v in self.v_groups.values())

    # -- tabs ----------------------------------------------------------------------------------------------------
    def _tab_look(self):
        for name, lab in self.tab_labels.items():
            lab.configure(style="TabOn.TLabel" if name == self.tab else "TabOff.TLabel")

    def show_tab(self, name):
        """Art = the art steps exactly as before; Saves & achievements (ui_saves) and Games (ui_games) = one page each."""
        if name == self.tab:
            return
        self.tab = name
        pages = {"saves": self.saves_page, "games": self.games_page}
        for other in pages.values():
            other.frame.pack_forget()
        if name in pages:
            for f in (self.steps_f, self.head_f, self.foot_f, self.body):
                f.pack_forget()
            pages[name].frame.pack(fill="both", expand=True, after=self.tabs_f)
            pages[name].show()
        else:
            self.steps_f.pack(fill="x", after=self.tabs_f)
            self.head_f.pack(fill="x", after=self.steps_f)
            self.foot_f.pack(side="bottom", fill="x")
            self.body.pack(fill="both", expand=True, after=self.head_f)
        self._tab_look()

    def show(self, step):
        """The art step (while the Saves tab is open this only updates the hidden Art tab: a finished download never
        pulls the user away)."""
        step = max(0, min(4, step))
        if step == 4:
            self._fill_done()
        self.step = step
        self.guide_on, self.extra = False, None
        self.guide.pack_forget()
        self.choose_page.page.pack_forget()
        self.send_page.page.pack_forget()
        self.tidy_page.page.pack_forget()
        for i, page in enumerate(self.pages):
            if i == step:
                page.pack(fill="both", expand=True)
            else:
                page.pack_forget()
        for i, pill in enumerate(self.pills):
            pill.configure(style="StepOn.TLabel" if i == step else "StepDone.TLabel" if i < step else "StepOff.TLabel",
                           text=("✓ " if i < step else f"{i + 1}  ") + STEPS[i])
        if step != 2:
            self.direct = False
        title = self.READY if step == 2 and getattr(self, "direct", False) else self.TITLES[step]
        self.page_title.configure(text=title[0])
        self.page_sub.configure(text=title[1])
        if step in (0, 2):
            self._show_notices()       # ffmpeg may be back by now
        if step == 2 and not self.rows:
            self._count()
        self._buttons()

    def forward(self):
        if self.guide_on or self.extra:
            self.show(self.step)
            return
        if self.step == 1:
            self._save_settings()
            self._save_accounts()
        if self.step == 2:
            self.show(3)
            self.start()
            return
        if self.step == 4:
            self.show(0)
            return
        self.show(self.step + 1)

    def _buttons(self):
        if not hasattr(self, "next"):
            return
        busy = self.runner is not None and self.runner.is_alive()
        step = self.step
        self.back.configure(state="normal" if 0 < step <= 2 and not busy else "disabled")
        if self.guide_on or self.extra:
            self.back.configure(state="disabled")
            self.next.configure(text="Close", state="normal")
            self.foot_note.configure(text="")
            return
        why = ""                     # owner, 2026-11-22: a greyed Next always says why, in amber
        if step == 0:
            if not any(self.v[k].get() for k in ("art", "videos", "covers", "tidy")):
                why = "Pick at least one thing to get"
            elif not any(v.get() for v in self.v_groups.values()):
                why = "Pick at least one shelf"
            self.next.configure(text="Next  ›", state="disabled" if why else "normal")
        elif step == 1:            # accounts are never required: only the place can block
            place = self.place()
            if place is None:
                why = "Pick where the files go (no SD card found: put it in, or choose a folder)"
            elif place.kind == "pc" and place.roms_dir is None:
                why = "Set a ROM folder in CartShelf first (Games & Library > ROM folder)"
            self.next.configure(text="Next  ›", state="disabled" if why else "normal")
        elif step == 2:
            tot = self.totals
            if self.counting or tot is None:
                why = "Counting your games..."
            elif not self.rows:
                why = "No games found on these shelves"
            elif not tot.fits:
                why = "Won't fit: leave out some shelves, or pick a shorter loop"
            elif tot.mb <= 0:
                why = "Nothing new to get: it's all there already"
            self.next.configure(text="Download", state="disabled" if why else "normal")
        elif step == 3:
            self.next.configure(text="Running...", state="disabled")
            if hasattr(self, "stop"):
                self.stop.configure(state="normal" if busy else "disabled")
        else:
            self.next.configure(text="Start again", state="normal")
        self.foot_note.configure(text=why)

    def _save_settings(self):
        s = self.settings
        s["sgdb_key"] = self.key_var.get().strip()
        for k in self.v:
            s[k] = self.v[k].get()
        s["quality"] = self.v_quality.get()
        s["length"] = int(self.v_length.get().split()[0])
        s["groups"] = sorted(g for g, v in self.v_groups.items() if v.get())
        s["place"] = self.v_place.get()
        s.save()


def _indicator(kind: str, state: str, size: int, gap: int, c: dict):
    """One check box / radio picture (drawn 4x, smoothed), with `gap` px of space after it."""
    import base64
    import io
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    from . import carts
    carts.init()
    import pygame

    def rgb(h):
        return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
    k = 4
    s = size * k
    on, dis = state.startswith("on"), state.endswith("dis")
    accent, edge = rgb(c["accent"]), rgb(c["fg"] if not dis else c["dim"])
    if dis:
        accent = tuple(int(v * 0.55 + b * 0.45) for v, b in zip(accent, rgb(c["panel"])))
    ink = rgb(c["button_fg"]) if c["button_fg"] != c["fg"] else (24, 24, 30)
    big = pygame.Surface((s, s), pygame.SRCALPHA)
    line = max(2, s // 11)
    if kind == "check":
        r = pygame.Rect(line // 2, line // 2, s - line, s - line)
        if on:
            pygame.draw.rect(big, accent, r, border_radius=s // 5)
            pts = [(s * 0.24, s * 0.52), (s * 0.43, s * 0.71), (s * 0.77, s * 0.31)]
            pygame.draw.lines(big, ink, False, pts, max(3, s // 7))
        else:
            pygame.draw.rect(big, rgb(c["field"]), r, border_radius=s // 5)
            pygame.draw.rect(big, edge, r, line, border_radius=s // 5)
    else:
        mid, rad = s // 2, s // 2 - line // 2
        if on:
            pygame.draw.circle(big, accent, (mid, mid), rad)
            pygame.draw.circle(big, ink, (mid, mid), int(rad * 0.42))
        else:
            pygame.draw.circle(big, rgb(c["field"]), (mid, mid), rad)
            pygame.draw.circle(big, edge, (mid, mid), rad, line)
    small = pygame.transform.smoothscale(big, (size, size))
    out = pygame.Surface((size + gap, size), pygame.SRCALPHA)
    out.blit(small, (0, 0))
    buf = io.BytesIO()
    pygame.image.save(out, buf, "indicator.png")
    return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))


# More accounts, typed by the user only, saved to the place's accounts.json (CartShelf's own Accounts screen uses the same
# file): TheGamesDB's key and, while this helper has no developer access of its own, the user's own ScreenScraper
# developer details. Shown in place on Accounts & place (owner's click rule, 2026-11-28; was a window of its own).
MORE_FIELDS = (("ss_devid", "ScreenScraper dev ID", False),
               ("ss_devpassword", "ScreenScraper dev password", True),
               ("tgdb_key", "TheGamesDB key", True))


DWMWA_USE_IMMERSIVE_DARK_MODE = 20      # Windows 10 20H1+ (19 on 1809 - 1909)
DWMWA_CAPTION_COLOR = 35                # Windows 11 (build 22000+)


def title_bar_plan(build: int, high_contrast: bool, dark: bool, colour: str) -> list:
    """The DwmSetWindowAttribute calls for a dark title bar: (attribute, value) pairs. None on a
    light look, in high-contrast mode (the user's colours win) or before Windows 10 1809."""
    if not dark or high_contrast or build < 17763:
        return []
    plan = [(DWMWA_USE_IMMERSIVE_DARK_MODE if build >= 18985 else 19, 1)]
    if build >= 22000:
        r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
        plan.append((DWMWA_CAPTION_COLOR, r | g << 8 | b << 16))      # COLORREF 0x00BBGGRR
    return plan


def dark_title_bar(root, colour: str, dark: bool = True, api=None) -> list:
    """Owner, 2026-11-22: a dark title bar to match the dark window. Never fails: any error just
    leaves Windows' own title bar. Returns the attributes it set (tests)."""
    if sys.platform != "win32" and api is None:
        return []
    try:
        import ctypes
        from ctypes import wintypes
        api = api or _WinApi()
        plan = title_bar_plan(api.build(), api.high_contrast(), dark, colour)
        if not plan:
            return []
        root.update_idletasks()
        hwnd = api.hwnd(root)
        done = []
        for attr, value in plan:
            v = ctypes.c_int(value)
            if api.set(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v)) == 0:
                done.append(attr)
            elif attr == DWMWA_USE_IMMERSIVE_DARK_MODE:      # an older build: the earlier number
                if api.set(hwnd, 19, ctypes.byref(v), ctypes.sizeof(v)) == 0:
                    done.append(19)
        return done
    except Exception:
        return []


class _WinApi:
    def build(self) -> int:
        import sys as _sys
        return _sys.getwindowsversion().build

    def high_contrast(self) -> bool:
        import ctypes
        from ctypes import wintypes

        class HIGHCONTRAST(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwFlags", wintypes.DWORD), ("lpszDefaultScheme", wintypes.LPWSTR)]
        hc = HIGHCONTRAST(ctypes.sizeof(HIGHCONTRAST), 0, None)
        ok = ctypes.windll.user32.SystemParametersInfoW(0x42, ctypes.sizeof(hc), ctypes.byref(hc), 0)
        return bool(ok and hc.dwFlags & 0x1)          # SPI_GETHIGHCONTRAST, HCF_HIGHCONTRASTON

    def hwnd(self, root):
        import ctypes
        return ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()

    def set(self, hwnd, attr, ref, size) -> int:
        import ctypes
        return ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ref, size)


def dpi_aware():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


def run(look: str | None = None) -> int:
    dpi_aware()
    app_id()
    root = tk.Tk()
    Window(root, look=look)
    root.mainloop()
    return 0
