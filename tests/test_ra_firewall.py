"""RetroArch's network commands only from the handheld itself (owner 2026-12-01: "Build the firewall fix"). RetroArch 1.22.2 listens on
0.0.0.0:55355 (UDP, no password), so device/knulli/ra-firewall.sh drops that port unless it comes in on lo, and the in-game menu's
knulli.conf line is only written while the rule is confirmed ("no rule, no line"). Made-up iptables / nft; nothing real is touched."""
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf.ingame import firewall, setting  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "device" / "knulli" / "ra-firewall.sh"
CUSTOM = ROOT / "device" / "knulli" / "custom.sh"
SH = shutil.which("sh")
IPTABLES = """#!/bin/sh
# made-up iptables: the INPUT rules are lines in $RULES; -C asks, -I adds; every call is logged
echo "$*" >> "$CALLS"
[ -n "$IPT_BROKEN" ] && exit 1
op=$1; shift
touch "$RULES"
case "$op" in
	-C) grep -qxF -- "$*" "$RULES" ;;
	-I) echo "$*" >> "$RULES" ;;
	*) exit 2 ;;
esac
"""
NFT = """#!/bin/sh
# made-up nft: "list chain inet cartshelf input" prints the rules added with "add rule inet cartshelf input ..."
echo "$*" >> "$CALLS"
touch "$RULES"
case "$1 $2" in
	"list chain") [ -s "$RULES" ] || exit 1; echo "table inet cartshelf {"; sed 's/^/\t\t/' "$RULES"; echo "}" ;;
	"add rule") shift 5; echo "$*" >> "$RULES" ;;
	"add table"|"add chain") ;;
esac
"""


@unittest.skipUnless(SH, "no sh")
class Script(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.calls, self.rules = self.d / "calls", self.d / "rules"
        self.env = dict(os.environ, CALLS=str(self.calls), RULES=str(self.rules),
                        CARTSHELF_IPTABLES=str(self.d / "no-iptables"), CARTSHELF_NFT=str(self.d / "no-nft"))

    def tool(self, name, body):
        p = self.d / name
        p.write_bytes(body.encode())
        os.chmod(p, 0o755)
        return str(p)

    def run_it(self, what):
        return subprocess.run([SH, str(SCRIPT), what], env=self.env, capture_output=True, timeout=30).returncode

    def test_iptables_rule_added_once(self):
        self.env["CARTSHELF_IPTABLES"] = self.tool("iptables", IPTABLES)
        self.assertEqual(self.run_it("check"), 1)                          # not there yet
        self.assertEqual(self.run_it("ensure"), 0)
        self.assertEqual(self.rules.read_text().splitlines(), ["INPUT -p udp --dport 55355 ! -i lo -j DROP"])
        self.assertEqual(self.run_it("ensure"), 0)                         # there already: never a second copy
        self.assertEqual(len(self.rules.read_text().splitlines()), 1)
        self.assertEqual(self.run_it("check"), 0)
        self.assertNotIn("-D", self.calls.read_text())                     # it only ever adds or asks

    def test_nft_when_there_is_no_iptables(self):
        self.env["CARTSHELF_NFT"] = self.tool("nft", NFT)
        self.assertEqual(self.run_it("ensure"), 0)
        self.assertIn('iifname != lo udp dport 55355 drop', self.rules.read_text())
        self.assertEqual(self.run_it("ensure"), 0)
        self.assertEqual(self.rules.read_text().count("udp dport 55355"), 1)

    def test_a_broken_iptables_falls_back_to_nft(self):
        self.env.update(CARTSHELF_IPTABLES=self.tool("iptables", IPTABLES), IPT_BROKEN="1", CARTSHELF_NFT=self.tool("nft", NFT))
        self.assertEqual(self.run_it("ensure"), 0)
        self.assertIn("udp dport 55355", self.rules.read_text())

    def test_no_firewall_at_all_says_so(self):
        self.assertEqual(self.run_it("ensure"), 1)
        self.assertEqual(self.run_it("check"), 1)
        self.env["CARTSHELF_IPTABLES"] = self.tool("iptables", IPTABLES)
        self.env["IPT_BROKEN"] = "1"                                       # there, but the kernel says no
        self.assertEqual(self.run_it("ensure"), 1)

    def test_usage(self):
        self.assertEqual(self.run_it("flush"), 2)


class FromPython(unittest.TestCase):
    def test_ensure_answers_with_the_scripts_exit(self):
        seen = []

        def run(cmd, **kw):
            seen.append((cmd, kw.get("timeout")))
            return subprocess.CompletedProcess(cmd, 0 if len(seen) == 1 else 1)
        self.assertTrue(firewall.ensure(run=run))
        self.assertFalse(firewall.ensure(run=run))
        self.assertEqual(seen[0], (["/bin/sh", str(firewall.SCRIPT), "ensure"], firewall.TIMEOUT))
        self.assertTrue(firewall.SCRIPT.is_file())

    def test_never_raises(self):
        def boom(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, 5)
        self.assertFalse(firewall.ensure(run=boom))
        self.assertFalse(firewall.ensure(run=lambda *a, **k: (_ for _ in ()).throw(OSError("no sh"))))
        self.assertFalse(firewall.ensure(script=Path("/nowhere/ra-firewall.sh")))


class Conf:
    def __init__(self, line=""):
        self.d, self.log = ({setting.retroarch.KNULLI_KEY: line} if line else {}), []

    def get(self, key, default=None):
        return self.d.get(key, default)

    def set(self, key, value):
        self.log.append(("set", value))
        if value:
            self.d[key] = value
        else:
            self.d.pop(key, None)


class Gate(unittest.TestCase):
    """No rule, no line: the knulli.conf line that turns RetroArch's commands on is written only after the rule is confirmed."""

    def cfg(self, on):
        return types.SimpleNamespace(ingame_menu=on)

    def test_the_rule_comes_first_then_the_line(self):
        conf = Conf()
        setting.apply(self.cfg(True), conf, guard=lambda: conf.log.append(("rule",)) or True)
        self.assertEqual(conf.log, [("rule",), ("set", "true")])
        self.assertEqual(conf.get(setting.retroarch.KNULLI_KEY), "true")

    def test_no_rule_no_line(self):
        conf = Conf("true")                                         # the line from before (the owner's SP today)
        setting.apply(self.cfg(True), conf, guard=lambda: False)
        self.assertIsNone(conf.get(setting.retroarch.KNULLI_KEY))
        conf = Conf()
        setting.apply(self.cfg(True), conf, guard=lambda: False)
        self.assertEqual(conf.log, [])                              # nothing written when nothing changes

    def test_off_never_asks_for_the_rule_and_removes_the_line(self):
        conf = Conf("true")
        setting.apply(self.cfg(False), conf, guard=lambda: self.fail("the rule isn't needed when Off"))
        self.assertIsNone(conf.get(setting.retroarch.KNULLI_KEY))

    def test_the_default_guard_is_the_firewall_script(self):
        conf = Conf()
        with mock.patch.object(firewall, "ensure", return_value=False) as ensure:
            setting.apply(self.cfg(True), conf)
        ensure.assert_called_once_with()
        self.assertIsNone(conf.get(setting.retroarch.KNULLI_KEY))

    def test_before_every_game_the_rule_and_line_again(self):
        conf = Conf("true")
        app = types.SimpleNamespace(cfg=types.SimpleNamespace(ingame_menu=True, data_dir="x"), device=types.SimpleNamespace(conf=conf),
                                    state=None)
        game = types.SimpleNamespace(title="Kirby", system=None, key="k")
        with mock.patch.object(setting, "here", return_value=True), mock.patch.object(firewall, "ensure", return_value=False), \
                mock.patch("cartshelf.ingame.kit.prepare") as prep:
            setting.prepare(app, game)
        self.assertIsNone(conf.get(setting.retroarch.KNULLI_KEY))   # the rule was gone: the line went before the game started
        prep.assert_called_once()
        app.cfg.ingame_menu = False
        with mock.patch.object(setting, "here", return_value=True), mock.patch("cartshelf.ingame.kit.prepare") as prep:
            setting.prepare(app, game)
        prep.assert_not_called()


class Boot(unittest.TestCase):
    def test_custom_sh_adds_the_rule_first_thing(self):
        """At every boot (the rule isn't stored), before anything else, also when CartShelf is turned off: a knulli.conf line from
        before would otherwise turn the commands on with no rule. No rule: the line is turned off."""
        s = CUSTOM.read_text(encoding="utf-8")
        start = s.index("start)\n")
        self.assertLess(s.index("\tra_guard\n", start), s.index('[ -f "$DATA/disable" ]', start))
        guard = s[s.index("ra_guard() {"):s.index("}\n", s.index("ra_guard() {"))]
        self.assertIn('/bin/sh "$fw" ensure', guard)
        self.assertIn('"$KSS" global.retroarch.network_cmd_enable false', guard)
        self.assertIn("KSS=$KB/knulli-settings-set", s)          # (batocera-settings-set only where Knulli's isn't: Gladiator II)


if __name__ == "__main__":
    unittest.main()
