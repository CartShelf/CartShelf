#!/bin/sh
# CartShelf: MENU + volume changes brightness ONLY, volume alone changes volume only.
#
# Why (2026-11-20, owner): Knulli's key service (triggerhappy) fires BOTH of its rules
# when MENU (Function, BTN_TL2) + a volume key are pressed: "KEY_VOLUMEUP" (volume) and
# "KEY_VOLUMEUP+BTN_TL2" (brightness), so brightness and volume changed together.
# system/configs/multimedia_keys.conf (CartShelf's copy of Knulli's own, which Knulli
# uses instead of its built-in one) sends the four presses here:
#   briup / bridown   remember the moment, then brightness in 5 % steps, repeated while held
#                     (below 5 % one last step down to 1 %, and up from there to 5 %: owner, 2026-12-01)
#   volup / voldown   wait a tenth of a second; if a brightness press came with it,
#                     do nothing (it was MENU + volume); else Knulli's volume-button, kept to
#                     one step unless the key is still down (below)
#   release           (all four keys let go) the key is up, then Knulli's volume-button-release;
#                     in a RetroArch game, the level once as RetroArch's own message (below)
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
# A lost release (2026-12-22, SP 1): the key's "let go" never came (something else had the buttons just then), and volume-button went
# on for two hours: ~85 new processes a second, the processor at full speed, a hot handheld. A volume goes from one end to the other
# in a few seconds, so a press still "down" after HOLD_MAX is let go here. Mostly far sooner: a second into a hold the kernel is asked
# whether a volume key is really down (KEYS_UP), so a quick tap whose release ran too long before its press ends then too.
#
# Brightness (2026-11-28, SP operator; owner: "Fix it"): Knulli's `brightness set` turns 255
# into 200 (78 %), and knulli-brightness asks for 255 at 100 %, so holding MENU + Vol+ went
# 98 % -> 78 %. So the brightness keys are handled here: raw 0-254, 100 % = 254 (as
# CartShelf's Display slider and level card). Without Knulli's `brightness` program,
# Knulli's own volume-button does it as before.
#
# The level in a game (2026-12-01, owner: "Build N1"): nothing showed the volume or brightness over a game.
# In a RetroArch game only, once the key is let go (a hold shows its last level, not a trail of them),
# RetroArch is sent `SHOW_MSG Volume 60%` / `SHOW_MSG Brightness 40%` over its network commands (UDP 55355,
# knulli.conf global.retroarch.network_cmd_enable), in the background: the release itself never waits.
# The SP's /bin/sh is dash (no /dev/udp), so GNU netcat sends it (SP operator, 2026-12-01: -u -n -c -w).
# Ports and standalone emulators: nothing, as before. While CartShelf's in-game menu is open it has the keys
# itself, so this never runs then (a message to a frozen RetroArch would show late).
#
# CartShelf's level card (2026-12-04, manager: the card replaces the message): while CartShelf's in-game watcher can show its own
# volume / brightness card over the game, it keeps its pid in /var/run/cartshelf-level-bar, and no message is sent. Only a pid that
# is a live cartshelf.ingame.watcher counts (/proc/PID/cmdline), so a mark left behind (a watcher killed with -9, a reused pid)
# never silences RetroArch for good; /var/run is emptied at boot too. In-game menu Off, or the card refused: no mark, the message.
# Each RetroArch release is counted in /var/run/cartshelf-level-note ("skipped N sent M", one line): the SP test checks it.
# Undo: delete system/configs/multimedia_keys.conf on the games card and restart.

MARK=${CARTSHELF_BRI_MARK:-/var/run/cartshelf-brightness-key}
OLD_MARK=${CARTSHELF_BRI_OLD_MARK:-/var/run/retroshelf-brightness-key}  # OLD-NAME: read by CartShelf builds from before the rename
HELD=${CARTSHELF_HELD:-/var/run/volume-button.held}         # Knulli's: volume-button-release deletes it when the key is let go
if [ -z "$CARTSHELF_HELD" ] && grep -q 'volume-button-state\.flag' "${CARTSHELF_VOLUME_BUTTON:-/usr/bin/volume-button}" 2>/dev/null; then
	HELD=/var/run/volume-button-state.flag                  # older Knulli (Gladiator II, RG35XX SP 2026-12-15) names it so (osd.knulli_held)
fi
LOOP=${CARTSHELF_BRI_LOOP:-/var/run/cartshelf-brightness-loop}
DOWN=${CARTSHELF_KEY_DOWN:-/var/run/cartshelf-volume-key.down}   # a volume key is down since (time); gone when let go
UP=${CARTSHELF_KEY_UP:-/var/run/cartshelf-volume-key.up}         # the last time one was let go
VB=${CARTSHELF_VOLUME_BUTTON:-/usr/bin/volume-button}                    # Knulli's (tests: a fake one)
VBR=${CARTSHELF_VOLUME_BUTTON_RELEASE:-/usr/bin/volume-button-release}
RA_CHECK=${CARTSHELF_RA_CHECK:-pidof retroarch}              # is a RetroArch game running (tests: a made-up one)
NC=${CARTSHELF_NC:-nc}                                        # GNU netcat 0.7.1 on the SP
RA_PORT=${CARTSHELF_RA_PORT:-55355}
AUDIO=${CARTSHELF_AUDIO:-knulli-audio batocera-audio}         # the first one there reads the volume
SETTLE=${CARTSHELF_NOTE_SETTLE:-0.3}                          # s after the release: the last step lands first
CARD=${CARTSHELF_LEVEL_BAR:-/var/run/cartshelf-level-bar}      # CartShelf's level card can show: its watcher's pid (above)
PROC=${CARTSHELF_PROC:-/proc}
NOTE=${CARTSHELF_LEVEL_NOTE:-/var/run/cartshelf-level-note}   # in RetroArch games: "skipped N sent M" (one line; the SP test reads it)
TAP=30               # cs: an UP this little before a press's DOWN was that same tap (its release ran first)
TOP=254              # the brightest raw value `brightness set` keeps (255 becomes 200)
FIRST=${CARTSHELF_BRI_FIRST:-0.4}     # s held before the steps repeat ...
EVERY=${CARTSHELF_BRI_EVERY:-0.15}    # ... then one step this often

HOLD_MAX=${CARTSHELF_HOLD_MAX:-15}    # s: a volume key can't be held longer than this (its release was lost)
PY=${CARTSHELF_PYTHON:-python3}
INPUTS=${CARTSHELF_INPUTS:-/dev/input}
# ends (0) once no input device has a volume key (114, 115) down, asked every 0.25 s, twice in a row (the key's own release
# comes first), or after HOLD_MAX; ends 3 at once when no device can be asked
KEYS_UP='
import fcntl, glob, os, sys, time
fds = []
for p in glob.glob(sys.argv[1] + "/event*"):
    try:
        fds.append(os.open(p, os.O_RDONLY | os.O_NONBLOCK))
    except OSError:
        pass
def down():
    asked = False
    for fd in fds:
        b = bytearray(96)
        try:
            fcntl.ioctl(fd, 0x80604518, b)
        except OSError:
            continue
        asked = True
        if b[14] & 12:
            return True
    return False if asked else None
if down() is None:
    sys.exit(3)
end, ups = time.monotonic() + float(sys.argv[2]), 0
while ups < 2 and time.monotonic() < end:
    ups = ups + 1 if down() is False else 0
    time.sleep(0.25)
'

CLOCK=${CARTSHELF_CLOCK:-}   # tests only: a file holding the time, so the order of the handlers decides, never how fast a PC starts them

now_cs() {   # time since boot in hundredths of a second
	if [ -n "$CLOCK" ]; then
		read -r up < "$CLOCK"
		echo "$up"
		return
	fi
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

volume_pct() {   # the system volume in % (the first number knulli-audio / batocera-audio answers)
	for a in $AUDIO; do
		command -v "$a" > /dev/null 2>&1 || continue
		v=$("$a" getSystemVolume 2>/dev/null | sed -n 's/[^0-9]*\([0-9][0-9]*\).*/\1/p' | head -n 1)
		[ -n "$v" ] || return 1
		[ "$v" -gt 100 ] && v=100
		echo "$v"
		return 0
	done
	return 1
}

card_shows() {   # CartShelf's level card shows the level instead: the mark names a live in-game watcher
	[ -f "$CARD" ] || return 1
	read -r w < "$CARD" 2>/dev/null || return 1
	case "$w" in ''|*[!0-9]*) return 1 ;; esac
	tr '\0' ' ' 2>/dev/null < "$PROC/$w/cmdline" | grep -q 'cartshelf\.ingame\.watcher'
}

count_note() {   # $1 = skipped | sent: one more of it in NOTE (one line, rewritten: it never grows)
	s=0
	m=0
	[ -f "$NOTE" ] && read -r _ s _ m < "$NOTE" 2>/dev/null
	case "$s" in ''|*[!0-9]*) s=0 ;; esac
	case "$m" in ''|*[!0-9]*) m=0 ;; esac
	if [ "$1" = skipped ]; then s=$((s + 1)); else m=$((m + 1)); fi
	echo "skipped $s sent $m" > "$NOTE"
}

ra_note() {   # $1 = when the key went down (cs). In a RetroArch game only: its level, once, as RetroArch's message
	$RA_CHECK > /dev/null 2>&1 || return 0
	sleep "$SETTLE"
	if card_shows; then                            # (asked after the settle: a card refused at this press has taken its mark away)
		count_note skipped
		return 0
	fi
	what=Volume
	if [ -f "$MARK" ] && read -r m < "$MARK" 2>/dev/null; then
		gap=$(( $1 - m ))
		[ "$gap" -lt 0 ] && gap=$(( -gap ))
		[ "$gap" -lt 40 ] && what=Brightness     # a brightness press (MENU + volume) marked the same moment
	fi
	if [ "$what" = Brightness ]; then
		pct=$(light_pct) || return 0
	else
		pct=$(volume_pct) || return 0
	fi
	printf 'SHOW_MSG %s %s%%' "$what" "$pct" | "$NC" -u -n -c -w 1 127.0.0.1 "$RA_PORT" > /dev/null 2>&1
	count_note sent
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
	if ! still_down; then
		"$VBR"
		return
	fi
	let_go_later "$(cat "$DOWN" 2>/dev/null)" < /dev/null > /dev/null 2>&1 &
}

let_go_later() {   # $1 = this press's DOWN: the same press still "down" with the key up, or after HOLD_MAX = its release was lost
	sleep 1                                        # an ordinary press is over by then: Python only for a real hold (or a lost release)
	same_press "$1" || return 0
	"$PY" -I -S -c "$KEYS_UP" "$INPUTS" "$HOLD_MAX" || sleep "$HOLD_MAX"
	if same_press "$1"; then
		now_cs > "$UP"
		rm -f "$DOWN"
		"$VBR"
	fi
}

same_press() {   # the press that wrote $1 into DOWN is still the one down
	still_down && [ "$(cat "$DOWN" 2>/dev/null)" = "$1" ]
}

bri_step() {   # $1 up / down: to the next 5 % step, 5 to 100 %, then 1 % as the last step down; false at an end (or unreadable)
	pct=$(light_pct) || return 1
	if [ "$1" = up ]; then
		new=$(( (pct / 5 + 1) * 5 ))
		[ "$new" -gt 100 ] && new=100
	elif [ "$pct" -le 5 ]; then
		new=1                        # 5 % (or anything under it) -> 1 %, the dimmest step (owner, 2026-12-01)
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
		{ read -r went < "$DOWN"; } 2> /dev/null || went=""
		now_cs > "$UP"
		rm -f "$DOWN"
		"$VBR"                                      # Knulli's release first: the repeat stops as soon as it can
		rc=$?
		[ -n "$went" ] || went=$(now_cs)            # (a quick tap's release can run before its press wrote DOWN)
		ra_note "$went" < /dev/null > /dev/null 2>&1 &   # in the background: the release never waits
		exit $rc
		;;
	*)
		echo "usage: $0 volup|voldown|briup|bridown|release" >&2
		exit 1
		;;
esac
