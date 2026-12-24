#!/bin/bash
# CartShelf: start at power-on instead of Knulli's EmulationStation menu.
#
# Installed as /userdata/system/custom.sh (the games card's system/custom.sh);
# Knulli runs it at the end of every boot with "start" (from S99userservices), and with "stop" at shutdown (the volume is saved,
# then the games card is flushed: flush_card).
#
# How (2026-11-19, read from Knulli Scarab's /etc/init.d/S31emulationstation):
#  EmulationStation's boot script does nothing when knulli.conf has
#  system.es.atstartup=0. This script sets that once CartShelf has started fine, so
#  from the next power-on EmulationStation never appears: the boot logo, then
#  CartShelf. The first boot after installing still shows EmulationStation for a
#  moment and stops it (the old way).
#
# Fail-safe (there must never be a black screen):
#  - turned off, CartShelf missing, or Python/pygame missing: the setting is put back
#    and EmulationStation is started here
#  - Exit to EmulationStation in CartShelf: EmulationStation is started
#  - a crash: CartShelf starts again; still failing, a recovery screen (any button: CartShelf
#    again, a held button: EmulationStation this time only; nothing for a minute: CartShelf again)
#
# Turning it off:
#  - in CartShelf: START > System > Advanced > Start-up > Start at power-on
#  - from a PC: create an empty file  system/cartshelf/disable  on the games card
#    (system/retroshelf/disable before the rename).
#    Don't just delete this file: Knulli would then boot to a black screen until
#    system.es.atstartup=0 is removed from system/knulli.conf.
# What happened at each boot is written to system/cartshelf/boot.log (system/retroshelf/ before the rename).
# It also starts device/knulli/wifi-wake.sh: Wi-Fi switched off and on when it is stuck after a wake or dropped.

# >>> update guard: the same lines in custom.sh and CartShelf.sh (tests/test_update_guard.py checks they match)
# CartShelf's own update (cartshelf/self_update.py, owner 2026-12-01) stages a new version in $DATA/app.new (.ready inside when it
# is complete and checked). Here, before a start: app -> app.prev, app.new -> app, and $DATA/update/trial says "NEW from OLD".
# The new version writes $DATA/update/ok-NEW once it has drawn its start-up screen. If it ends with an error before that, the
# previous version is put back and started (roll_back), and only if that fails too does EmulationStation come, after the screen
# CartShelf drew ahead for this (show_fail; cartshelf/fail_screen.py: plain framebuffer bytes, no Python needed).
# CartShelf ends with 76 to be started again after an update is staged (CARTSHELF_SWAP=1 tells it this script does that).
U=${CARTSHELF_USERDATA:-/userdata}          # (tests point it at a folder)
guard_log() {
	echo "$(date '+%F %T') $*" >> "$DATA/boot.log" 2>/dev/null
}

# CartShelf can live in two places: installed as a PortMaster port (roms/ports/cartshelf/app) or by tools/install_to_card.py /
# install_to_sp.py (system/cartshelf/app). Use whichever copy is newer. A card from before the rename (2026-11-28) has them under
# retroshelf/: still found; its settings stay in system/retroshelf until a CartShelf-named copy is installed.
pick_app() {
	APP=
	for d in "$U/roms/ports/cartshelf/app" "$U/system/cartshelf/app" \
		"$U/roms/ports/retroshelf/app" "$U/system/retroshelf/app"; do  # OLD-NAME: retroshelf/ = before the rename
		[ -f "$d/main.py" ] || continue
		if [ -z "$APP" ] || [ "$d/main.py" -nt "$APP/main.py" ]; then
			APP=$d
		fi
	done
	[ -n "$APP" ] || APP=$U/system/cartshelf/app
	case "$APP" in
		*/cartshelf/app) DATA=$U/system/cartshelf ;;
		*) DATA=$U/system/retroshelf ;;  # OLD-NAME: an app from before the rename keeps its old settings folder
	esac
}

# A file's time set to now. Never a plain `touch` on /userdata: on the SP's exFAT-through-FUSE it gives mtime 0 (2026-12-02), and
# pick_app chooses the copy with the newer main.py.
stamp_now() {
	touch -d "@$(date +%s)" "$1"
}

# A folder gone, or at least out of the way: a file a helper still has open stays behind on /userdata (.fuse_hidden...), rm leaves its
# folder, and a mv onto that name would go INTO it. Deleted at the next call.
clear_away() {
	rm -rf "$DATA"/app.old-* "$1"
	[ ! -e "$1" ] || mv "$1" "$DATA/app.old-$(date +%s)$RANDOM"
}

swap_update() {
	local h=$DATA new old
	# a swap cut short (power off): never left without a CartShelf
	if [ ! -d "$h/app" ] && [ ! -f "$h/app.new/.ready" ] && [ -d "$h/app.prev" ]; then
		mv "$h/app.prev" "$h/app" && guard_log "update: a swap was cut short; the previous CartShelf is back"
	fi
	[ -f "$h/app.new/.ready" ] || return 0
	new=$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' "$h/app.new/.ready")
	old=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$h/app/cartshelf/__init__.py" 2>/dev/null)
	[ -n "$new" ] || { guard_log "update: app.new has no version: left as it is"; return 0; }
	if [ -d "$h/app" ]; then
		clear_away "$h/app.prev" && mv "$h/app" "$h/app.prev" || { guard_log "update: couldn't move the current CartShelf aside: not updated"; return 0; }
	fi
	if ! mv "$h/app.new" "$h/app"; then
		[ -d "$h/app.prev" ] && mv "$h/app.prev" "$h/app"
		guard_log "update: couldn't put CartShelf $new in place: not updated"
		return 0
	fi
	rm -f "$h/app/.ready"
	stamp_now "$h/app/main.py"                 # newer than a PortMaster copy: this one starts
	mkdir -p "$h/update"
	rm -f "$h/update/ok-$new"                  # a test build of the same version started here: it says nothing about this one (roll_back)
	echo "$new from ${old:-none}" > "$h/update/trial"
	guard_log "update: CartShelf $new in place (${old:-no system copy} kept as app.prev)"
	pick_app
}

# $1: CartShelf's exit code. True when the new version failed before its start-up screen and the previous one is back.
roll_back() {
	local h=$DATA new
	[ -f "$h/update/trial" ] || return 1
	new=$(cut -d' ' -f1 "$h/update/trial")
	if [ -f "$h/update/ok-$new" ]; then        # it had started fine before: not the update's fault
		rm -f "$h/update/trial"
		return 1
	fi
	rm -rf "$h"/app.broken-*
	clear_away "$h/app.broken-$new"
	mv "$h/app" "$h/app.broken-$new" 2>/dev/null
	if [ -d "$h/app.prev" ]; then
		mv "$h/app.prev" "$h/app" && stamp_now "$h/app/main.py"
	fi
	rm -f "$h/update/trial"
	echo "$new didn't start (exit $1)" > "$h/update/fell-back"
	guard_log "update: CartShelf $new didn't start (exit $1): the previous version is back (app.broken-$new kept)"
	pick_app
	return 0
}

# Before a start: a token for this start, written INTO update/.start. Never file times: /userdata is exFAT through FUSE on the SP,
# and a new empty file touched there got mtime 0 (2026-12-02), so "ok newer than .start" was always true. CartShelf copies the
# token into update/ok-<version> once it has drawn its start-up screen (self_update.mark_ok); started_ok compares contents.
mark_start() {
	mkdir -p "$DATA/update" 2>/dev/null || return 0
	START_TOKEN="$(cat /proc/sys/kernel/random/boot_id 2>/dev/null)-$$-$RANDOM$RANDOM"
	printf '%s\n' "$START_TOKEN" > "$DATA/update/.start"
}

started_ok() {
	local token f
	token=$(cat "$DATA/update/.start" 2>/dev/null)
	[ -n "$token" ] || return 1
	for f in "$DATA"/update/ok-*; do
		[ -f "$f" ] && [ "$(cat "$f" 2>/dev/null)" = "$token" ] && return 0
	done
	return 1
}

# $1 update|knulli: the screen CartShelf drew ahead, straight onto the framebuffer, for CARTSHELF_FAIL_WAIT (12) s. Nothing (and no
# wait) when the file is missing or isn't the framebuffer's size.
show_fail() {
	local f="$DATA/fail-$1.bgrx" fb=${CARTSHELF_FB_SYS:-/sys/class/graphics/fb0} w h bpp
	[ -s "$f" ] || return 0
	w=$(cut -d, -f1 "$fb/virtual_size" 2>/dev/null); h=$(cut -d, -f2 "$fb/virtual_size" 2>/dev/null)
	bpp=$(cat "$fb/bits_per_pixel" 2>/dev/null)
	[ -n "$w" ] && [ -n "$h" ] && [ -n "$bpp" ] || return 0
	[ "$(wc -c < "$f")" = "$((w * h * bpp / 8))" ] || return 0
	cat "$f" > "${CARTSHELF_FB:-/dev/fb0}" 2>/dev/null || return 0
	guard_log "CartShelf couldn't start: showed its note ($1) before EmulationStation"
	sleep "${CARTSHELF_FAIL_WAIT:-12}"
}
# <<< update guard

# $1: a screen CartShelf drew ahead (fail-$1.bgrx) onto the framebuffer; false when it is missing or not the framebuffer's size
show_screen() {
	local f="$DATA/fail-$1.bgrx" fb=${CARTSHELF_FB_SYS:-/sys/class/graphics/fb0} w h bpp
	[ -s "$f" ] || return 1
	w=$(cut -d, -f1 "$fb/virtual_size" 2>/dev/null); h=$(cut -d, -f2 "$fb/virtual_size" 2>/dev/null)
	bpp=$(cat "$fb/bits_per_pixel" 2>/dev/null)
	[ -n "$w" ] && [ -n "$h" ] && [ -n "$bpp" ] || return 1
	[ "$(wc -c < "$f")" = "$((w * h * bpp / 8))" ] || return 1
	cat "$f" > "${CARTSHELF_FB:-/dev/fb0}" 2>/dev/null
}

# The buttons on a recovery screen, read straight from /dev/input (owner 2026-12-15: CartShelf again, never EmulationStation by
# itself; his pick: a recovery screen). Python without site or CartShelf (-I -S), no pygame: works when CartShelf itself is what
# breaks. Prints "again" (a button pressed and let go), "es" (one held HOLD s) or "timeout" (none in WAIT s). Volume, power and
# MENU (BTN_TL2: brightness) don't count. argv: WAIT HOLD INPUT_DIR
RECOVER_KEYS='import os, select, struct, sys, time
wait, hold, d = float(sys.argv[1]), float(sys.argv[2]), sys.argv[3]
skip = {114, 115, 116, 312}
fds = []
for n in sorted(os.listdir(d)):
    if n.startswith("event"):
        try:
            fds.append(os.open(os.path.join(d, n), os.O_RDONLY | os.O_NONBLOCK))
        except OSError:
            pass
if not fds:
    sys.exit(3)
fmt = "llHHi"
size = struct.calcsize(fmt)
end = time.monotonic() + wait
down, held = None, set()
while True:
    now = time.monotonic()
    if down is not None and now - down >= hold:
        print("es")
        break
    left = (down + hold - now) if down is not None else (end - now)
    if down is None and left <= 0:
        print("timeout")
        break
    for fd in select.select(fds, [], [], max(0.0, left))[0]:
        try:
            data = os.read(fd, size * 64)
        except OSError:
            continue
        for i in range(0, len(data) - size + 1, size):
            typ, code, val = struct.unpack_from(fmt, data, i)[2:]
            if typ != 1 or code in skip:
                continue
            if val == 1 and code not in held:
                held.add(code)
                down = time.monotonic() if down is None else down
            elif val == 0 and code in held:
                held.discard(code)
                if not held and down is not None:
                    print("again")
                    sys.exit(0)'

# $1 recover|badstart: CartShelf's recovery screen, then what the buttons chose: again | es | none (no screen to show: as before)
recover_choice() {
	local t0 a left
	show_screen "$1" || { echo none; return 0; }
	t0=$(date +%s)
	a=$(python3 -I -S -c "$RECOVER_KEYS" "${CARTSHELF_RECOVER_WAIT:-60}" "${CARTSHELF_RECOVER_HOLD:-3}" \
		"${CARTSHELF_INPUT:-/dev/input}" 2>/dev/null)
	case "$a" in
	again|es|timeout) ;;
	*)  # no Python or no buttons to read: the screen stays up for the minute, then CartShelf again
		left=$(( ${CARTSHELF_RECOVER_WAIT:-60} - ($(date +%s) - t0) ))
		[ "$left" -gt 0 ] && sleep "$left"
		a=timeout ;;
	esac
	echo "$a"
}

pick_app
OLD_DATA=$U/system/retroshelf  # OLD-NAME: the settings folder before the rename

# Once, after the rename (2026-11-28): the settings, art and caches of system/retroshelf are copied into
# system/cartshelf. Copied, never moved: the old folder stays as it was. Files already there are kept, except
# the settings files themselves, which are taken when the old copy is newer (CartShelf saves them as it quits).
# Big folders are best copied before the restart (the SP operator does it); then this only fills in what is new.
move_settings() {
	[ "$DATA" = "$U/system/cartshelf" ] || return 0
	[ -d "$OLD_DATA" ] || return 0
	[ -e "$DATA/.moved-from-retroshelf" ] && return 0  # OLD-NAME
	mkdir -p "$DATA" || return 1
	for f in "$OLD_DATA"/* "$OLD_DATA"/.[!.]*; do
		[ -e "$f" ] || continue
		n=$(basename "$f")
		case "$n" in
			app|rs-bench|retired-ports-*|*.bak-*|*.tmp|retroshelf.lock) continue ;;  # OLD-NAME
		esac
		if [ -d "$f" ]; then
			cp -a -n "$f" "$DATA/" 2>/dev/null
		else
			cp -a -u "$f" "$DATA/" 2>/dev/null
		fi
	done
	echo "$(date '+%F %T') copied from $OLD_DATA (that folder is kept)" > "$DATA/.moved-from-retroshelf"  # OLD-NAME
}
LOG="$DATA/boot.log"
ES=$(ls /etc/init.d/S*emulationstation* 2>/dev/null | head -n 1)
KB=${CARTSHELF_KNULLI_BIN:-/usr/bin}        # Knulli's settings tools (tests: fakes)
KSG=$KB/knulli-settings-get                 # older Knulli (Gladiator II, RG35XX SP 2026-12-15) has only the batocera-* names
KSS=$KB/knulli-settings-set
[ -x "$KSG" ] || [ ! -x "$KB/batocera-settings-get" ] || KSG=$KB/batocera-settings-get
[ -x "$KSS" ] || [ ! -x "$KB/batocera-settings-set" ] || KSS=$KB/batocera-settings-set
T=${CARTSHELF_TMP:-/tmp}

log() {
	echo "$(date '+%F %T') $*" >> "$LOG"
}

setting() {
	"$KSG" system.es.atstartup 2>/dev/null
}

# EmulationStation starts at boot again (Knulli's default)
es_at_boot() {
	if [ "$(setting)" = "0" ]; then
		"$KSS" system.es.atstartup 1 && log "EmulationStation will start at power-on again"
	fi
}

# start EmulationStation the way its own boot script does, whatever the setting says
start_es() {
	pidof emulationstation >/dev/null 2>&1 && return 0
	(
		. /etc/profile.d/xdg.sh
		. /etc/profile.d/dbus.sh
		emulationstation-standalone
	) >/dev/null 2>&1 &
}

# stop EmulationStation and make sure it is gone (up to 10 s, asking twice)
stop_es() {
	[ -n "$ES" ] && "$ES" stop
	for i in $(seq 1 10); do
		pidof emulationstation >/dev/null 2>&1 || return 0
		[ "$i" = 5 ] && [ -n "$ES" ] && "$ES" stop
		sleep 1
	done
	log "EmulationStation still running after stop"
}

# hand the screen back to Knulli's menu
fall_back() {
	log "$1: starting EmulationStation"
	es_at_boot
	start_es
	exit 0
}

# RetroArch's network commands only from the handheld itself (device/knulli/ra-firewall.sh, 2026-12-01): RetroArch listens on
# every interface. The rule isn't stored, so it is added at every boot; first thing, also when CartShelf is turned off
# (a knulli.conf line from before still turns the commands on). No rule: the line is turned off ("no rule, no line").
ra_guard() {
	fw="$APP/device/knulli/ra-firewall.sh"
	[ -f "$fw" ] || return 0
	if /bin/sh "$fw" ensure; then
		log "RetroArch's network commands: only from the handheld (firewall rule)"
	elif [ "$("$KSG" global.retroarch.network_cmd_enable 2>/dev/null)" = "true" ]; then
		"$KSS" global.retroarch.network_cmd_enable false \
			&& log "no firewall rule: RetroArch's network commands turned off"
	fi
}

# The volume the user chose, back after a reboot (2026-12-02, owner: "Yes, fix it"). Knulli's S27audioconfig stop saves
# `knulli-audio getSystemVolume` into knulli.conf at shutdown; when that prints nothing (read on the SP 2026-12-02), audio.volume is
# saved blank and the next boot starts at 80, a muted SP too.
# 2026-12-04: the first fix put back $DATA/volume.last, which CartShelf wrote when IT changed the volume. Knulli's volume keys, its
# menu, an emulator's script and others change it too, so volume.last fell behind: the SP was at 0 and started at a stale 85.
# Now the volume is read from the sound system itself at shutdown (save_volume, on "stop": Batocera's S99userservices runs
# custom.sh stop at shutdown, first of the stop scripts, so before S27audioconfig's save; to be checked on Knulli) into
# $DATA/volume.shutdown, and used once at the next boot. The sink is already muted then (knulli-shutdown): its level still reads. A BLANK stored volume with that reading:
# put back, stored and live. Blank with no reading (it couldn't be read, a power cut, stop not run): 0, never louder than the user
# had it (owner keeps it muted for the cat: failing quiet beats failing loud). A stored value: left alone. Either way the reading
# is used up, so an old one is never taken at a later boot.
KA=${CARTSHELF_KNULLI_AUDIO:-knulli-audio}
[ -n "$CARTSHELF_KNULLI_AUDIO" ] || command -v knulli-audio > /dev/null 2>&1 || KA=batocera-audio   # older Knulli (Gladiator II)
SAVED_VOLUME="$DATA/volume.shutdown"
volume_now() {   # the live volume 0-100 from the sound system, or nothing; a few tries (it can answer nothing for a moment)
	local v try
	for try in 1 2 3; do
		v=$("$KA" getSystemVolume 2>/dev/null | sed -n 's/^[^0-9]*\([0-9][0-9]*\).*/\1/p' | head -n 1)
		if [ -n "$v" ]; then
			[ "$v" -gt 100 ] && v=100
			echo "$v"
			return 0
		fi
		[ "$try" = 3 ] || sleep 0.3
	done
	return 1
}
save_volume() {
	local v
	rm -f "$SAVED_VOLUME"
	if v=$(volume_now); then
		printf '%s\n' "$v" > "$SAVED_VOLUME.tmp" && mv -f "$SAVED_VOLUME.tmp" "$SAVED_VOLUME"
		log "shutdown: the volume is $v"
	else
		log "shutdown: the volume couldn't be read (a blank save will start at 0)"
	fi
}
restore_volume() {
	local stored v=""
	local why="as it was at shutdown"
	stored=$("$KSG" audio.volume 2>/dev/null)
	if [ -f "$SAVED_VOLUME" ]; then
		read -r v < "$SAVED_VOLUME" 2>/dev/null
		rm -f "$SAVED_VOLUME"                      # one boot only
	fi
	[ -z "$stored" ] || return 0
	case "$v" in
		''|*[!0-9]*) v=999 ;;
	esac
	if [ "$v" -gt 100 ]; then
		v=0
		why="not read at shutdown, so quiet"
	fi
	"$KSS" audio.volume "$v" && "$KA" setSystemVolume "$v" > /dev/null 2>&1
	log "audio.volume was saved blank at the last shutdown: set to $v, $why (it would have started at 80)"
}

# The games card's metadata really on the card before Knulli's halt (owner 2026-12-05, "Yes, check + harden"; Knulli's shutdown read
# by the SP operator). /userdata is exFAT through FUSE (mount.exfat-fuse); after rcK, Knulli's inittab runs `umount -a -r -f`, which
# can abort the FUSE daemon with directory entries and the cluster bitmap still unwritten, and its only sync (knulli-shutdown's)
# runs before rcK. fuse-exfat's fsync writes all of those for the whole card and fsyncs the device (its source, v1.2.8 to master),
# so here, last thing in "stop" (S99userservices: first of the stop scripts, for EVERY shutdown, Knulli's menu too): sync, then
# one fsync of a CartShelf file on the card. When CartShelf asked for this power off / restart itself (its flag in $T), it is
# closing: wait (CARTSHELF_EXIT_WAIT, 5 s at most) until its lock is free, so what it wrote last is flushed too.
flush_card() {
	local wait=0
	{ [ -e "$T/shutdown.please" ] || [ -e "$T/restart.please" ]; } && wait=${CARTSHELF_EXIT_WAIT:-5}
	log "shutdown: flushing the card"
	sync
	python3 -c '
import os, sys, time
data, wait = sys.argv[1], float(sys.argv[2])
end = time.monotonic() + wait
try:
    import fcntl
except ImportError:
    fcntl = None
lock = os.path.join(data, "cartshelf.lock")
while fcntl is not None and os.path.exists(lock) and time.monotonic() < end:
    with open(lock, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            pass
    time.sleep(0.2)
getattr(os, "sync", lambda: None)()
for p in (os.path.join(data, "state.json"), data):
    try:
        fd = os.open(p, os.O_RDONLY)
    except OSError:
        continue
    try:
        os.fsync(fd)
        sys.exit(0)
    except OSError:
        pass
    finally:
        os.close(fd)
sys.exit(1)
' "$DATA" "$wait" 2>/dev/null || { log "shutdown: the card flush didn't work (plain sync only)"; sync; }
}

# A game runs that CartShelf didn't start, or one it handed over (any process with a game path, not CartShelf's own and not its
# preview's ffmpeg). Its own start loop's game counts: CartShelf comes back after it, as after a game it started.
PROC=${CARTSHELF_PROC:-/proc}
game_running() {   # one grep over every command line (no fork per process: it runs beside the game), then only the matches
	local f a
	for f in $(grep -l -a -s -F "/userdata/roms/" "$PROC"/[0-9]*/cmdline 2>/dev/null); do
		a=$(tr '\0' ' ' < "$f" 2>/dev/null) || continue
		case "$a" in
			*[Cc]art[Ss]helf*|*[Rr]etro[Ss]helf*|*custom.sh*|*ffmpeg*) continue ;;  # OLD-NAME: RetroShelf too
			*/userdata/roms/*) return 0 ;;
		esac
	done
	return 1
}

# After CartShelf was stopped: wait while a game runs (at most GAME_WAIT_S, then CartShelf anyway: never a black screen for
# good) or while $T/cartshelf.hold exists (a runner's way to keep the handheld free of CartShelf AND EmulationStation; RAM only).
end_orphans() {   # $1 = how CartShelf (or its start loop) ended. After an error, no game it started may keep running: EmulationStation
	# or the next CartShelf would draw into the same screen as it (gift SP 3, 2026-12-14: RetroArch and EmulationStation mixed in blocks).
	# Every process with a CartShelf game mark gets TERM, then kill -9 (cartshelf/ingame/leftovers.py --any). Not after 0, 75, 76,
	# 77 (another CartShelf runs) or 137/143 (stopped on purpose: the game plays on, wait_free below).
	local out
	case "$1" in 0|75|76|77|137|143) return 0 ;; esac
	[ -f "$APP/cartshelf/ingame/leftovers.py" ] || return 0
	out=$(cd "$APP" && ${CARTSHELF_PY:-python3} -S -m cartshelf.ingame.leftovers --any < /dev/null 2>/dev/null)
	[ -n "$out" ] && log "CartShelf ended with $1: $out"
	return 0
}

GAME_WAIT_S=${CARTSHELF_GAME_WAIT_S:-14400}
wait_free() {
	local waited=0
	while [ -e "$T/cartshelf.hold" ] || { game_running && [ "$waited" -lt "$GAME_WAIT_S" ]; }; do
		sleep "${CARTSHELF_FREE_POLL:-5}"
		waited=$((waited + ${CARTSHELF_FREE_POLL:-5}))
	done
}

cartshelf_held() {   # another CartShelf holds its lock (one small python3 -S, no CartShelf import)
	python3 -S -c 'import fcntl, sys
f = open(sys.argv[1], "a")
try:
    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    sys.exit(0)
sys.exit(1)' "$DATA/cartshelf.lock" 2>/dev/null
}

CRASH_MAX=${CARTSHELF_CRASH_MAX:-3}
CRASH_S=${CARTSHELF_CRASH_S:-600}
crashes=0
first_crash=
crash_again() {   # true while the crashes since the first of this run of them are at most CRASH_MAX within CRASH_S
	local now
	now=$(cut -d. -f1 /proc/uptime 2>/dev/null || date +%s)
	if [ -z "$first_crash" ] || [ $((now - first_crash)) -gt "$CRASH_S" ]; then
		first_crash=$now
		crashes=0
	fi
	crashes=$((crashes + 1))
	[ "$crashes" -le "$CRASH_MAX" ]
}

# CartShelf itself, again and again (boot's "start", in the background, and "takeover"): the update swap, the start loop, a restart
# after a stop or a crash; EmulationStation only when CartShelf is left on purpose (Exit to EmulationStation) or keeps failing.
run_cartshelf() {
	if [ "$(setting)" = "0" ]; then
		log "starting CartShelf (EmulationStation is off at power-on)"
		pidof emulationstation >/dev/null 2>&1 && stop_es       # (started some other way: never left behind CartShelf)
	else
		# Knulli's menu was started by its own boot script: let it finish, then stop it
		for _ in $(seq 1 30); do
			pidof emulationstation >/dev/null 2>&1 && break
			sleep 1
		done
		sleep 1
		log "starting CartShelf (stopping ${ES:-EmulationStation})"
		stop_es
	fi
	# keep the log small: Knulli's game launcher writes a lot of debug output into it
	if [ -f "$DATA/console.log" ] && [ "$(wc -c < "$DATA/console.log")" -gt 1048576 ]; then
		mv -f "$DATA/console.log" "$DATA/console.log.1"
	fi
	cd "$APP" || fall_back "CartShelf folder unreadable"
	# Started from boot, CartShelf (and the games it starts) would get HOME=/ and no
	# language settings; EmulationStation's games get these. With HOME=/ PortMaster
	# ports can't find PortMaster and fail with exit 127.
	export HOME=/userdata/system LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8 XDG_RUNTIME_DIR=/var/run SDL_NOMOUSE=1
	export CARTSHELF_SWAP=1                 # CartShelf ends with 76 to be started again after it staged an update
	. /etc/profile.d/dbus.sh 2>/dev/null
	first=1
	while :; do
		swap_update
		cd "$APP" || fall_back "CartShelf folder unreadable"
		mark_start
		# through the start loop when it is there: it runs a game CartShelf handed over and starts CartShelf again (handoff.py)
		if [ -f "$APP/device/knulli/cartshelf-loop.sh" ]; then
			/bin/bash "$APP/device/knulli/cartshelf-loop.sh" "$APP" "$DATA" >> "$DATA/console.log" 2>&1 &
		else
			python3 main.py >> "$DATA/console.log" 2>&1 &
		fi
		RS=$!
		if [ "$first" = 1 ]; then
			first=0
			# CartShelf is up after a few seconds: from now on, skip EmulationStation at boot
			(
				sleep 8
				if kill -0 "$RS" 2>/dev/null && [ "$(setting)" != "0" ]; then
					"$KSS" system.es.atstartup 0 \
						&& log "CartShelf runs: EmulationStation won't start at power-on any more"
				fi
			) &
			# 2026-11-19: once, EmulationStation was back on screen while CartShelf ran, and a
			# second CartShelf got started from Ports. For the first minute, stop it again
			# if it reappears.
			(
				for _ in $(seq 1 60); do
					kill -0 "$RS" 2>/dev/null || exit 0
					if pidof emulationstation >/dev/null 2>&1; then
						log "EmulationStation came back while CartShelf runs: stopping it again"
						stop_es
					fi
					sleep 1
				done
			) &
		fi
		wait "$RS"
		code=$?
		end_orphans "$code"
		if [ "$code" = 76 ]; then
			log "CartShelf restarts into the update it staged"
			continue
		fi
		if [ "$code" = 77 ]; then         # another CartShelf holds the lock (started by hand): this loop waits for it, then runs it again
			log "another CartShelf runs: this one starts once it has ended"
			while cartshelf_held; do sleep "${CARTSHELF_FREE_POLL:-5}"; done
			continue
		fi
		# powering off / restarting from CartShelf (Knulli's own flag files): the
		# shutdown stops CartShelf, don't bring EmulationStation up in its place
		if [ -e "$T/shutdown.please" ] || [ -e "$T/restart.please" ]; then
			log "CartShelf closed for power off / restart"
			# still on a minute later: the shutdown didn't happen, never leave a black screen
			sleep "${CARTSHELF_FLAG_WAIT:-60}"
			rm -f "$T/shutdown.please" "$T/restart.please"
			log "still on a minute after power off / restart: starting CartShelf again"
			continue
		fi
		# an update that ended with an error before its start-up screen: the previous version, once
		if [ "$code" != 0 ] && ! started_ok && roll_back "$code"; then
			log "starting the previous CartShelf again"
			continue
		fi
		# stopped on purpose (kill: a test, an install): back once no game runs, never EmulationStation behind it (owner 2026-12-10)
		if [ "$code" = 137 ] || [ "$code" = 143 ]; then
			log "CartShelf was stopped (exit $code): it starts again once no game runs"
			wait_free
			continue
		fi
		# a crash after its start-up screen: started again, up to CRASH_MAX times in CRASH_S, a little later each time
		if [ "$code" != 0 ] && started_ok && crash_again; then
			log "CartShelf ended with an error (exit $code): starting it again ($crashes of ${CRASH_MAX})"
			sleep $((crashes * ${CARTSHELF_CRASH_PAUSE:-3}))
			continue
		fi
		# still failing (or it never reached its start-up screen, the previous version tried too): the recovery screen, never
		# EmulationStation by itself (owner 2026-12-15). Any button or a minute: CartShelf again; a held button: EmulationStation.
		if [ "$code" != 0 ]; then
			kind=recover
			started_ok || kind=badstart
			choice=$(recover_choice "$kind")
			case "$choice" in
			again|timeout)
				log "CartShelf ended with an error (exit $code): recovery screen, $choice: starting it again"
				crashes=$CRASH_MAX            # failing again soon: straight back to the recovery screen
				first_crash=$(date +%s)
				continue ;;
			es)
				log "CartShelf ended with an error (exit $code): recovery screen, a held button: EmulationStation this time"
				start_es
				return 0 ;;
			esac
			# none: no recovery screen to show (a CartShelf from before them): as before
		fi
		break
	done
	log "CartShelf closed (exit $code): starting EmulationStation"
	if [ "$code" != 0 ]; then
		es_at_boot   # it crashed and there was no recovery screen: don't rely on it at the next power-on
		started_ok || show_fail update      # it never got as far as its start-up screen: the note, then EmulationStation
	fi
	start_es
}

# Knulli's battery saver as found at boot, into boot.log (2026-12-10: SP 4's extendedmode kept going back to suspend). Changes nothing:
# CartShelf itself sets it at every start (cartshelf/knulli_saver.py: dim off; sleep kept on, the owner's rule of 2026-12-01, unless
# System > Advanced > Never sleep, cfg.sleep_never, is on), so a second writer here would only fight it.
log_battery_saver() {
	log "battery saver at boot: mode=$("$KSG" system.batterysaver.mode 2>/dev/null)" \
		"extendedmode=$("$KSG" system.batterysaver.extendedmode 2>/dev/null)" \
		"lid=$("$KSG" system.lid 2>/dev/null)"
}

case "$1" in
start)
	ra_guard
	restore_volume
	[ -f "$DATA/disable" ] && { es_at_boot; start_es; exit 0; }
	[ "$DATA" = "$U/system/cartshelf" ] && [ ! -e "$DATA/.moved-from-retroshelf" ] && [ -f "$OLD_DATA/disable" ] \
		&& { es_at_boot; start_es; exit 0; }  # OLD-NAME: turned off before the rename
	log_battery_saver
	move_settings && log "settings in $DATA"
	swap_update                                 # an update CartShelf staged (or a swap cut short): before anything else
	# Wi-Fi back after a wake or a dropped connection (device/knulli/wifi-wake.sh): it only sleeps between checks, so it never
	# keeps the handheld awake. Off switch: an empty file wifi-wake.off in the settings folder.
	# After swap_update: started before it, it ran from the folder the update had just replaced (2026-12-22).
	if [ -f "$APP/device/knulli/wifi-wake.sh" ]; then
		/bin/bash "$APP/device/knulli/wifi-wake.sh" run "$DATA" > /dev/null 2>&1 < /dev/null &
		log "Wi-Fi wake watcher started"
	fi
	[ -f "$APP/main.py" ] || fall_back "CartShelf not found"
	if ! python3 -c "import pygame" 2>/dev/null; then
		show_fail knulli                        # the note CartShelf drew ahead: a Knulli update changed Python / pygame
		fall_back "python3 or pygame missing"
	fi
	( run_cartshelf ) &
	;;
takeover)
	# CartShelf.sh was started from EmulationStation's Ports menu (owner 2026-12-10: "emu station should not run ever behind
	# cartshelf"; SP 1: ES 73 MB + the emulatorlauncher running CartShelf.sh 24 MB stayed resident under CartShelf and a big port).
	# CartShelf.sh started this detached (setsid) and ended, so its emulatorlauncher ends too; EmulationStation is stopped and
	# CartShelf runs here as after a boot (EmulationStation stays off at power-on from now on as well).
	[ -f "$DATA/disable" ] && exit 0
	log "CartShelf was started from EmulationStation: it takes over (EmulationStation stops)"
	sleep "${CARTSHELF_TAKEOVER_WAIT:-1}"
	stop_es
	if [ "$(setting)" != "0" ]; then
		"$KSS" system.es.atstartup 0 && log "EmulationStation won't start at power-on any more"
	fi
	run_cartshelf
	;;
stop)
	log "shutdown: step stopping at $(cut -d' ' -f1 /proc/uptime 2>/dev/null)"      # (seconds since the start, as cartshelf.log's "power: step")
	save_volume
	log "shutdown: step volume read at $(cut -d' ' -f1 /proc/uptime 2>/dev/null)"
	flush_card                                  # last: the volume reading and the log lines are flushed too
	;;
esac
