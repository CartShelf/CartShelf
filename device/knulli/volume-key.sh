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
#                     do nothing (it was MENU + volume); else Knulli's volume-button, kept to
#                     one step unless the key is still down (below)
#   release           (all four keys let go) the key is up, then Knulli's volume-button-release
#
# Key up / down without a race (2026-11-28, owner: "when I hit the volume key in game it keeps going
# after I let go"): triggerhappy starts the press and the release handlers as separate processes, and on
# a quick tap the release could run before volume-button had made its held file, which it then kept
# repeating on. Now every press writes DOWN (time) first, the release writes UP (time) and removes DOWN,
# and "still down" = DOWN there and no UP since (an UP less than TAP before the press's own DOWN was
# this very tap, its release handler having run first). volume-button is always started (it makes the
# first step itself); as soon as its held file is there, it is let go at once unless the key is still
# down: one step for a tap, Knulli's own repeat while held. The brightness loop asks the same question.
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
DOWN=${CARTSHELF_KEY_DOWN:-/var/run/cartshelf-volume-key.down}   # a volume key is down since (time); gone when let go
UP=${CARTSHELF_KEY_UP:-/var/run/cartshelf-volume-key.up}         # the last time one was let go
VB=${CARTSHELF_VOLUME_BUTTON:-/usr/bin/volume-button}                    # Knulli's (tests: a fake one)
VBR=${CARTSHELF_VOLUME_BUTTON_RELEASE:-/usr/bin/volume-button-release}
TAP=30               # cs: an UP this little before a press's DOWN was that same tap (its release ran first)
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

still_down() {   # the key pressed (DOWN) hasn't been let go since
	[ -f "$DOWN" ] || return 1
	read -r d < "$DOWN" 2>/dev/null || return 1
	[ -f "$UP" ] || return 0
	read -r u < "$UP" 2>/dev/null || return 0
	[ "$u" -ge "$d" ] && return 1                # let go after (or as) it was pressed
	[ $((d - u)) -lt "$TAP" ] && return 1        # its release ran before this press's own script
	return 0
}

knulli_button() {   # Knulli's volume-button for $1: its first step, then its repeats only while still down
	rm -f "$HELD"                                  # (a stale one would end the wait below before volume-button had made its own: SP operator)
	"$VB" "$1" &
	i=0
	while [ ! -f "$HELD" ] && [ "$i" -lt 20 ]; do  # (it makes its held file as it starts: at most 1 s)
		sleep 0.05
		i=$((i + 1))
	done
	still_down || "$VBR"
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
		now_cs > "$DOWN"
		now_cs > "$MARK"; cp "$MARK" "$OLD_MARK" 2>/dev/null
		if ! command -v brightness > /dev/null 2>&1; then
			knulli_button "$1"
			exit 0
		fi
		echo $$ > "$LOOP"            # a newer press takes over from this one
		echo $$ > "$HELD"            # (CartShelf's level card: a press)
		way=up
		[ "$1" = bridown ] && way=down
		if bri_step "$way"; then
			sleep "$FIRST"
			while still_down && [ "$(cat "$LOOP" 2>/dev/null)" = "$$" ]; do
				bri_step "$way" || break
				sleep "$EVERY"
			done
		fi
		if ! still_down && [ "$(cat "$HELD" 2>/dev/null)" = "$$" ]; then
			rm -f "$HELD"            # ours, and let go (its release may have run before we made it)
		fi
		exit 0
		;;
	volup|voldown)
		now_cs > "$DOWN"
		sleep 0.1
		if [ -f "$MARK" ]; then
			read -r then_cs < "$MARK"
			now=$(now_cs)
			if [ $((now - then_cs)) -ge 0 ] && [ $((now - then_cs)) -lt 40 ]; then
				exit 0   # MENU was held: brightness only
			fi
		fi
		knulli_button "$1"
		exit 0
		;;
	release)
		now_cs > "$UP"
		rm -f "$DOWN"
		exec "$VBR"
		;;
	*)
		echo "usage: $0 volup|voldown|briup|bridown|release" >&2
		exit 1
		;;
esac
