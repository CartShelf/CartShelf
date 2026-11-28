#!/bin/sh
# CartShelf: MENU + volume changes brightness ONLY, volume alone changes volume only.
#
# Why (2026-11-20, owner): Knulli's key service (triggerhappy) fires BOTH of its rules
# when MENU (Function, BTN_TL2) + a volume key are pressed: "KEY_VOLUMEUP" (volume) and
# "KEY_VOLUMEUP+BTN_TL2" (brightness), so brightness and volume changed together.
# system/configs/multimedia_keys.conf (CartShelf's copy of Knulli's own, which Knulli
# uses instead of its built-in one) sends the four presses here:
#   briup / bridown   remember the moment, then brightness in 5 % steps, repeated while held
#   volup / voldown   wait a tenth of a second; if a brightness press came with it,
#                     do nothing (it was MENU + volume); else do what Knulli always did
#
# Brightness (2026-11-28, SP operator; owner: "Fix it"): Knulli's `brightness set` turns 255
# into 200 (78 %), and knulli-brightness asks for 255 at 100 %, so holding MENU + Vol+ went
# 98 % -> 78 %. So the brightness keys are handled here: raw 0-254, 100 % = 254 (as
# CartShelf's Display slider and level card). Without Knulli's `brightness` program,
# Knulli's own volume-button does it as before.
# Undo: delete system/configs/multimedia_keys.conf on the games card and restart.

MARK=${CARTSHELF_BRI_MARK:-/var/run/cartshelf-brightness-key}
OLD_MARK=${CARTSHELF_BRI_OLD_MARK:-/var/run/retroshelf-brightness-key}  # OLD-NAME: read by CartShelf builds from before the rename
HELD=${CARTSHELF_HELD:-/var/run/volume-button.held}         # Knulli's: volume-button-release deletes it when the key is let go
LOOP=${CARTSHELF_BRI_LOOP:-/var/run/cartshelf-brightness-loop}
TOP=254              # the brightest raw value `brightness set` keeps (255 becomes 200)
FIRST=${CARTSHELF_BRI_FIRST:-0.4}     # s held before the steps repeat ...
EVERY=${CARTSHELF_BRI_EVERY:-0.15}    # ... then one step this often

now_cs() {   # time since boot in hundredths of a second
	read -r up _ < /proc/uptime
	echo "${up%.*}${up#*.}"
}

light_pct() {   # the backlight now in %, as CartShelf's card shows it: (raw * 100 + 127) / 254, at most 100
	raw=$(brightness get 2>/dev/null)
	case "$raw" in ''|*[!0-9]*) return 1 ;; esac
	[ "$raw" -gt "$TOP" ] && raw=$TOP
	echo $(( (raw * 100 + TOP / 2) / TOP ))
}

bri_step() {   # $1 up / down: to the next 5 % step, 5 to 100 %; false at an end (or unreadable)
	pct=$(light_pct) || return 1
	if [ "$1" = up ]; then
		new=$(( (pct / 5 + 1) * 5 ))
		[ "$new" -gt 100 ] && new=100
	else
		new=$(( (pct + 4) / 5 * 5 - 5 ))
		[ "$new" -lt 5 ] && new=5
	fi
	[ "$new" -eq "$pct" ] && return 1
	brightness set $(( (new * TOP + 50) / 100 ))
}

case "$1" in
	briup|bridown)
		now_cs > "$MARK"; cp "$MARK" "$OLD_MARK" 2>/dev/null
		command -v brightness > /dev/null 2>&1 || exec /usr/bin/volume-button "$1"
		echo $$ > "$LOOP"            # a newer press takes over from this one
		echo $$ > "$HELD"            # (CartShelf's level card: a press)
		way=up
		[ "$1" = bridown ] && way=down
		bri_step "$way" || exit 0
		sleep "$FIRST"
		while [ -f "$HELD" ] && [ "$(cat "$LOOP" 2>/dev/null)" = "$$" ]; do
			bri_step "$way" || break
			sleep "$EVERY"
		done
		exit 0
		;;
	volup|voldown)
		sleep 0.1
		if [ -f "$MARK" ]; then
			read -r then_cs < "$MARK"
			now=$(now_cs)
			if [ $((now - then_cs)) -ge 0 ] && [ $((now - then_cs)) -lt 40 ]; then
				exit 0   # MENU was held: brightness only
			fi
		fi
		exec /usr/bin/volume-button "$1"
		;;
	*)
		echo "usage: $0 volup|voldown|briup|bridown" >&2
		exit 1
		;;
esac
