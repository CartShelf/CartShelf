"""One crash report file for testers (owner 2026-12-21: "send on Discord very easily one single file ... every single log that we can
that can tell you how to analyze this remotely", on any handheld, not only the RG SP; "make sure it's under 10 MB without Nitro").

`build()` writes one zip, always under BUDGET bytes (Discord's free upload limit is 10 MB), filled by priority:
  1. summary.txt     what crashed, why, the top of the crashing thread's backtrace, device / OS / CartShelf version: enough on its
                     own most of the time (it says when the full core on the card is wanted)
  2. run.json        the run's record (gamelog.py) or CartShelf's own crash facts
  3. backtrace.txt   every thread: pc / lr / frame-pointer chain and likely return addresses from its stack, each as
                     library + offset + nearest symbol, with the library's build id (read from the device's own files)
  4. device.txt      board, OS / firmware and versions, kernel, CPU, memory, storage, GPU / EGL / GLES / SDL libraries, display,
                     input devices, thermal zones, CPU clocks, loaded kernel modules
  5. kernel.txt, CartShelf's fault.log / crash-dmesg.txt
  6. minicore.elf    a small ELF core: the original's notes (every thread's registers, signal info, the file map) and each thread's
                     stack (STACK_BYTES above sp); loads in gdb with the same libraries
  7. output.txt (start + end), port-log.txt, samples.csv, settings (config.json and the emulator settings, private values blanked),
     CartShelf's own logs; the full core only when it fits whole (it stays on the card either way, for when it is asked for)
A part that doesn't fit whole goes in as its end (logs) or is left out (binary), and summary.txt lists what was cut.

Private values never go in: passwords, Wi-Fi keys and names, tokens, account names, the store key, press codes (`blank_text`,
`blank_json`); accounts.json and key files are never read. Standard library only (runs beside a game). Never raises."""
from __future__ import annotations

import glob
import json
import os
import re
import struct
import sys
import time
import zlib

BUDGET = 9_000_000               # bytes: under Discord's 10 MB with room for the zip's own headers
STACK_BYTES = 128 * 1024
STACK_BELOW = 1024
MAX_THREADS = 64
FRAMES = 48
SCAN_WORDS = 32
FOLDER = "crash-logs"

PRIVATE_TEXT = re.compile(r"(?i)\b(password|passwd|passphrase|psk|wpa_?key|token|secret|api[_-]?key|store[_-]?key|access[_-]?key|"
                          r"authorization|ssid|serial(?:no|number)?|devpassword|ssopassword)(\s*[=:]\s*|\s+)(\"[^\"]*\"|'[^']*'|\S+)")
# what tells one handheld from all others, as Knulli's launcher prints it into a game's log (its whole environment, 2026-12-29):
# snum=..., 'snum': '...', any hardware address, any home network address
DEVICE_NAMES = ("snum", "mac_addr", "wifi_mac", "bt_mac", "specialstr")
DEVICE_TEXT = re.compile(r"(?i)\b(" + "|".join(DEVICE_NAMES) + r")(=|['\"]?[ \t]*:[ \t]*)('[^'\n]+'|\"[^\"\n]+\"|[^\s,'\"}]+)")
HARDWARE = re.compile(r"(?i)(?<![0-9a-f:])(?:[0-9a-f]{2}:){5}[0-9a-f]{2}(?![0-9a-f:])")
HOME_NET = re.compile(r"(?<![\d.])(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}(?![\d.])")
PRIVATE_NAME = re.compile(r"(?i)pass|secret|token|psk|code|(^|[._-])key$|^key|api|account|ssid|login|user(name)?$|e-?mail|serial|"
                          r"wifi[0-9]*\.key|store")


# -- private values ------------------------------------------------------------------------------------------------------------------

def blank_text(text: str) -> str:
    """Free text: password=..., psk ..., token: ..., the handheld's serial number and network addresses as ***."""
    text = PRIVATE_TEXT.sub(lambda m: m.group(1) + m.group(2) + "***", text)
    text = DEVICE_TEXT.sub(lambda m: m.group(1) + m.group(2) + "***", text)
    return HOME_NET.sub("***", HARDWARE.sub("***", text))


def blank_conf(text: str) -> str:
    """key=value lines (batocera.conf / knulli.conf / RetroArch cfg): a private-looking key's value as ***."""
    out = []
    for line in text.splitlines():
        name, eq, _value = line.partition("=")
        if eq and not line.lstrip().startswith("#") and PRIVATE_NAME.search(name.strip()):
            out.append(f"{name}=***")
        else:
            out.append(blank_text(line))
    return "\n".join(out) + "\n"


def blank_json(data):
    if isinstance(data, dict):
        return {k: ("***" if isinstance(k, str) and PRIVATE_NAME.search(k) else blank_json(v)) for k, v in data.items()}
    if isinstance(data, list):
        return [blank_json(v) for v in data]
    if isinstance(data, str):
        return blank_text(data)
    return data


# -- device facts -------------------------------------------------------------------------------------------------------------------

def _read(path: str, n: int = 64 * 1024) -> str:
    try:
        with open(path, "rb") as f:
            return f.read(n).decode("utf-8", "replace").replace("\x00", " ").strip()
    except OSError:
        return ""


def device_info(root: str = "/") -> str:
    """Everything about the handheld that helps read a crash from far away, as text (no private values)."""
    j = lambda *p: os.path.join(root, *p)          # noqa: E731
    parts = []

    def section(title, body):
        if body:
            parts.append(f"== {title}\n{body.rstrip()}\n")

    section("board", "\n".join(f"{n}: {_read(j('proc/device-tree', n))}" for n in ("model", "compatible")
                               if _read(j("proc/device-tree", n))))
    osfiles = ["etc/os-release", "usr/share/batocera/batocera.version", "usr/share/batocera/batocera.arch",
               "usr/share/knulli/version", "opt/muos/config/version.txt", "etc/rocknix-release", "etc/version"]
    section("os", "\n".join(f"-- /{p}\n{_read(j(p), 4096)}" for p in osfiles if _read(j(p), 4096)))
    try:
        u = os.uname()
        section("kernel", f"{u.sysname} {u.release} {u.version} {u.machine}\n{_read(j('proc/version'))}\n"
                          f"cmdline: {blank_text(_read(j('proc/cmdline')))}")
    except AttributeError:
        pass
    section("python", sys.version)
    cpu = "\n".join(line for line in _read(j("proc/cpuinfo")).splitlines() if not line.lower().startswith("serial"))
    section("cpu", cpu[:6000])
    freq = []
    for pol in sorted(glob.glob(j("sys/devices/system/cpu/cpufreq/policy*"))):
        vals = {n: _read(os.path.join(pol, n), 512) for n in ("affected_cpus", "scaling_governor", "scaling_min_freq", "scaling_max_freq",
                                                               "cpuinfo_min_freq", "cpuinfo_max_freq", "scaling_available_frequencies")}
        freq.append(os.path.basename(pol) + ": " + " ".join(f"{k}={v}" for k, v in vals.items() if v))
    for dev in sorted(glob.glob(j("sys/class/devfreq/*"))):
        vals = {n: _read(os.path.join(dev, n), 512) for n in ("name", "governor", "cur_freq", "min_freq", "max_freq", "available_frequencies")}
        freq.append(os.path.basename(dev) + ": " + " ".join(f"{k}={v}" for k, v in vals.items() if v))
    section("clocks", "\n".join(freq))
    mem = "\n".join(line for line in _read(j("proc/meminfo")).splitlines()
                    if line.split(":")[0] in ("MemTotal", "MemFree", "MemAvailable", "SwapTotal", "SwapFree", "CmaTotal", "CmaFree"))
    section("memory", mem + "\nswappiness " + _read(j("proc/sys/vm/swappiness")) + "\nzram " +
            " ".join(_read(p) for p in glob.glob(j("sys/block/zram*/disksize"))))
    store = []
    for line in _read(j("proc/mounts")).splitlines():
        f = line.split()
        if len(f) > 3 and (f[1] in ("/", "/userdata", "/boot", "/media", "/mnt/sdcard", "/mnt/mmc", "/storage") or f[1].startswith("/media/")):
            try:
                st = os.statvfs(f[1])
                free = st.f_bavail * st.f_frsize // 1048576
                size = st.f_blocks * st.f_frsize // 1048576
            except OSError:
                free = size = "?"
            store.append(f"{f[1]} {f[2]} {f[0]} size {size} MB free {free} MB ({f[3][:60]})")
    section("storage", "\n".join(store))
    libs = []
    for pat in ("libmali*", "libEGL*", "libGLES*", "libGL.*", "libgbm*", "libSDL2*", "libSDL3*", "libdrm.*", "libvulkan*", "libpanfrost*",
                "libpython3*", "libasound.so*", "libpipewire*", "libpulse.so*", "libc.so*", "libstdc++.so*"):
        for d in ("usr/lib", "usr/lib64", "lib", "usr/lib/aarch64-linux-gnu", "usr/lib/arm-linux-gnueabihf", "usr/lib32", "usr/lib/mali"):
            for p in sorted(glob.glob(j(d, pat))):
                try:
                    target = os.readlink(p) if os.path.islink(p) else ""
                    libs.append(f"/{os.path.relpath(p, root)}" + (f" -> {target}" if target else f" ({os.path.getsize(p)} B)"))
                except OSError:
                    pass
    section("graphics, sound and system libraries", "\n".join(libs[:200]))
    gpu = []
    for p in ("sys/class/misc/mali0/device/gpuinfo", "sys/module/mali_kbase/version", "sys/class/misc/mali0/device/dvfs_period",
              "sys/kernel/debug/mali0/version"):
        if _read(j(p), 512):
            gpu.append(f"/{p}: {_read(j(p), 512)}")
    for drv in sorted(glob.glob(j("sys/class/drm/card*/device/driver"))):
        gpu.append(f"{drv}: {os.path.basename(os.path.realpath(drv))}")
    section("gpu", "\n".join(gpu))
    disp = []
    for fb in sorted(glob.glob(j("sys/class/graphics/fb*"))):
        vals = {n: _read(os.path.join(fb, n), 256) for n in ("name", "virtual_size", "bits_per_pixel", "modes", "mode", "rotate", "pan")}
        disp.append(os.path.basename(fb) + ": " + " ".join(f"{k}={v}" for k, v in vals.items() if v))
    for con in sorted(glob.glob(j("sys/class/drm/card*-*"))):
        vals = {n: _read(os.path.join(con, n), 512).replace("\n", ",") for n in ("status", "enabled", "modes")}
        disp.append(os.path.basename(con) + ": " + " ".join(f"{k}={v}" for k, v in vals.items() if v))
    section("display", "\n".join(disp))
    section("input devices", _read(j("proc/bus/input/devices"), 32 * 1024))
    zones = []
    for z in sorted(glob.glob(j("sys/class/thermal/thermal_zone*"))):
        trips = " ".join(f"{_read(t)}:{_read(t.replace('_temp', '_type'))}" for t in sorted(glob.glob(os.path.join(z, "trip_point_*_temp"))))
        zones.append(f"{os.path.basename(z)} {_read(os.path.join(z, 'type'))} {_read(os.path.join(z, 'temp'))} trips {trips}")
    section("thermal", "\n".join(zones))
    for bat in glob.glob(j("sys/class/power_supply/*")):
        if _read(os.path.join(bat, "type")) == "Battery":
            section("battery", " ".join(f"{n}={_read(os.path.join(bat, n), 64)}" for n in ("capacity", "status", "health", "voltage_now",
                                                                                           "current_now", "temp") if _read(os.path.join(bat, n), 64)))
            break
    section("kernel modules", "\n".join(line.split()[0] for line in _read(j("proc/modules"), 64 * 1024).splitlines() if line))
    section("limits", f"core_pattern {_read(j('proc/sys/kernel/core_pattern'))}\nuptime {_read(j('proc/uptime'))}")
    return "\n".join(parts)


# -- the core file ------------------------------------------------------------------------------------------------------------------

NT_PRSTATUS, NT_PRPSINFO, NT_AUXV = 1, 3, 6
NT_SIGINFO, NT_FILE = 0x53494749, 0x46494C45
EM_ARM, EM_AARCH64, EM_X86_64 = 40, 183, 62
PF_X = 1


class Core:
    """Enough of an ELF core file to read: its class, machine, segments, notes, every thread's registers and the file map."""

    def __init__(self, path: str):
        self.path = path
        self.f = open(path, "rb")
        self.size = os.fstat(self.f.fileno()).st_size
        ident = self.f.read(16)
        if ident[:4] != b"\x7fELF":
            raise ValueError("not an ELF file")
        self.bits = 64 if ident[4] == 2 else 32
        self.end = "<" if ident[5] == 1 else ">"
        e = self.end
        if self.bits == 64:
            (self.type, self.machine, _v, _entry, phoff, shoff, _fl, _eh, phentsize, phnum, _shes, _shnum, _shstr) = \
                struct.unpack(e + "HHIQQQIHHHHHH", self.f.read(48))
        else:
            (self.type, self.machine, _v, _entry, phoff, shoff, _fl, _eh, phentsize, phnum, _shes, _shnum, _shstr) = \
                struct.unpack(e + "HHIIIIIHHHHHH", self.f.read(36))
        self.ident = ident
        if phnum == 0xFFFF and shoff:                      # PN_XNUM: the real count is section 0's sh_info
            self.f.seek(shoff + (44 if self.bits == 64 else 28))
            phnum = struct.unpack(e + "I", self.f.read(4))[0]
        self.segs = []                                     # (type, flags, offset, vaddr, filesz, memsz)
        for i in range(min(phnum, 100000)):
            self.f.seek(phoff + i * phentsize)
            raw = self.f.read(phentsize)
            if self.bits == 64:
                t, fl, off, va, _pa, fsz, msz, _al = struct.unpack(e + "IIQQQQQQ", raw[:56])
            else:
                t, off, va, _pa, fsz, msz, fl, _al = struct.unpack(e + "IIIIIIII", raw[:32])
            self.segs.append((t, fl, off, va, fsz, msz))
        self.notes_raw = b""
        self.notes = []
        for t, _fl, off, _va, fsz, _msz in self.segs:
            if t == 4:                                      # PT_NOTE
                self.f.seek(off)
                raw = self.f.read(min(fsz, max(0, self.size - off)))
                self.notes_raw += raw
                self.notes += list(_notes(raw, e))
        self.word = "Q" if self.bits == 64 else "I"
        self.threads = [self._prstatus(d) for t, _n, d in self.notes if t == NT_PRSTATUS]
        self.files = self._file_map()
        self.signal = self._siginfo()

    def close(self):
        self.f.close()

    def _prstatus(self, desc: bytes) -> dict:
        e = self.end
        signo = struct.unpack_from(e + "i", desc, 0)[0]
        if self.bits == 64:
            pid = struct.unpack_from(e + "i", desc, 32)[0]
            regs = list(struct.unpack_from(e + "%dQ" % min(34, (len(desc) - 112) // 8), desc, 112))
        else:
            pid = struct.unpack_from(e + "i", desc, 24)[0]
            regs = list(struct.unpack_from(e + "%dI" % min(18, (len(desc) - 72) // 4), desc, 72))
        return {"pid": pid, "signal": signo, "regs": regs}

    def _file_map(self) -> list:
        """[(start, end, file offset in bytes, path)] from NT_FILE."""
        for t, _n, d in self.notes:
            if t != NT_FILE:
                continue
            w = 8 if self.bits == 64 else 4
            fmt = self.end + self.word
            count, page = struct.unpack_from(self.end + self.word * 2, d, 0)
            ents = [struct.unpack_from(self.end + self.word * 3, d, 2 * w + i * 3 * w) for i in range(count)]
            names = d[2 * w + count * 3 * w:].split(b"\x00")
            del fmt
            return [(s, en, off * page, names[i].decode("utf-8", "replace") if i < len(names) else "?") for i, (s, en, off) in enumerate(ents)]
        return []

    def _siginfo(self) -> dict:
        for t, _n, d in self.notes:
            if t == NT_SIGINFO and len(d) >= 24:
                signo, errno_, code = struct.unpack_from(self.end + "iii", d, 0)
                addr = struct.unpack_from(self.end + self.word, d, 16 if self.bits == 64 else 12)[0]
                return {"signo": signo, "code": code, "errno": errno_, "addr": addr}
        return {}

    def pc_sp_lr_fp(self, regs: list) -> tuple:
        if self.machine == EM_AARCH64 and len(regs) >= 33:
            return regs[32], regs[31], regs[30], regs[29]
        if self.machine == EM_ARM and len(regs) >= 16:
            return regs[15], regs[13], regs[14], regs[11]
        if self.machine == EM_X86_64 and len(regs) >= 20:
            return regs[16], regs[19], None, regs[4]
        return None, None, None, None

    def read(self, addr: int, n: int) -> bytes:
        """Memory at addr from the core's loaded segments (b"" where the core doesn't have it, e.g. cut at the size cap)."""
        for t, _fl, off, va, fsz, _msz in self.segs:
            if t == 1 and va <= addr < va + fsz:
                n = min(n, va + fsz - addr)
                start = off + addr - va
                if start >= self.size:
                    return b""
                self.f.seek(start)
                return self.f.read(min(n, self.size - start))
        return b""

    def executable(self, addr: int) -> bool:
        return any(t == 1 and fl & PF_X and va <= addr < va + msz for t, fl, _o, va, _f, msz in self.segs)

    def where(self, addr: int):
        """(path, file offset) of addr, or None."""
        for s, en, off, path in self.files:
            if s <= addr < en:
                return path, off + addr - s
        return None


def _notes(raw: bytes, e: str):
    i = 0
    while i + 12 <= len(raw):
        namesz, descsz, ntype = struct.unpack_from(e + "III", raw, i)
        i += 12
        name = raw[i:i + namesz].rstrip(b"\x00")
        i += (namesz + 3) & ~3
        desc = raw[i:i + descsz]
        i += (descsz + 3) & ~3
        yield ntype, name, desc


class Symbols:
    """A library on the device: its load segments, build id and function symbols (.symtab, else .dynsym)."""

    cache: dict = {}

    @classmethod
    def of(cls, path: str):
        if path not in cls.cache:
            try:
                cls.cache[path] = cls(path)
            except (OSError, ValueError, struct.error):
                cls.cache[path] = None
        return cls.cache[path]

    def __init__(self, path: str):
        with open(path, "rb") as f:
            data = f.read(64 * 1024 * 1024)
        if data[:4] != b"\x7fELF":
            raise ValueError("not ELF")
        b64 = data[4] == 2
        e = "<" if data[5] == 1 else ">"
        if b64:
            (etype, _m, _v, _en, phoff, shoff, _fl, _eh, phes, phnum, shes, shnum, _shstr) = struct.unpack_from(e + "HHIQQQIHHHHHH", data, 16)
        else:
            (etype, _m, _v, _en, phoff, shoff, _fl, _eh, phes, phnum, shes, shnum, _shstr) = struct.unpack_from(e + "HHIIIIIHHHHHH", data, 16)
        self.exec_ = etype == 2
        self.loads, self.build_id = [], ""
        for i in range(phnum):
            o = phoff + i * phes
            if b64:
                t, _fl, off, va, _pa, fsz, _msz, _al = struct.unpack_from(e + "IIQQQQQQ", data, o)
            else:
                t, off, va, _pa, fsz, _msz, _fl, _al = struct.unpack_from(e + "IIIIIIII", data, o)
            if t == 1:
                self.loads.append((off, va, fsz))
            elif t == 4:
                for nt, name, desc in _notes(data[off:off + fsz], e):
                    if nt == 3 and name == b"GNU":
                        self.build_id = desc.hex()
        self.syms = []
        secs = []
        for i in range(shnum if shoff and shoff + shnum * shes <= len(data) else 0):
            o = shoff + i * shes
            if b64:
                _nm, st, _fl, _ad, off, size, link, _inf, _al, entsz = struct.unpack_from(e + "IIQQQQIIQQ", data, o)
            else:
                _nm, st, _fl, _ad, off, size, link, _inf, _al, entsz = struct.unpack_from(e + "IIIIIIIIII", data, o)
            secs.append((st, off, size, link, entsz))
        for want in (2, 11):                                # SHT_SYMTAB, then SHT_DYNSYM
            for st, off, size, link, entsz in secs:
                if st != want or not entsz or link >= len(secs):
                    continue
                stroff = secs[link][1]
                for k in range(size // entsz):
                    o = off + k * entsz
                    if b64:
                        name, info, _other, shndx, value, ssize = struct.unpack_from(e + "IBBHQQ", data, o)
                    else:
                        name, value, ssize, info, _other, shndx = struct.unpack_from(e + "IIIBBH", data, o)
                    if info & 0xF == 2 and shndx and value:   # STT_FUNC, defined
                        end = data.find(b"\x00", stroff + name)
                        self.syms.append((value & ~1, ssize, data[stroff + name:end].decode("utf-8", "replace")))
            if self.syms:
                break
        self.syms.sort()
        self.values = [s[0] for s in self.syms]

    def vaddr(self, file_off: int):
        for off, va, fsz in self.loads:
            if off <= file_off < off + fsz:
                return va + file_off - off
        return None

    def name(self, vaddr: int) -> str:
        import bisect
        i = bisect.bisect_right(self.values, vaddr) - 1
        if i < 0:
            return ""
        value, size, name = self.syms[i]
        if size and vaddr >= value + size + 4096:
            return ""
        return f"{name}+0x{vaddr - value:x}"


def describe(core: Core, addr) -> str:
    if addr is None:
        return "?"
    w = core.where(addr)
    if not w:
        return f"0x{addr:x}"
    path, off = w
    sym = Symbols.of(path)
    name = ""
    if sym is not None:
        va = sym.vaddr(off)
        if va is not None:
            name = sym.name(va)
            return f"0x{addr:x} {path}+0x{va:x}" + (f" {name}" if name else "")
    return f"0x{addr:x} {path} (file+0x{off:x})"


def backtrace(core: Core) -> tuple:
    """(text, first lines of the crashing thread) for every thread in the core."""
    lines, top = [], []
    sig = core.signal
    if sig:
        lines.append(f"signal {sig.get('signo')} code {sig.get('code')} fault address 0x{sig.get('addr', 0):x}")
    ws = 8 if core.bits == 64 else 4
    fmt = core.end + core.word
    for n, th in enumerate(core.threads[:MAX_THREADS]):
        pc, sp, lr, fp = core.pc_sp_lr_fp(th["regs"])
        crashed = n == 0 and th["signal"]               # (the kernel writes the thread that took the signal first)
        out = [f"-- thread {n} (lwp {th['pid']}){' CRASHED, signal ' + str(th['signal']) if crashed else ''}"]
        out.append(f"  pc {describe(core, pc)}")
        if lr is not None:
            out.append(f"  lr {describe(core, lr)}")
        seen = set()
        if core.machine == EM_AARCH64 and fp:
            for _i in range(FRAMES):                         # the frame-record chain: [fp] = previous fp, [fp + 8] = return address
                rec = core.read(fp, 16)
                if len(rec) < 16 or fp in seen:
                    break
                seen.add(fp)
                prev, ret = struct.unpack(core.end + "QQ", rec)
                if ret:
                    out.append(f"  fp {describe(core, ret)}")
                if prev <= fp:
                    break
                fp = prev
        if sp:
            stack = core.read(sp, STACK_BYTES)
            found = 0
            for i in range(0, len(stack) - ws + 1, ws):
                v = struct.unpack_from(fmt, stack, i)[0]
                if v and core.executable(v) and core.where(v):
                    out.append(f"  stack+0x{i:x} {describe(core, v)}")
                    found += 1
                    if found >= SCAN_WORDS:
                        break
        out.append("  regs " + " ".join(f"{r:x}" for r in th["regs"]))
        lines += out
        if crashed and not top:
            top = out[:8]
    if not top and core.threads:
        top = lines[1:9] if sig else lines[:8]
    libs = []
    for path in sorted({p for _s, _e, _o, p in core.files}):
        sym = Symbols.cache.get(path) or (Symbols.of(path) if path.endswith((".so",)) or ".so." in path else None)
        if sym is not None and sym.build_id:
            libs.append(f"{path} build-id {sym.build_id}")
    lines.append("-- libraries (build ids)")
    lines += libs or ["(none read)"]
    lines.append("-- file map")
    lines += [f"0x{s:x}-0x{en:x} +0x{o:x} {p}" for s, en, o, p in core.files]
    return "\n".join(lines) + "\n", top


def minicore(core: Core) -> bytes:
    """A small ELF core: the notes as they were and each thread's stack from sp - STACK_BELOW to sp + STACK_BYTES."""
    e, w = core.end, core.word
    pieces = []
    for th in core.threads[:MAX_THREADS]:
        _pc, sp, _lr, _fp = core.pc_sp_lr_fp(th["regs"])
        if not sp:
            continue
        lo = sp - STACK_BELOW
        data = core.read(lo, STACK_BELOW + STACK_BYTES)
        if not data:
            lo, data = sp, core.read(sp, STACK_BYTES)
        if data:
            pieces.append((lo, data))
    pieces.sort()
    merged = []
    for lo, data in pieces:                                   # threads sharing a stack range: one segment
        if merged and lo < merged[-1][0] + len(merged[-1][1]):
            plo, pdata = merged[-1]
            end = max(plo + len(pdata), lo + len(data))
            buf = bytearray(end - plo)
            buf[:len(pdata)] = pdata
            buf[lo - plo:lo - plo + len(data)] = data
            merged[-1] = (plo, bytes(buf))
        else:
            merged.append((lo, data))
    if core.bits == 64:
        eh, ph = struct.Struct(e + "16sHHIQQQIHHHHHH"), struct.Struct(e + "IIQQQQQQ")
    else:
        eh, ph = struct.Struct(e + "16sHHIIIIIHHHHHH"), struct.Struct(e + "IIIIIIII")
    nseg = 1 + len(merged)
    off = eh.size + nseg * ph.size
    head = eh.pack(core.ident, 4, core.machine, 1, 0, eh.size, 0, 0, eh.size, ph.size, nseg, 0, 0, 0)
    phs, body = [], b""
    note_off = off
    if core.bits == 64:
        phs.append(ph.pack(4, 0, note_off, 0, 0, len(core.notes_raw), 0, 4))
    else:
        phs.append(ph.pack(4, note_off, 0, 0, len(core.notes_raw), 0, 0, 4))
    body += core.notes_raw
    off += len(core.notes_raw)
    for lo, data in merged:
        if core.bits == 64:
            phs.append(ph.pack(1, 6, off, lo, 0, len(data), len(data), 1))
        else:
            phs.append(ph.pack(1, off, lo, 0, len(data), len(data), 6, 1))
        body += data
        off += len(data)
    del w
    return head + b"".join(phs) + body


# -- the zip ------------------------------------------------------------------------------------------------------------------------

def _tail_bytes(path: str, n: int) -> bytes:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - n))
            return f.read()
    except OSError:
        return b""


def _deflated(data: bytes) -> int:
    return len(zlib.compress(data, 6))


class Packer:
    """Adds parts to a zip by priority and keeps it under its budget."""

    def __init__(self, path: str, budget: int):
        import zipfile
        self.zip = zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6)
        self.left = budget - 4096
        self.cut: list = []

    def add(self, name: str, data: bytes, text: bool = True) -> None:
        if not data:
            return
        size = _deflated(data) + 128 + len(name)
        if size > self.left:
            if not text:
                self.cut.append(f"{name} left out ({len(data)} bytes)")
                return
            keep = len(data)
            while keep > 1024 and size > self.left:              # its end (the newest lines) only
                keep = int(keep * max(0.1, min(0.9, self.left / size * 0.95)))
                size = _deflated(data[-keep:]) + 160 + len(name)
            if size > self.left:
                self.cut.append(f"{name} left out ({len(data)} bytes)")
                return
            self.cut.append(f"{name}: only its last {keep} of {len(data)} bytes")
            data = b"[... earlier part cut to fit the 10 MB limit ...]\n" + data[-keep:]
        self.zip.writestr(name, data)
        self.left -= size

    def add_file(self, name: str, path: str) -> None:
        """A big binary file whole, only when even uncompressed it fits."""
        try:
            size = os.path.getsize(path)
        except OSError:
            return
        if size + 256 > self.left:
            self.cut.append(f"{name} left out ({size // 1048576} MB; still on the card: {path})")
            return
        self.zip.write(path, name)
        self.left -= self.zip.infolist()[-1].compress_size + 256

    def close(self):
        self.zip.close()


def _conf_lines(text: str, system: str) -> str:
    """The settings lines that reach this game: global.*, <system>.*, and the rest of the emulator settings without Wi-Fi etc."""
    keep = []
    for line in text.splitlines():
        name = line.split("=", 1)[0].strip()
        if not name or name.startswith("#"):
            continue
        if name.startswith(("global.", f"{system}.", f"{system}[", "system.", "display.", "audio.", "controllers.", "hud", "global[")):
            keep.append(line)
    return blank_conf("\n".join(keep))


def build(data_dir: str, stamp_title: str, info: dict, files: dict, core_path: str | None = None, root: str = "/",
          budget: int = BUDGET) -> str | None:
    """Write data_dir/crash-logs/<stamp_title>.zip. `files`: name in the zip -> path on the card (text logs). Returns its path."""
    folder = os.path.join(str(data_dir), FOLDER)
    path = os.path.join(folder, stamp_title + ".zip")
    try:
        os.makedirs(folder, exist_ok=True)
        pack = Packer(path + ".part", budget)
        core, bt, top = None, "", []
        if core_path:
            try:
                core = Core(core_path)
                bt, top = backtrace(core)
            except Exception as exc:  # noqa: BLE001
                bt = f"core not read: {exc}\n"
        dev = device_info(root)
        summary = _summary(info, top, dev, core_path, core)
        pack.add("summary.txt", summary.encode())
        pack.add("run.json", json.dumps(blank_json(info), indent=1).encode())
        if bt:
            pack.add("backtrace.txt", bt.encode())
        pack.add("device.txt", dev.encode())
        for name in ("kernel.txt", "fault.log", "crash-dmesg.txt"):
            if name in files:
                pack.add(name, blank_text(_tail_bytes(files[name], 4 * 1048576).decode("utf-8", "replace")).encode())
        if core is not None:
            try:
                pack.add("minicore.elf", minicore(core), text=False)
            except Exception as exc:  # noqa: BLE001
                pack.cut.append(f"minicore.elf not made: {exc}")
        for name, p in files.items():
            if name in ("kernel.txt", "fault.log", "crash-dmesg.txt"):
                continue
            raw = _tail_bytes(p, 32 * 1048576).decode("utf-8", "replace")
            if name.endswith((".json",)):
                try:
                    raw = json.dumps(blank_json(json.loads(raw)), indent=1)
                except ValueError:
                    raw = blank_text(raw)
            elif name.endswith((".conf", ".cfg")):
                raw = _conf_lines(raw, str(info.get("system") or "")) if "batocera" in p or "knulli" in p else blank_conf(raw)
            else:
                raw = blank_text(raw)
            pack.add(name, raw.encode())
        if core is not None:
            core.close()
        if core_path:
            pack.add_file("core/" + os.path.basename(core_path), core_path)
        if pack.cut:
            pack.zip.writestr("cut.txt", "\n".join(pack.cut) + "\n")
        pack.close()
        from . import safe_fs
        safe_fs.replace(path + ".part", path)
        return path
    except Exception:  # noqa: BLE001 - a report never stops anything
        try:
            os.remove(path + ".part")
        except OSError:
            pass
        return None


def _summary(info: dict, top: list, dev: str, core_path, core) -> str:
    def first(section):
        m = re.search(r"== " + re.escape(section) + r"\n(.*?)(?:\n== |\Z)", dev, re.S)
        return (m.group(1).strip().splitlines() or [""])[0][:200] if m else ""
    osname = ""
    m = re.search(r'PRETTY_NAME="?([^"\n]+)', dev)
    if m:
        osname = m.group(1)
    lines = [f"CartShelf crash report, {time.strftime('%Y-%m-%d %H:%M:%S')}",
             f"what: {info.get('title') or info.get('program') or '?'} ({info.get('system') or ''})",
             f"why: {'; '.join(info.get('why') or []) or info.get('reason') or 'see run.json'}",
             f"ran for: {info.get('seconds', '?')} s, exit {info.get('exit_code')}, signal {info.get('signal')}",
             f"CartShelf {info.get('cartshelf', '')}, board: {first('board')}, OS: {osname}, kernel: {first('kernel')}",
             f"peak temp {info.get('peak_temp_C')} C, lowest free memory {info.get('min_mem_avail_MB')} MB", ""]
    if top:
        lines += ["crashing thread:"] + top + [""]
    if core_path:
        lines.append(f"core file on the card: {core_path}" + ("" if core is not None else " (not readable)"))
        lines.append("the full core is only needed when backtrace.txt shows no names in the crashing thread")
    else:
        lines.append("no core file (the card was low on space, cores are off, or it was not a native crash)")
    return "\n".join(lines) + "\n"
