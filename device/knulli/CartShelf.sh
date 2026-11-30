#!/bin/bash
# PORTMASTER: cartshelf.zip, CartShelf.sh
# CartShelf launcher for Knulli.
# Copy this file to /userdata/roms/ports/ and it appears under Ports in
# EmulationStation. Choosing it starts CartShelf; quitting returns to ES.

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
mkdir -p "$DATA"
move_settings

if ! python3 -c "import pygame" 2>/dev/null; then
	echo "$(date '+%F %T') python3 or pygame is missing on this Knulli build" >> "$DATA/error.log"
	exit 1
fi

# keep the log small: Knulli's game launcher writes a lot of debug output into it
if [ -f "$DATA/console.log" ] && [ "$(wc -c < "$DATA/console.log")" -gt 1048576 ]; then
	mv -f "$DATA/console.log" "$DATA/console.log.1"
fi

cd "$APP" || exit 1
# through the start loop when it is there: it runs a game CartShelf handed over and starts CartShelf again (handoff.py)
[ -f "$APP/device/knulli/cartshelf-loop.sh" ] && exec /bin/bash "$APP/device/knulli/cartshelf-loop.sh" "$APP" "$DATA" >> "$DATA/console.log" 2>&1
exec python3 main.py >> "$DATA/console.log" 2>&1
