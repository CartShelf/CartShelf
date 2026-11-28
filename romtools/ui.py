"""ROM Tools' window (tkinter), in the Scrape Helper's look (scrapehelper.ui.LOOKS, its styles and
card frames are reused as they are; scrapehelper/ is only imported, never changed).

Left: 1 the library, 2 a folder of new games (optional), 3 checks + Scan, 4 actions.
Right: one row per problem; tick rows (click the first column, or Space) for Import / to-remove /
.m3u; double-click a row for its full text and files.
Every action opens a preview of exactly what would happen, and does nothing until "Go" is pressed.
"""
from __future__ import annotations

import os
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from scrapehelper import cards as shcards
from scrapehelper import ui as shui

from . import VERSION, checks, dats, hashing, importer, lowprio, report, scan, store

FILTERS = (("All", None), ("To fix", "fix"), ("To check", "check"), ("Good to know", "info"),
           ("New games to import", "new"), ("Duplicates", "dup"), ("Wrong folder", "wrong-folder"),
           ("Formats", "format"), ("Multi-disc", "multi-disc"), ("BIOS", "bios"), ("No art", "no-art"))
DUP_KINDS = ("zip-and-plain", "same-file", "versions")
TICK, UNTICK = "\u2611", "\u2610"


class Window:
    _style = shui.Window._style          # the Scrape Helper's look, reused
    _card = shui.Window._card

    def __init__(self, root: tk.Tk, settings: store.Settings | None = None, look: str | None = None):
        self.root = root
        self.settings = settings or store.Settings()
        self.look = look or self.settings["look"]
        if self.look not in shui.LOOKS:
            self.look = "shelf"
        self.c = shui.LOOKS[self.look]
        self.libs: list = []
        self.lib_scan = self.src_scan = None
        self.result: checks.Result | None = None
        self.hashes: dict = {}
        self.rows: dict = {}           # tree iid -> Problem
        self.ticked: set = set()
        self.worker = None
        self.job = None                # the running HashJob (pause / stop)
        self.status_text = "Ready"
        self.progress = (0, 1)
        self.cancel_flag = False
        root.title("CartShelf ROM Tools")
        root.configure(bg=self.c["bg"])
        self.k = max(1.0, root.winfo_fpixels("1i") / 96)
        root.minsize(self.px(1040), self.px(720))
        root.geometry(f"{self.px(1120)}x{self.px(760)}")
        self._style()
        self._build()
        self.refresh_libs()
        self._tick()

    def px(self, n):
        return int(n * self.k)

    # -- layout -------------------------------------------------------------------------------
    def _build(self):
        c = self.c
        top = ttk.Frame(self.root, style="Bg.TFrame", padding=(18, 14, 18, 6))
        top.pack(fill="x")
        self._logo = shui._logo_image(c["bg"])
        if self._logo:
            ttk.Label(top, image=self._logo, style="Bg.TLabel").pack(side="left", padx=(0, 12))
        words = ttk.Frame(top, style="Bg.TFrame")
        words.pack(side="left")
        ttk.Label(words, text="ROM Tools", style="Title.TLabel").pack(anchor="w")
        ttk.Label(words, text="Check your games and bring new ones into Knulli's folders. Never downloads, "
                  "never deletes.", style="Sub.TLabel").pack(anchor="w")
        ttk.Label(top, text=f"v{VERSION}", style="Sub.TLabel").pack(side="right", anchor="n")

        body = ttk.Frame(self.root, style="Bg.TFrame", padding=(18, 6, 18, 14))
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body, style="Bg.TFrame", width=self.px(390))
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        right = ttk.Frame(body, style="Bg.TFrame")
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))

        f = self._card(left, "1", "Your library")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x")
        self.lib_var = tk.StringVar()
        self.lib_box = ttk.Combobox(row, textvariable=self.lib_var, state="readonly", width=18)
        self.lib_box.pack(side="left", fill="x", expand=True)
        self.lib_box.bind("<<ComboboxSelected>>", lambda e: self._update())
        ttk.Button(row, text="Find", width=6, command=self.refresh_libs).pack(side="left", padx=(6, 0))
        ttk.Button(row, text="Folder...", command=self.pick_lib).pack(side="left", padx=(6, 0))
        ttk.Label(f, text="The SD card in the PC, a copy of it, or a roms folder (e.g. C:\\Emulation\\roms).",
                  style="Dim.TLabel", wraplength=self.px(350), justify="left").pack(anchor="w", pady=(6, 0))

        f = self._card(left, "2", "New games to bring in (optional)")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x")
        self.src_var = tk.StringVar(value=self.settings["source"])
        ttk.Entry(row, textvariable=self.src_var, state="readonly", width=20).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Folder...", command=self.pick_src).pack(side="left", padx=(6, 0))
        ttk.Button(row, text="Clear", width=6, command=lambda: (self.src_var.set(""), self._update())).pack(side="left", padx=(6, 0))

        f = self._card(left, "3", "Check")
        self.hash_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="Hash files and compare with my DAT files (slow)", variable=self.hash_var,
                        command=self._update).pack(anchor="w")
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=(4, 0))
        ttk.Button(row, text="DAT folder...", command=self.pick_dats).pack(side="left")
        self.dat_info = ttk.Label(row, text="", style="Dim.TLabel")
        self.dat_info.pack(side="left", padx=(8, 0))
        ttk.Label(f, text="Only your own No-Intro / Redump DAT files. Hashing runs at the lowest priority, "
                  "one file at a time, and only reads each file once.", style="Dim.TLabel",
                  wraplength=self.px(350), justify="left").pack(anchor="w", pady=(4, 0))
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=(10, 0))
        self.go = ttk.Button(row, text="Scan", style="Go.TButton", command=self.start)
        self.go.pack(side="left")
        self.pause = ttk.Button(row, text="Pause", command=self.toggle_pause, state="disabled")
        self.pause.pack(side="left", padx=(8, 0))
        self.stop = ttk.Button(row, text="Stop", command=self.cancel, state="disabled")
        self.stop.pack(side="left", padx=(8, 0))

        f = self._card(left, "4", "Do something (shows a preview first)")
        grid = ttk.Frame(f, style="Card.TFrame")
        grid.pack(fill="x")
        self.act = {}
        for i, (key, text, cmd) in enumerate((
                ("import", "Import ticked...", self.do_import),
                ("remove", "Ticked to to-remove...", self.do_to_remove),
                ("m3u", "Make .m3u files...", self.do_m3u),
                ("report", "Report + picture", self.do_report),
                ("scrape", "Save scrape list", self.do_scrape_list),
                ("tickall", "Tick suggested", self.tick_suggested))):
            b = ttk.Button(grid, text=text, command=cmd)
            b.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0 if i % 2 == 0 else 6, 0), pady=3)
            self.act[key] = b
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        f = ttk.Frame(right, style="Card.TFrame", padding=(14, 10, 14, 12))
        f.pack(fill="both", expand=True)
        head = ttk.Frame(f, style="Card.TFrame")
        head.pack(fill="x")
        ttk.Label(head, text="Results", style="Head.TLabel").pack(side="left")
        self.filter_var = tk.StringVar(value=FILTERS[0][0])
        fb = ttk.Combobox(head, textvariable=self.filter_var, state="readonly", width=18,
                          values=[n for n, _ in FILTERS])
        fb.pack(side="left", padx=(12, 0))
        fb.bind("<<ComboboxSelected>>", lambda e: self.fill())
        self.status = ttk.Label(head, text="Ready", style="Dim.TLabel")
        self.status.pack(side="right")
        self.bar = ttk.Progressbar(f, mode="determinate", maximum=1)
        self.bar.pack(fill="x", pady=(8, 8))
        cols = ("tick", "sys", "item", "problem", "detail")
        wrap = ttk.Frame(f, style="Card.TFrame")
        wrap.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="extended")
        for col, text, w, stretch in (("tick", "", 28, False), ("sys", "System", 60, False), ("item", "Game / file", 230, True),
                                      ("problem", "What", 190, False), ("detail", "Details", 320, True)):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=self.px(w), anchor="w", stretch=stretch)
        for sev in checks.SEVERITY:
            self.tree.tag_configure(sev, foreground={"fix": "#e06250", "check": c["accent"], "info": c["fg"]}[sev])
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.bind("<Button-1>", self._click)
        self.tree.bind("<space>", lambda e: self._toggle(self.tree.selection()))
        self.tree.bind("<Double-1>", self.show_row)
        self.foot = ttk.Label(f, text="Tick a row (first column) to import it or move it to to-remove. "
                              "Double-click for the full text.", style="Dim.TLabel")
        self.foot.pack(anchor="w", pady=(6, 0))

    # -- folders ------------------------------------------------------------------------------
    def refresh_libs(self):
        found = [str(c.root) for c in shcards.find_cards()]
        for p in (self.settings["library"], r"C:\Emulation\roms"):
            if p and Path(p).is_dir() and os.path.normcase(p) not in map(os.path.normcase, found):
                found.append(p)
        self.libs = found
        self.lib_box["values"] = found
        want = self.settings["library"]
        idx = next((i for i, p in enumerate(found) if os.path.normcase(p) == os.path.normcase(want or "")), 0)
        if found:
            self.lib_box.current(idx)
        self._update()

    def pick_lib(self):
        d = filedialog.askdirectory(title="The library: a card, a copy of one, or a roms folder")
        if d:
            d = str(Path(d))
            if os.path.normcase(d) not in map(os.path.normcase, self.libs):
                self.libs.append(d)
                self.lib_box["values"] = self.libs
            self.lib_box.current([os.path.normcase(x) for x in self.libs].index(os.path.normcase(d)))
            self._update()

    def pick_src(self):
        d = filedialog.askdirectory(title="A folder of games to bring in")
        if d:
            self.src_var.set(str(Path(d)))
            self._update()

    def pick_dats(self):
        d = filedialog.askdirectory(title="The folder with your DAT files")
        if d:
            self.settings["dats"] = str(Path(d))
            self.settings.save()
            self._update()

    def library(self) -> str:
        return self.lib_var.get()

    # -- state --------------------------------------------------------------------------------
    def busy(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    def _update(self):
        busy = self.busy()
        dat = self.settings["dats"]
        self.dat_info.configure(text=(Path(dat).name if dat else "none picked"))
        self.go.configure(state="disabled" if busy or not (self.library() or self.src_var.get()) else "normal")
        self.stop.configure(state="normal" if busy else "disabled")
        self.pause.configure(state="normal" if busy and self.job else "disabled",
                             text="Resume" if self.job and self.job.paused else "Pause")
        have = self.result is not None and not busy
        for k, b in self.act.items():
            b.configure(state="normal" if have else "disabled")

    def _set(self, text, done=None, total=None):
        self.status_text = text
        if done is not None:
            self.progress = (done, max(1, total or 1))

    # -- scanning -----------------------------------------------------------------------------
    def start(self):
        lib, src = self.library(), self.src_var.get()
        self.settings["library"], self.settings["source"] = lib, src
        self.settings.save()
        self.cancel_flag = False
        want_hash = self.hash_var.get()
        dat_dir = self.settings["dats"]

        def work():
            cache = scan.Cache()
            ls = ss = None
            if lib:
                self._set("Listing the library...", 0, 1)
                ls = scan.scan(lib, "library", cache, lambda n, cur: self._set(f"Library: {n} files  {cur[:40]}"),
                               lambda: self.cancel_flag)
            if src and not self.cancel_flag:
                self._set("Listing new games...")
                ss = scan.scan(src, "source", cache, lambda n, cur: self._set(f"New games: {n} files  {cur[:40]}"),
                               lambda: self.cancel_flag)
            d = None
            if want_hash and not self.cancel_flag:
                d = dats.load(dat_dir) if dat_dir else None
                todo = [e for s in (ls, ss) if s for e in s.entries if e.system != "ports" and e.ext not in (".cue", ".gdi", ".m3u")]
                self.job = hashing.HashJob(todo)
                self.job.start()
                while self.job.is_alive():
                    self._set(("Paused: " if self.job.paused else "Hashing (low priority): ") +
                              f"{self.job.done} / {len(todo)}  {self.job.current[:36]}", self.job.done, len(todo))
                    self.job.join(0.25)
                self.hashes = self.job.results
                self.job = None
            self._set("Checking...")
            res = checks.analyse(ls, ss, d, self.hashes)
            if d is not None and not d:
                res.notes.append("No DAT files found in the DAT folder: hashes were made but not compared.")
            self.lib_scan, self.src_scan, self.result = ls, ss, res
            n = sum(s.read for s in (ls, ss) if s)
            secs = sum(s.seconds for s in (ls, ss) if s)
            self._set(("Stopped. " if self.cancel_flag else "") +
                      f"{len(res.problems)} rows. Read {n} new or changed files in {secs:.1f} s", 1, 1)
        self.result = None
        self.tree.delete(*self.tree.get_children())
        self.worker = threading.Thread(target=work, daemon=True, name="romtools-scan")
        self.worker.start()
        self._update()

    def cancel(self):
        self.cancel_flag = True
        if self.job:
            self.job.cancel()

    def toggle_pause(self):
        if self.job:
            self.job.pause(not self.job.paused)
            self._update()

    def _tick(self):
        self.status.configure(text=self.status_text)
        self.bar.configure(maximum=self.progress[1], value=self.progress[0])
        if self.worker is not None and not self.worker.is_alive():
            self.worker = None
            self.ticked.clear()
            self.fill()
            self._update()
        elif self.job is not None:
            self._update()
        self.root.after(200, self._tick)

    # -- results ------------------------------------------------------------------------------
    def _shown(self, p) -> bool:
        want = dict(FILTERS).get(self.filter_var.get())
        if want is None:
            return True
        if want in checks.SEVERITY:
            return p.severity == want
        if want == "dup":
            return p.kind in DUP_KINDS
        return p.kind == want

    def fill(self):
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        if not self.result:
            return
        for i, p in enumerate(self.result.by_severity()):
            if not self._shown(p):
                continue
            iid = f"p{i}"
            self.rows[iid] = p
            tick = (TICK if iid in self.ticked else UNTICK) if self._tickable(p) else ""
            self.tree.insert("", "end", iid=iid, tags=(p.severity,),
                             values=(tick, checks.identify.system_name(p.system) if p.system else "", p.title, p.label,
                                     p.detail.replace("\n", " ")))
        self.foot.configure(text=f"{len(self.rows)} shown. Tick a row (first column) to import it or move its extra "
                                 "copies to to-remove. Double-click for the full text.")

    @staticmethod
    def _tickable(p) -> bool:
        return p.kind in ("new", "wrong-folder") or bool(p.extra) or bool(p.m3u)

    def _click(self, event):
        if self.tree.identify_column(event.x) == "#1" and self.tree.identify_region(event.x, event.y) == "cell":
            self._toggle([self.tree.identify_row(event.y)])
            return "break"

    def _toggle(self, iids):
        for iid in iids:
            p = self.rows.get(iid)
            if not p or not self._tickable(p):
                continue
            self.ticked.symmetric_difference_update({iid})
            self.tree.set(iid, "tick", TICK if iid in self.ticked else UNTICK)

    def tick_suggested(self):
        """Ticks every new game and every duplicate with a clear suggestion (zip + unzipped, same file)."""
        for iid, p in self.rows.items():
            if p.kind in ("new", "zip-and-plain", "same-file") and self._tickable(p):
                self.ticked.add(iid)
                self.tree.set(iid, "tick", TICK)

    def show_row(self, _e=None):
        sel = self.tree.selection()
        p = self.rows.get(sel[0]) if sel else None
        if not p:
            return
        files = "\n".join(p.paths[:12]) + ("\n..." if len(p.paths) > 12 else "")
        extra = ("\n\nSuggested for to-remove:\n" + "\n".join(p.extra)) if p.extra else ""
        if messagebox.askyesno(p.label, f"{p.title}\n\n{p.detail}\n\n{files}{extra}\n\nShow the first file in Explorer?",
                               parent=self.root) and p.paths:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(p.paths[0])])  # noqa: S603,S607

    def ticked_problems(self) -> list:
        return [p for i, p in self.rows.items() if i in self.ticked]

    # -- actions ------------------------------------------------------------------------------
    def _entries(self, paths):
        by = {os.path.normcase(e.path): e for s in (self.lib_scan, self.src_scan) if s for e in s.entries}
        return [by[os.path.normcase(p)] for p in paths if os.path.normcase(p) in by]

    def do_import(self):
        ps = [p for p in self.ticked_problems() if p.kind in ("new", "wrong-folder")]
        if not ps:
            messagebox.showinfo("Import", "Tick some rows under \"New game to import\" (or \"In the wrong system "
                                "folder\") first.", parent=self.root)
            return
        entries = self._entries([x for p in ps for x in p.paths])
        sets = [p.m3u for p in self.result.problems if p.m3u]
        return PlanDialog(self, "Import", entries=entries, m3u_sets=sets)

    def do_to_remove(self):
        if not self.lib_scan:
            messagebox.showinfo("To-remove", "Scan a library first.", parent=self.root)
            return
        paths = [x for p in self.ticked_problems() for x in p.extra]
        if not paths:
            messagebox.showinfo("To-remove", "Tick duplicate rows first (\"Same game zipped and unzipped\", "
                                "\"Same game twice\", \"Several versions\"). Only their extra copies move.", parent=self.root)
            return
        PlanDialog(self, "To-remove", plan=importer.plan_to_remove(paths, self.lib_scan.root),
                   log_dir=Path(scan.layout(Path(self.lib_scan.root))[1]) / "to-remove", log_name="MOVED")

    def do_m3u(self):
        ps = [p for p in self.result.problems if p.m3u and self.lib_scan and p.paths[0].startswith(self.lib_scan.roms)]
        ticked = [p for p in self.ticked_problems() if p.m3u]
        ps = [p for p in ps if p in ticked] or ps
        if not ps:
            messagebox.showinfo(".m3u", "No multi-disc games without an .m3u in the library.", parent=self.root)
            return
        PlanDialog(self, "Make .m3u files", plan=importer.plan_m3u(ps),
                   log_dir=Path(self.lib_scan.roms), log_name="M3U")

    def do_report(self):
        if not self.result:
            return
        self._set("Making the report...")
        res, ls, ss = self.result, self.lib_scan, self.src_scan

        def work():
            got = report.write(res, ls, ss)
            self._set("Report saved" + (f" ({got['note']})" if got["note"] else " with a picture"), 1, 1)
            self.root.after(0, lambda: os.startfile(got["png"] or got["html"]))  # noqa: S606
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()
        self._update()

    def do_scrape_list(self):
        if not self.result or not self.result.no_art:
            messagebox.showinfo("Scrape list", "Every game has art (or no library was scanned).", parent=self.root)
            return
        path = filedialog.asksaveasfilename(title="Save the list of games without art", defaultextension=".txt",
                                            initialfile="no-art.txt", filetypes=[("Text", "*.txt")])
        if path:
            Path(path).write_text("# games without art (system<TAB>path below roms), for the Scrape Helper\n" +
                                  "".join(f"{s}\t{r}\n" for s, r in self.result.no_art), encoding="utf-8")


class PlanDialog:
    """Shows a plan line by line; Go runs it. For Import, the target is asked each time."""

    def __init__(self, win: Window, title, entries=None, m3u_sets=(), plan=None, log_dir=None, log_name="IMPORTED"):
        self.win, self.entries, self.m3u_sets = win, entries, m3u_sets
        self.plan, self.log_dir, self.log_name = plan, log_dir, log_name
        self.runner = None
        c = win.c
        top = self.top = tk.Toplevel(win.root)
        top.title(title)
        top.configure(bg=c["panel"])
        top.transient(win.root)
        top.geometry(f"{win.px(900)}x{win.px(560)}")
        f = ttk.Frame(top, style="Card.TFrame", padding=16)
        f.pack(fill="both", expand=True)
        if entries is not None:
            row = ttk.Frame(f, style="Card.TFrame")
            row.pack(fill="x")
            ttk.Label(row, text="Copy into:").pack(side="left")
            self.target_var = tk.StringVar()
            targets = [p for p in win.settings["targets"] if Path(p).is_dir()]
            self.target_box = ttk.Combobox(row, textvariable=self.target_var, values=targets, state="readonly", width=50)
            self.target_box.pack(side="left", padx=(8, 0), fill="x", expand=True)
            self.target_box.bind("<<ComboboxSelected>>", lambda e: self.replan())
            ttk.Button(row, text="Folder...", command=self.pick_target).pack(side="left", padx=(6, 0))
            opts = ttk.Frame(f, style="Card.TFrame")
            opts.pack(fill="x", pady=(8, 0))
            self.unzip_var = tk.BooleanVar(value=False)
            self.m3u_var = tk.BooleanVar(value=bool(win.settings["m3u"]))
            ttk.Checkbutton(opts, text="Unzip single-game .zip / .7z (PSP, DS, N64 for standalone emulators)",
                            variable=self.unzip_var, command=self.replan).pack(side="left")
            ttk.Checkbutton(opts, text="Make .m3u for multi-disc games", variable=self.m3u_var,
                            command=self.replan).pack(side="left", padx=(14, 0))
            ttk.Label(f, text="Asked every time (owner's choice). Files are copied, never moved; nothing is "
                      "overwritten.", style="Dim.TLabel").pack(anchor="w", pady=(6, 0))
        self.warn = ttk.Label(f, text="", style="Dim.TLabel", foreground="#e06250", wraplength=win.px(860), justify="left")
        self.warn.pack(anchor="w", pady=(6, 0))
        box = ttk.Frame(f, style="Card.TFrame")
        box.pack(fill="both", expand=True, pady=(6, 0))
        self.list = tk.Listbox(box, bg=c["field"], fg=c["fg"], selectbackground=c["line"], borderwidth=0,
                               highlightthickness=0, font=(shui.FONT, 9))
        sb = ttk.Scrollbar(box, orient="vertical", command=self.list.yview)
        self.list.configure(yscrollcommand=sb.set)
        self.list.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        foot = ttk.Frame(f, style="Card.TFrame")
        foot.pack(fill="x", pady=(10, 0))
        self.summary = ttk.Label(foot, text="", style="Dim.TLabel")
        self.summary.pack(side="left")
        ttk.Button(foot, text="Close", command=self.close).pack(side="right")
        self.go = ttk.Button(foot, text="Go", style="Go.TButton", command=self.run, state="disabled")
        self.go.pack(side="right", padx=8)
        self.bar = ttk.Progressbar(f, mode="determinate", maximum=1)
        self.bar.pack(fill="x", pady=(8, 0))
        if plan is not None:
            self.show()
        elif targets:
            self.target_box.current(0)
            self.replan()

    def pick_target(self):
        d = filedialog.askdirectory(title="Copy into: the folder with roms\\ (or a roms folder)", parent=self.top)
        if not d:
            return
        d = str(Path(d))
        vals = [d] + [v for v in self.target_box["values"] if os.path.normcase(v) != os.path.normcase(d)]
        self.target_box["values"] = vals
        self.target_box.current(0)
        self.replan()

    def replan(self):
        t = self.target_var.get()
        if not t:
            return
        self.plan = importer.plan_import(self.entries, t, unzip=self.unzip_var.get(),
                                         m3u_sets=self.m3u_sets if self.m3u_var.get() else ())
        self.log_dir = scan.layout(Path(t))[1] if importer.target_roms(t) else None
        self.show()

    def show(self):
        p = self.plan
        self.list.delete(0, "end")
        base = p.roms or ""
        for a in p.actions:
            line = a.describe()
            if base:
                line = line.replace(base + os.sep, "roms\\")
            self.list.insert("end", ("  " if a.kind != "skip" else "- ") + line)
            if a.kind == "skip":
                self.list.itemconfigure("end", foreground=self.win.c["dim"])
        warns = ([p.blocked] if p.blocked else []) + p.warnings
        self.warn.configure(text="\n".join(warns))
        n = len(p.todo)
        self.summary.configure(text=f"{n} to do, {len(p.actions) - n} skipped, {importer.mb(p.bytes)} to copy")
        self.go.configure(state="normal" if n and not p.blocked and not self.runner else "disabled",
                          text=f"Go ({n})")

    def run(self):
        p = self.plan
        if importer.looks_like_card(p.target or p.roms or "."):
            if not messagebox.askyesno("SD card", "This looks like the SP's SD card. Writes to the card should go "
                                       "through the SP operator / manager. Go anyway?", parent=self.top):
                return
        if self.entries is not None and self.target_var.get():
            t = self.target_var.get()
            self.win.settings["targets"] = [t] + [x for x in self.win.settings["targets"] if os.path.normcase(x) != os.path.normcase(t)][:5]
            self.win.settings["m3u"] = self.m3u_var.get()
            self.win.settings.save()
        self.runner = importer.Runner(p, self.log_dir, self.log_name)
        self.runner.start()
        self.go.configure(state="disabled")
        self._poll()

    def _poll(self):
        r = self.runner
        self.bar.configure(maximum=max(1, r.total), value=r.done)
        self.summary.configure(text=f"{r.done} / {r.total}  {r.current}")
        if r.is_alive():
            self.top.after(200, self._poll)
            return
        self.list.delete(0, "end")
        for a in self.plan.actions:
            self.list.insert("end", f"{(a.status or 'skipped: ' + a.note):24} {a.describe()}")
        ok = sum(1 for a in self.plan.todo if a.status == "done")
        self.summary.configure(text=f"Done: {ok} of {r.total}." + (f" Log: {r.log_path}" if r.log_path else "") +
                                    " Scan again to see the new state.")

    def close(self):
        if self.runner and self.runner.is_alive():
            if not messagebox.askyesno("Stop?", "Stop after the current file?", parent=self.top):
                return
            self.runner.cancel()
        self.top.destroy()


def run(look: str | None = None) -> int:
    lowprio.process()
    shui.dpi_aware()
    root = tk.Tk()
    Window(root, look=look)
    root.mainloop()
    return 0
