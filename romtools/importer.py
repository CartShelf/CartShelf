"""Import plans: what WOULD happen, shown in full before anything is done; then doing it.

Rules (owner's, 2026-11-21):
  * COPY, never move, games into <target>/roms/<system>/. The source stays as it is.
  * Never overwrite: a file already at the destination is skipped (and said so).
  * Never delete. Duplicates only go to <library>/to-remove/<same path>, and only the ones the owner
    ticks; that's a move inside the same drive (refused across drives, which would need a delete).
  * Every copy is written as "<name>.part", read back and its SHA-256 compared with the source's,
    then renamed. A log (IMPORTED-<date>.txt / MOVED-<date>.txt) is written next to roms\\ or to-remove\\.
  * Copies run at the lowest CPU and disk priority (lowprio.background) with short rests.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from cartshelf.systems import BY_ID

from . import identify, lowprio, scan

CHUNK = 1 << 20
REST = 0.01
MARGIN = 1.05          # need 5 % more free space than the plan copies


@dataclass
class Action:
    kind: str              # "copy" | "unzip" | "m3u" | "to-remove" | "skip"
    src: str = ""
    dst: str = ""
    size: int = 0
    note: str = ""
    member: str = ""       # unzip: the file inside the archive
    text: str = ""         # m3u: its contents
    status: str = ""       # after running: "done" | "skipped: ..." | "failed: ..."

    def describe(self) -> str:
        name = os.path.basename(self.dst or self.src)
        if self.kind == "copy":
            return f"Copy {os.path.basename(self.src)} -> {self.dst}"
        if self.kind == "unzip":
            return f"Unzip {self.member} from {os.path.basename(self.src)} -> {self.dst}"
        if self.kind == "m3u":
            return f"Write {self.dst} ({self.text.count(chr(10))} discs)"
        if self.kind == "to-remove":
            return f"Move {self.src} -> {self.dst}"
        return f"Skip {name}: {self.note}"


@dataclass
class Plan:
    target: str
    roms: str
    actions: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    blocked: str = ""          # why it can't run at all

    @property
    def todo(self) -> list:
        return [a for a in self.actions if a.kind != "skip"]

    @property
    def bytes(self) -> int:
        return sum(a.size for a in self.todo if a.kind in ("copy", "unzip"))


def target_roms(target) -> Path | None:
    """The roms folder of a target: <target>/roms, or the target itself if it is a roms folder."""
    t = Path(target)
    if (t / "roms").is_dir():
        return t / "roms"
    if t.name.lower() == "roms" and t.is_dir():
        return t
    return None


def looks_like_card(target) -> bool:
    """A drive's top folder (not C:) with roms\\ and system\\: very likely the SP's SD card."""
    t = Path(target).resolve()
    drive = os.path.splitdrive(str(t))[0].upper()
    system_drive = (os.environ.get("SystemDrive") or "C:").upper()
    root = Path(drive + "\\") if drive else None
    return bool(drive and drive != system_drive and root and (root / "roms").is_dir() and (root / "system").is_dir())


def _reserve(dst: Path, taken: set) -> str:
    """"" if dst can be written, else why not."""
    key = os.path.normcase(str(dst))
    if key in taken:
        return "another planned file has this name"
    if dst.exists() or dst.with_name(dst.name + ".part").exists():
        return "already there (never overwritten)"
    taken.add(key)
    return ""


def _game_files(e) -> list:
    """(source path, path relative to the game's folder) for an entry and the files it needs."""
    src = Path(e.path)
    files = [(src, src.name)]
    if e.ext in (".cue", ".gdi"):
        for p in e.parts:
            if (src.parent / p).is_file():
                files.append((src.parent / p, p.replace("\\", "/")))
    return files


def plan_import(entries, target, unzip: bool = False, m3u_sets=(), keep_folder_for=("dreamcast",)) -> Plan:
    """entries: scan.Entry games to bring in. unzip: unpack single-game .zip / .7z files.
    m3u_sets: checks.Problem.m3u dicts whose discs are among the entries (an .m3u is written)."""
    roms = target_roms(target)
    plan = Plan(str(target), str(roms) if roms else "")
    if roms is None:
        plan.blocked = f"{target} has no roms folder. Pick the folder that has roms\\ in it (or a roms folder)."
        return plan
    taken: set = set()
    placed: dict = {}            # source path -> destination (for .m3u lines)
    for e in entries:
        sysdef = BY_ID.get(e.system)
        if sysdef is None:
            plan.actions.append(Action("skip", e.path, note="system not known: pick it by hand"))
            continue
        dst_dir = roms / sysdef.id
        folders = e.rel.split("/")[:-1]
        if e.system in keep_folder_for and folders and folders[-1].lower() not in identify.FOLDER_ALIASES:
            dst_dir = dst_dir / folders[-1]     # e.g. a Dreamcast .gdi game in its own folder
        if unzip and e.archive and e.inner and len([m for m in e.members if identify.ext_of(m[0]) not in identify.NOT_GAMES]) == 1:
            if e.archive == "7z" and not identify.seven_zip():
                plan.warnings.append(f"{os.path.basename(e.path)}: 7-Zip isn't installed, so it is copied as it is.")
            else:
                inner_name = os.path.basename(e.inner.replace("\\", "/"))
                dst = dst_dir / inner_name
                why = _reserve(dst, taken)
                size = next((m[1] for m in e.members if m[0] == e.inner), 0)
                plan.actions.append(Action("skip", e.path, str(dst), note=why) if why else
                                    Action("unzip", e.path, str(dst), size, member=e.inner))
                placed[os.path.normcase(e.path)] = str(dst)
                continue
        for src, rel in _game_files(e):
            dst = dst_dir / rel
            why = _reserve(dst, taken)
            try:
                size = src.stat().st_size
            except OSError as exc:
                plan.actions.append(Action("skip", str(src), str(dst), note=f"can't read: {exc}"))
                continue
            plan.actions.append(Action("skip", str(src), str(dst), note=why) if why else
                                Action("copy", str(src), str(dst), size))
            placed[os.path.normcase(str(src))] = str(dst)
        if e.missing:
            plan.warnings.append(f"{os.path.basename(e.path)} is missing: " + "; ".join(e.missing))
    for s in m3u_sets:
        discs = [os.path.join(s["folder"], d) for d in s["discs"]]
        dsts = [placed.get(os.path.normcase(d)) for d in discs]
        if not all(dsts):
            continue
        folder = Path(dsts[0]).parent
        if any(Path(d).parent != folder for d in dsts):
            plan.warnings.append(f"{s['name']}: discs land in different folders, no .m3u written.")
            continue
        dst = folder / s["name"]
        why = _reserve(dst, taken)
        text = "".join(Path(d).name + "\n" for d in dsts)
        plan.actions.append(Action("skip", "", str(dst), note=why) if why else Action("m3u", "", str(dst), len(text), text=text))
    _space(plan, roms)
    if looks_like_card(target):
        plan.warnings.insert(0, "This looks like the SP's SD card. The owner's rule: writes to the card go "
                                "through the SP operator (ask the manager first).")
    return plan


def plan_m3u(problems) -> Plan:
    """.m3u files for multi-disc games already in a library (written next to the discs)."""
    plan = Plan("", "")
    taken: set = set()
    for p in problems:
        if not p.m3u:
            continue
        dst = Path(p.m3u["folder"]) / p.m3u["name"]
        why = _reserve(dst, taken)
        text = "".join(d + "\n" for d in p.m3u["discs"])
        plan.actions.append(Action("skip", "", str(dst), note=why) if why else Action("m3u", "", str(dst), len(text), text=text))
    return plan


def plan_to_remove(paths, library_root) -> Plan:
    """Move the ticked files to <library>/to-remove/<their path below the library>. Same drive only."""
    root = Path(library_root)
    roms, base = scan.layout(root)
    dest_root = base / "to-remove"
    plan = Plan(str(root), str(roms))
    taken: set = set()
    for p in paths:
        src = Path(p)
        try:
            rel = src.resolve().relative_to(base.resolve())
        except ValueError:
            plan.actions.append(Action("skip", str(src), note="not inside the library"))
            continue
        dst = dest_root / rel
        if os.path.splitdrive(str(src.resolve()))[0].upper() != os.path.splitdrive(str(dest_root.resolve()))[0].upper():
            plan.actions.append(Action("skip", str(src), str(dst), note="different drive (a move would need a delete)"))
            continue
        why = _reserve(dst, taken)
        if not src.is_file():
            why = "not there any more"
        try:
            size = src.stat().st_size
        except OSError:
            size = 0
        plan.actions.append(Action("skip", str(src), str(dst), note=why) if why else Action("to-remove", str(src), str(dst), size))
        if not why and src.suffix.lower() in (".cue", ".gdi"):
            text = identify.read_text(src)
            for part in (identify.cue_files(text) if src.suffix.lower() == ".cue" else identify.gdi_files(text)):
                ps = src.parent / part
                if ps.is_file():
                    pd = dest_root / ps.resolve().relative_to(base.resolve())
                    w = _reserve(pd, taken)
                    plan.actions.append(Action("skip", str(ps), str(pd), note=w) if w else
                                        Action("to-remove", str(ps), str(pd), ps.stat().st_size))
    return plan


def _space(plan: Plan, roms: Path) -> None:
    try:
        free = shutil.disk_usage(roms).free
    except OSError:
        return
    need = plan.bytes
    if need * MARGIN > free:
        plan.blocked = f"Not enough free space: needs {mb(need)}, {mb(free)} free on {roms.drive or roms}."


def mb(n: int) -> str:
    if n >= 1 << 30:
        return f"{n / (1 << 30):.1f} GB"
    return f"{n / (1 << 20):.1f} MB"


# -- doing it ---------------------------------------------------------------------------------------

class Runner(threading.Thread):
    """Runs a plan in the background. done / total actions, current name, lines for the log."""

    def __init__(self, plan: Plan, log_dir=None, log_name="IMPORTED"):
        super().__init__(daemon=True, name="romtools-import")
        self.plan = plan
        self.done = 0
        self.total = len(plan.todo)
        self.current = ""
        self.cancelled = False
        self.lines: list = []
        self.log_dir = Path(log_dir) if log_dir else None
        self.log_name = log_name
        self.log_path = ""

    def cancel(self):
        self.cancelled = True

    def run(self):
        if self.plan.blocked:
            return
        with lowprio.background():
            for a in self.plan.todo:
                if self.cancelled:
                    a.status = "skipped: stopped"
                    continue
                self.current = os.path.basename(a.dst or a.src)
                try:
                    run_action(a, lambda: self.cancelled)
                except Exception as exc:     # one failure never stops the rest
                    a.status = f"failed: {exc}"
                self.lines.append(f"{a.status:10} {a.describe()}")
                self.done += 1
        self.current = ""
        self._write_log()

    def _write_log(self):
        if not self.log_dir or not self.lines:
            return
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            path = self.log_dir / f"{self.log_name}-{time.strftime('%Y-%m-%d')}.txt"
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"# CartShelf ROM Tools, {time.strftime('%Y-%m-%d %H:%M')}\n")
                for line in self.lines:
                    f.write(line + "\n")
            self.log_path = str(path)
        except OSError:
            pass


def _sha_of(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(CHUNK), b""):
            h.update(b)
            if REST:
                time.sleep(REST)
    return h.hexdigest()


def _write_stream(read, dst: Path, cancelled) -> str:
    """Writes chunks from read() to dst.part; returns their SHA-256. Raises on cancel."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(dst.name + ".part")
    h = hashlib.sha256()
    try:
        with open(part, "xb") as out:
            while True:
                if cancelled():
                    raise InterruptedError("stopped")
                b = read(CHUNK)
                if not b:
                    break
                h.update(b)
                out.write(b)
                if REST:
                    time.sleep(REST)
            out.flush()
            os.fsync(out.fileno())
    except BaseException:
        try:
            part.unlink()       # only ever our own half-written .part file
        except OSError:
            pass
        raise
    return h.hexdigest()


def _finish(dst: Path, want: str) -> str:
    part = dst.with_name(dst.name + ".part")
    got = _sha_of(part)
    if got != want:
        part.unlink()
        return "failed: the copy read back differently (removed the .part file)"
    if dst.exists():
        part.unlink()
        return "skipped: a file appeared at the destination meanwhile"
    from cartshelf import safe_fs
    safe_fs.replace(part, dst)   # retried: Windows may hold the file a moment
    return "done"


def run_action(a: Action, cancelled=lambda: False) -> None:
    if a.kind == "copy":
        src, dst = Path(a.src), Path(a.dst)
        if dst.exists():
            a.status = "skipped: already there"
            return
        with open(src, "rb") as f:
            sha = _write_stream(f.read, dst, cancelled)
        a.status = _finish(dst, sha)
        if a.status == "done":
            try:
                shutil.copystat(src, dst)
            except OSError:
                pass
    elif a.kind == "unzip":
        dst = Path(a.dst)
        if dst.exists():
            a.status = "skipped: already there"
            return
        if zipfile.is_zipfile(a.src):
            with zipfile.ZipFile(a.src) as z, z.open(a.member) as f:
                sha = _write_stream(f.read, dst, cancelled)
        else:
            exe = identify.seven_zip()
            if not exe:
                a.status = "failed: 7-Zip not installed"
                return
            proc = subprocess.Popen([exe, "e", "-so", a.src, a.member], stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL,
                                    creationflags=(identify.NO_WINDOW | identify.BELOW_NORMAL) if sys.platform == "win32" else 0)
            try:
                sha = _write_stream(proc.stdout.read, dst, cancelled)
            finally:
                proc.stdout.close()
                code = proc.wait()
            if code != 0:
                Path(str(dst) + ".part").unlink(missing_ok=True)
                a.status = f"failed: 7-Zip exit code {code}"
                return
        a.status = _finish(dst, sha)
    elif a.kind == "m3u":
        dst = Path(a.dst)
        if dst.exists():
            a.status = "skipped: already there"
            return
        dst.parent.mkdir(parents=True, exist_ok=True)
        with open(dst, "x", encoding="utf-8", newline="\n") as f:
            f.write(a.text)
        a.status = "done"
    elif a.kind == "to-remove":
        src, dst = Path(a.src), Path(a.dst)
        if dst.exists():
            a.status = "skipped: already in to-remove"
            return
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.rename(src, dst)          # same drive only (checked when planning): never a copy + delete
        a.status = "done"
    else:
        a.status = "skipped: " + a.note
