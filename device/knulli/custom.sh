#!/bin/bash
# CartShelf: start at power-on instead of Knulli's EmulationStation menu.
#
# Installed as /userdata/system/custom.sh (the games card's system/custom.sh);
# Knulli runs it at the end of every boot with "start" (from S99userservices).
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
#  - whenever CartShelf closes (Exit to EmulationStation, or a crash),
#    EmulationStation is started again
#
# Turning it off:
#  - in CartShelf: START > System > Advanced > Start-up > Start at power-on
#  - from a PC: create an empty file  system/cartshelf/disable  on the games card
#    (system/retroshelf/disable before the rename).
#    Don't just delete this file: Knulli would then boot to a black screen until
#    system.es.atstartup=0 is removed from system/knulli.conf.
# What happened at each boot is written to system/cartshelf/boot.log (system/retroshelf/ before the rename).
# It also starts device/knulli/wifi-wake.sh: Wi-Fi switched off and on once when it is stuck after a wake.

# CartShelf can live in two places: installed as a PortMaster port
# (roms/ports/cartshelf/app) or by tools/install_to_card.py / install_to_sp.py (system/cartshelf/app).
# Use whichever copy is newer. A card from before the rename (2026-11-28) has them under retroshelf/:
# still found; its settings stay in system/retroshelf until a CartShelf-named copy is installed.
APP=
for d in /userdata/roms/ports/cartshelf/app /userdata/system/cartshelf/app \
	/userdata/roms/ports/retroshelf/app /userdata/system/retroshelf/app; do  # OLD-NAME: retroshelf/ = before the rename
	[ -f "$d/main.py" ] || continue
	if [ -z "$APP" ] || [ "$d/main.py" -nt "$APP/main.py" ]; then
		APP=$d
	fi
done
[ -n "$APP" ] || APP=/userdata/system/cartshelf/app
case "$APP" in
	*/cartshelf/app) DATA=/userdata/system/cartshelf ;;
	*) DATA=/userdata/system/retroshelf ;;  # OLD-NAME: an app from before the rename keeps its old settings folder
esac
OLD_DATA=/userdata/system/retroshelf  # OLD-NAME: the settings folder before the rename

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
LOG="$DATA/boot.log"
ES=$(ls /etc/init.d/S*emulationstation* 2>/dev/null | head -n 1)

log() {
	echo "$(date '+%F %T') $*" >> "$LOG"
}

setting() {
	/usr/bin/knulli-settings-get system.es.atstartup 2>/dev/null
}

# EmulationStation starts at boot again (Knulli's default)
es_at_boot() {
	if [ "$(setting)" = "0" ]; then
		/usr/bin/knulli-settings-set system.es.atstartup 1 && log "EmulationStation will start at power-on again"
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

case "$1" in
start)
	[ -f "$DATA/disable" ] && { es_at_boot; start_es; exit 0; }
	[ "$DATA" = /userdata/system/cartshelf ] && [ ! -e "$DATA/.moved-from-retroshelf" ] && [ -f "$OLD_DATA/disable" ] \
		&& { es_at_boot; start_es; exit 0; }  # OLD-NAME: turned off before the rename
	move_settings && log "settings in $DATA"
	# Wi-Fi back after the handheld wakes up (device/knulli/wifi-wake.sh): it only sleeps between checks, so it never
	# keeps the handheld awake. Off switch: an empty file wifi-wake.off in the settings folder.
	if [ -f "$APP/device/knulli/wifi-wake.sh" ]; then
		/bin/bash "$APP/device/knulli/wifi-wake.sh" run "$DATA" > /dev/null 2>&1 < /dev/null &
		log "Wi-Fi wake watcher started"
	fi
	[ -f "$APP/main.py" ] || fall_back "CartShelf not found"
	python3 -c "import pygame" 2>/dev/null || fall_back "python3 or pygame missing"
	(
		if [ "$(setting)" = "0" ]; then
			log "starting CartShelf (EmulationStation is off at power-on)"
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
		. /etc/profile.d/dbus.sh 2>/dev/null
		# through the start loop when it is there: it runs a game CartShelf handed over and starts CartShelf again (handoff.py)
		if [ -f "$APP/device/knulli/cartshelf-loop.sh" ]; then
			/bin/bash "$APP/device/knulli/cartshelf-loop.sh" "$APP" "$DATA" >> "$DATA/console.log" 2>&1 &
		else
			python3 main.py >> "$DATA/console.log" 2>&1 &
		fi
		RS=$!
		# CartShelf is up after a few seconds: from now on, skip EmulationStation at boot
		(
			sleep 8
			if kill -0 "$RS" 2>/dev/null && [ "$(setting)" != "0" ]; then
				/usr/bin/knulli-settings-set system.es.atstartup 0 \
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
		wait "$RS"
		code=$?
		# powering off / restarting from CartShelf (Knulli's own flag files): the
		# shutdown stops CartShelf, don't bring EmulationStation up in its place
		if [ -e /tmp/shutdown.please ] || [ -e /tmp/restart.please ]; then
			log "CartShelf closed for power off / restart"
			# still on a minute later: the shutdown didn't happen, never leave a black screen
			sleep 60
			rm -f /tmp/shutdown.please /tmp/restart.please
			log "still on a minute after power off / restart: starting EmulationStation"
			start_es
			exit 0
		fi
		log "CartShelf closed (exit $code): starting EmulationStation"
		[ "$code" != 0 ] && es_at_boot   # it crashed: don't rely on it at the next power-on
		start_es
	) &
	;;
esac
