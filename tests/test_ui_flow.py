"""The refresh-rate flow from the panel's selectors to what Hyprland reports.

1-4  pick a display, resolution and refresh label with the panel's own JS
     (tests/ui_flow.js runs Model.js the way Screens.qml does)
5    display-ctl validates the mode
6-8  the chunk sent to `hyprctl eval` and what the fake Hyprland adopts
9-10 the state read back afterwards, as the panel would show it
11   Keep or Revert

Same sandbox as test_cli_integration: temp HOME, fake hyprctl, no system tools.
"""

import json
import os
import shutil
import subprocess
import unittest

import test_cli_integration as base

NODE = shutil.which("node")
FLOW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui_flow.js")
MSI_SELECTOR = 'output = "desc:Microstep MSI G2422C BB3H134700474"'
ASUS_SELECTOR = 'output = "desc:ASUSTek COMPUTER INC VG30VQL1A R4LMDW008853"'


@unittest.skipUnless(NODE and {"python3", "lua"} <= set(base.TOOLS), "needs node, python3 and lua")
class RefreshFlow(unittest.TestCase):
    setUp = base.Cli.setUp
    tearDown = base.Cli.tearDown
    save_state = base.Cli.save_state
    load_state = base.Cli.load_state
    ctl = base.Cli.ctl
    env = base.Cli.env
    text = base.Cli.text
    store = base.Cli.store
    watchdog_pids = base.Cli.watchdog_pids
    kill_watchdogs = base.Cli.kill_watchdogs

    def live(self, name):
        return next(m for m in self.load_state()["monitors"] if m["name"] == name)

    def payload(self, name, resolution, refresh):
        code, state, err = self.ctl("state")
        self.assertEqual(code, 0, err)
        out = subprocess.run([NODE, FLOW, name, resolution, refresh], input=json.dumps(state),
                             capture_output=True, text=True, check=True)
        return json.loads(out.stdout)

    def mode_of(self, payload, name):
        return next(m for m in payload["monitors"] if m["name"] == name)["mode"]

    def test_selector_labels_are_the_advertised_rates(self):
        code, state, _ = self.ctl("state")
        by = {m["name"]: m for m in state["monitors"]}
        msi = [r["label"] for g in by["DP-2"]["resolutions"] for r in g["refreshes"]]
        asus = [r["label"] for g in by["DP-3"]["resolutions"] for r in g["refreshes"]]
        self.assertIn("180 Hz", msi)
        self.assertIn("143.98 Hz", msi)
        self.assertIn("200.01 Hz", asus)
        self.assertEqual(by["DP-3"]["mode"], "2560x1080@200.01")
        self.assertEqual(by["DP-2"]["mode"], "1920x1080@60.00")

    def test_selection_reaches_the_payload_unrounded(self):
        body = self.payload("DP-2", "1920 × 1080", "143.98 Hz")
        self.assertEqual(self.mode_of(body, "DP-2"), "1920x1080@143.98")
        self.assertEqual(self.mode_of(body, "DP-3"), "2560x1080@200.01")
        self.assertEqual(len(body["configHash"]), 64)
        dp2 = next(m for m in body["monitors"] if m["name"] == "DP-2")
        self.assertEqual((dp2["x"], dp2["y"]), (2560, 0))

    def test_without_consent_apply_is_refused_and_says_why(self):
        # What happened on the real desk: Apply reached display-ctl, which
        # refused for want of consent; nothing changed.
        body = self.payload("DP-2", "1920 × 1080", "180 Hz")
        code, data, _ = self.ctl("apply", "--preview", json.dumps(body))
        self.assertEqual(code, 3)
        self.assertEqual(data["error"]["code"], "consent_required")
        self.assertFalse(data["plan"]["blocked"])
        self.assertEqual(self.live("DP-2")["refreshRate"], 60.0)
        self.assertNotIn("evals", self.load_state())
        with open(os.path.join(self.home, ".local/state/im0001gt.screens/ctl.log")) as fh:
            entries = [json.loads(line) for line in fh]
        self.assertEqual([(e["cmd"], e["error"], e["rc"]) for e in entries],
                         [("apply", "consent_required", 3)])

    def test_read_only_commands_are_not_logged(self):
        self.ctl("state")
        self.ctl("inspect")
        self.assertFalse(os.path.exists(os.path.join(self.home, ".local/state/im0001gt.screens/ctl.log")))

    def test_180_hz_end_to_end_then_revert(self):
        self.ctl("consent", "grant")
        body = self.payload("DP-2", "1920 × 1080", "180 Hz")
        code, data, err = self.ctl("apply", "--preview", json.dumps(body))
        self.assertEqual(code, 0, err)
        chunk = self.load_state()["runtime"][-1]
        rules = [line for line in chunk.splitlines() if line.startswith("hl.monitor")]
        self.assertEqual(len(rules), 2)
        msi = next(r for r in rules if MSI_SELECTOR in r)
        asus = next(r for r in rules if ASUS_SELECTOR in r)
        self.assertIn('mode = "1920x1080@180.00"', msi)
        self.assertIn('position = "2560x0"', msi)
        self.assertIn('mode = "2560x1080@200.01"', asus)
        self.assertEqual(self.text(), base.USER_MONITORS_LUA)
        self.assertAlmostEqual(self.live("DP-2")["refreshRate"], 180.0, delta=0.1)
        shown = {m["name"]: m for m in self.ctl("state")[1]["monitors"]}
        self.assertEqual(shown["DP-2"]["mode"], "1920x1080@180.00")
        code, data, _ = self.ctl("revert")
        self.assertEqual(data["transaction"], "reverted")
        self.assertEqual(self.live("DP-2")["refreshRate"], 60.0 - 0.004)
        self.assertEqual(self.text(), base.USER_MONITORS_LUA)

    def test_fractional_rate_end_to_end_then_keep(self):
        self.ctl("consent", "grant")
        body = self.payload("DP-2", "1920 × 1080", "143.98 Hz")
        code, _, err = self.ctl("apply", "--preview", json.dumps(body))
        self.assertEqual(code, 0, err)
        self.assertAlmostEqual(self.live("DP-2")["refreshRate"], 143.98, delta=0.1)
        code, data, _ = self.ctl("confirm")
        self.assertEqual(data["transaction"], "kept")
        self.assertIn('mode = "1920x1080@143.98"', self.text())

    def test_hardware_refusal_is_caught_and_undone(self):
        self.ctl("consent", "grant")
        state = self.load_state()
        state["reject"] = ["DP-2"]
        self.save_state(state)
        body = self.payload("DP-2", "1920 × 1080", "180 Hz")
        code, data, _ = self.ctl("apply", "--preview", json.dumps(body))
        self.assertEqual(code, 4)
        mism = data["error"]["details"]["mismatches"]
        self.assertEqual((mism[0]["monitor"], mism[0]["field"], mism[0]["wanted"]), ("DP-2", "refresh", 180.0))
        self.assertEqual(data["error"]["details"]["rollback"], "reverted")
        self.assertAlmostEqual(self.live("DP-2")["refreshRate"], 60.0, delta=0.1)
        self.assertEqual(self.watchdog_pids(), [])

    def test_runtime_enable_clears_an_inherited_disabled_rule_and_keep_persists(self):
        disabled_rule = 'hl.monitor({ output = "desc:Microstep MSI G2422C BB3H134700474", disabled = true })'
        subprocess.run(["hyprctl", "eval", disabled_rule], env=self.env(), check=True,
                       capture_output=True, text=True)
        self.assertTrue(self.live("DP-2")["disabled"])

        self.ctl("consent", "grant")
        body = self.payload("DP-2", "1920 × 1080", "60 Hz")
        next(m for m in body["monitors"] if m["name"] == "DP-2")["enabled"] = True
        code, data, err = self.ctl("apply", "--preview", json.dumps(body))
        self.assertEqual(code, 0, err)
        runtime = self.load_state()["runtime"][-1]
        self.assertIn('output = "desc:Microstep MSI G2422C BB3H134700474", disabled = false,', runtime)
        self.assertFalse(self.live("DP-2")["disabled"])

        code, data, err = self.ctl("confirm")
        self.assertEqual(code, 0, err)
        self.assertEqual(data["transaction"], "kept")
        self.assertFalse(self.live("DP-2")["disabled"])
        self.assertIn('mode = "1920x1080@60.00"', self.text())

    def test_revert_restores_a_persistently_disabled_output(self):
        with open(os.path.join(self.home, ".config/hypr/monitors.lua"), "a") as fh:
            fh.write('\nhl.monitor({ output = "desc:Microstep MSI G2422C BB3H134700474", disabled = true })\n')
        self.ctl("consent", "grant")
        disabled_rule = 'hl.monitor({ output = "desc:Microstep MSI G2422C BB3H134700474", disabled = true })'
        subprocess.run(["hyprctl", "eval", disabled_rule], env=self.env(), check=True,
                       capture_output=True, text=True)
        body = self.payload("DP-2", "1920 × 1080", "60 Hz")
        next(m for m in body["monitors"] if m["name"] == "DP-2")["enabled"] = True
        code, _, err = self.ctl("apply", "--preview", json.dumps(body))
        self.assertEqual(code, 0, err)
        self.assertFalse(self.live("DP-2")["disabled"])

        code, data, err = self.ctl("revert")
        self.assertEqual(code, 0, err)
        self.assertEqual(data["transaction"], "reverted")
        self.assertTrue(self.live("DP-2")["disabled"])


if __name__ == "__main__":
    unittest.main()
