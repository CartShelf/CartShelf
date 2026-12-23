#!/bin/bash
# PORTMASTER: cartshelf.zip, CartShelf.sh
# CartShelf launcher for Knulli.
# Copy this file to /userdata/roms/ports/ and it appears under Ports in
# EmulationStation. Choosing it starts CartShelf; quitting returns to ES.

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

pick_app
OLD_DATA=$U/system/retroshelf  # OLD-NAME: the settings folder before the rename

# Once, after the rename (2026-11-28): the settings, art and caches of system/retroshelf are copied into
# system/cartshelf. Copied, never moved: the old folder stays as it was. Files already there are kept, except
# the settings files themselves, which are taken when the old copy is newer (CartShelf saves them as it quits).
# Big folders are best copied before the restart (the SP operator does it); then this only fills in what is new.
move_settings() {
	[ "$DATA" = /userdata/system/cartshelf ] || return 0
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
mkdir -p "$DATA"
move_settings

# Started from EmulationStation's Ports menu while CartShelf starts at power-on (owner 2026-12-10: "emu station should not run ever
# behind cartshelf"): EmulationStation (~73 MB) and the emulatorlauncher running this script (~24 MB) would stay resident under
# CartShelf and every game. Instead the boot script takes over, detached (custom.sh takeover: it stops EmulationStation and runs
# CartShelf as after a boot), and this script ends at once. Not when CartShelf is turned off at power-on (the disable file: the
# user chose EmulationStation) or the boot script isn't CartShelf's (or is too old to take over): then as before, under it.
CS=${CARTSHELF_CUSTOM_SH:-/userdata/system/custom.sh}
if [ -z "$CARTSHELF_NO_TAKEOVER" ] && pidof emulationstation >/dev/null 2>&1 && [ ! -f "$DATA/disable" ] \
	&& [ -f "$CS" ] && grep -q "^takeover)" "$CS" 2>/dev/null; then
	if command -v setsid >/dev/null 2>&1; then
		setsid /bin/bash "$CS" takeover < /dev/null > /dev/null 2>&1 &
	else
		nohup /bin/bash "$CS" takeover < /dev/null > /dev/null 2>&1 &
	fi
	echo "$(date '+%F %T') started from EmulationStation: the boot script takes over (EmulationStation stops)" >> "$DATA/boot.log"
	exit 0
fi

if ! python3 -c "import pygame" 2>/dev/null; then
	echo "$(date '+%F %T') python3 or pygame is missing on this Knulli build" >> "$DATA/error.log"
	exit 1
fi

# keep the log small: Knulli's game launcher writes a lot of debug output into it
if [ -f "$DATA/console.log" ] && [ "$(wc -c < "$DATA/console.log")" -gt 1048576 ]; then
	mv -f "$DATA/console.log" "$DATA/console.log.1"
fi

export CARTSHELF_SWAP=1           # this script starts CartShelf again when it ends with 76 (an update is staged)
while :; do
	swap_update
	cd "$APP" || exit 1
	mark_start
	# through the start loop when it is there: it runs a game CartShelf handed over and starts CartShelf again (handoff.py)
	if [ -f "$APP/device/knulli/cartshelf-loop.sh" ]; then
		/bin/bash "$APP/device/knulli/cartshelf-loop.sh" "$APP" "$DATA" >> "$DATA/console.log" 2>&1
	else
		python3 main.py >> "$DATA/console.log" 2>&1
	fi
	code=$?
	[ "$code" = 76 ] && continue                       # restart into the update it just staged
	[ "$code" = 77 ] && exit 0                         # another CartShelf runs already (that one stays)
	if [ "$code" != 0 ] && ! started_ok && roll_back "$code"; then
		continue                                       # the update didn't start: the previous version, once
	fi
	exit "$code"
done
