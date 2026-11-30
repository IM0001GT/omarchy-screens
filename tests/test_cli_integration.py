"""display-ctl as a real process: temp HOME, fake hyprctl, no system tools.

PATH holds only the fake hyprctl, stubs that fail for every Omarchy command,
and python3 / lua / luac. Nothing here can reach the real compositor or the
real home directory.
"""

import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
import unittest

from display_fixtures import ASUS_DESC, ASUS_MODES, MSI_DESC, MSI_MODES, USER_MONITORS_LUA

HERE = os.path.dirname(os.path.abspath(__file__))
CTL = os.path.join(os.path.dirname(HERE), "scripts", "display-ctl")
TOOLS = [t for t in ("python3", "lua", "luac") if shutil.which(t)]


@unittest.skipUnless({"python3", "lua"} <= set(TOOLS), "needs python3 and lua")
class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(os.path.join(self.home, ".config/hypr"))
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        for tool in TOOLS:
            os.symlink(shutil.which(tool), os.path.join(self.bin, tool))
        hyprctl = os.path.join(self.bin, "hyprctl")
        with open(hyprctl, "w") as fh:
            fh.write("#!/bin/sh\nexec python3 %s \"$@\"\n" % os.path.join(HERE, "fake_hyprctl.py"))
        os.chmod(hyprctl, 0o755)
        for name in ("omarchy", "omarchy-shell", "omarchy-plugin-list", "hyprmoncfg",
                     "omarchy-hyprland-monitor-internal"):
            path = os.path.join(self.bin, name)
            with open(path, "w") as fh:
                fh.write("#!/bin/sh\nexit 1\n")
            os.chmod(path, 0o755)
        self.monitors_lua = os.path.join(self.home, ".config/hypr/monitors.lua")
        with open(self.monitors_lua, "w") as fh:
            fh.write(USER_MONITORS_LUA)
        os.chmod(self.monitors_lua, 0o644)
        self.state = os.path.join(self.tmp, "hypr-state.json")
        self.save_state({"monitors": [
            {"name": "DP-3", "description": ASUS_DESC, "make": "ASUSTek COMPUTER INC", "model": "VG30VQL1A",
             "width": 2560, "height": 1080, "refreshRate": 200.006, "x": 0, "y": 0, "scale": 1.0,
             "transform": 0, "disabled": False, "focused": True, "availableModes": list(ASUS_MODES),
             "vrr": False, "colorManagementPreset": "srgb", "currentFormat": "XRGB8888"},
            {"name": "DP-2", "description": MSI_DESC, "make": "Microstep", "model": "MSI G2422C",
             "width": 1920, "height": 1080, "refreshRate": 60.0, "x": 2560, "y": 0, "scale": 1.0,
             "transform": 0, "disabled": False, "focused": False, "availableModes": list(MSI_MODES),
             "vrr": False, "colorManagementPreset": "srgb", "currentFormat": "XRGB8888"},
        ], "reject": [], "errors": ""})
        self.extra_env = {"HYPRLAND_INSTANCE_SIGNATURE": "test-session"}

    def tearDown(self):
        self.kill_watchdogs()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def store(self):
        path = os.path.join(self.home, ".local/state/im0001gt.screens/profiles.json")
        try:
            with open(path) as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def watchdog_pids(self):
        """Every live `display-ctl watch` started under this test's HOME."""
        pids = []
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open("/proc/%s/cmdline" % pid, "rb") as fh:
                    cmd = fh.read().split(b"\0")
                with open("/proc/%s/environ" % pid, "rb") as fh:
                    env = fh.read()
            except OSError:
                continue
            if b"watch" in cmd and CTL.encode() in cmd and ("HOME=" + self.home).encode() in env:
                pids.append(int(pid))
        return pids

    def kill_watchdogs(self):
        import signal
        for pid in self.watchdog_pids():
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass

    def save_state(self, data):
        with open(self.state, "w") as fh:
            json.dump(data, fh)

    def load_state(self):
        with open(self.state) as fh:
            return json.load(fh)

    def ctl(self, *args):
        env = self.env()
        out = subprocess.run(["python3", "-B", CTL, *args], env=env, capture_output=True,
                             text=True, timeout=60)
        data = json.loads(out.stdout) if out.stdout.strip().startswith("{") else None
        return out.returncode, data, out.stderr

    def env(self):
        env = {"HOME": self.home, "PATH": self.bin, "FAKE_HYPR_STATE": self.state,
               "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
        env.update(self.extra_env)
        return env

    def text(self):
        with open(self.monitors_lua) as fh:
            return fh.read()

    def home_tree(self):
        out = {}
        for root, _, files in os.walk(self.home):
            for name in files:
                with open(os.path.join(root, name), "rb") as fh:
                    out[os.path.relpath(os.path.join(root, name), self.home)] = fh.read()
        return out

    def draft(self, msi_mode="1920x1080@180.00"):
        code, data, _ = self.ctl("state")
        self.assertEqual(code, 0)
        mons = data["monitors"]
        for m in mons:
            if m["name"] == "DP-2":
                m["mode"] = msi_mode
        return {"monitors": mons, "configHash": data["safety"]["configHash"]}

    def test_inspect_touches_nothing_in_home(self):
        before = self.home_tree()
        code, data, _ = self.ctl("inspect")
        self.assertEqual(code, 0)
        self.assertEqual(self.home_tree(), before)
        self.assertEqual(data["consent"], "none")
        calls = [c[-1] if c else "" for c in self.load_state()["calls"]]
        self.assertNotIn("reload", calls)

    def test_opening_the_panel_writes_only_screens_own_state(self):
        os.makedirs(os.path.join(self.home, ".config/omarchy"))
        with open(os.path.join(self.home, ".config/omarchy/shell.json"), "w") as fh:
            fh.write('{"bar": {"layout": {"left": [{"id": "omarchy.workspaces"}]}}}\n')
        with open(os.path.join(self.home, ".config/hypr/bindings.lua"), "w") as fh:
            fh.write('o.bind("SUPER + slash", "Monitor scaling up", "omarchy-hyprland-monitor-scaling up")\n')
        own = os.path.join(".local", "state", "im0001gt.screens") + os.sep

        def outside_own_state():
            return {k: v for k, v in self.home_tree().items() if not k.startswith(own)}

        before = outside_own_state()
        self.ctl("state")
        self.ctl("recover-internal")
        self.ctl("claim")
        self.assertEqual(outside_own_state(), before)
        calls = self.load_state()["calls"]
        self.assertNotIn(["reload"], calls)

    def test_full_flow_consent_preview_keep(self):
        code, data, _ = self.ctl("apply", "--preview", json.dumps(self.draft()))
        self.assertEqual(code, 3)
        self.assertEqual(data["error"]["code"], "consent_required")
        self.assertEqual(self.text(), USER_MONITORS_LUA)

        code, data, _ = self.ctl("consent", "grant", data["plan"]["configHash"])
        self.assertEqual(code, 0)
        code, data, err = self.ctl("apply", "--preview", json.dumps(self.draft()))
        self.assertEqual(code, 0, err)
        self.assertEqual(data["transaction"], "pending")
        live = {m["name"]: m for m in self.load_state()["monitors"]}
        self.assertAlmostEqual(live["DP-2"]["refreshRate"], 180.0, delta=0.1)
        self.assertAlmostEqual(live["DP-3"]["refreshRate"], 200.01, delta=0.1)
        # The preview lives in the compositor only.
        self.assertEqual(self.text(), USER_MONITORS_LUA)

        code, data, _ = self.ctl("confirm")
        self.assertEqual(data["transaction"], "kept")
        self.assertIn('mode = "2560x1080@200.01"', self.text())
        self.assertEqual(os.stat(self.monitors_lua).st_mode & 0o777, 0o644)
        live = {m["name"]: m for m in self.load_state()["monitors"]}
        self.assertAlmostEqual(live["DP-2"]["refreshRate"], 180.0, delta=0.1)
        code, data, _ = self.ctl("verify-backups")
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])

    def test_display_that_does_not_take_the_mode_is_rolled_back(self):
        self.ctl("consent", "grant")
        state = self.load_state()
        state["reject"] = ["DP-2"]
        self.save_state(state)
        code, data, _ = self.ctl("apply", "--preview", json.dumps(self.draft()))
        self.assertEqual(code, 4)
        self.assertEqual(data["error"]["details"]["rollback"], "reverted")
        self.assertEqual(self.text(), USER_MONITORS_LUA)
        live = {m["name"]: m for m in self.load_state()["monitors"]}
        self.assertEqual(live["DP-2"]["refreshRate"], 60.0)

    def test_revert_if_due_after_deadline(self):
        self.ctl("consent", "grant")
        self.ctl("apply", "--preview", json.dumps(self.draft()))
        self.kill_watchdogs()
        profiles = os.path.join(self.home, ".local/state/im0001gt.screens/profiles.json")
        with open(profiles) as fh:
            store = json.load(fh)
        store["pendingRevert"]["deadline"] = time.time() - 1
        with open(profiles, "w") as fh:
            json.dump(store, fh)
        self.ctl("revert-if-due")
        self.assertEqual(self.text(), USER_MONITORS_LUA)
        live = {m["name"]: m for m in self.load_state()["monitors"]}
        # The user's own rules are back: DP-2 falls to the fallback's preferred mode.
        self.assertEqual(live["DP-2"]["refreshRate"], 60.0 - 0.004)

    def test_release_after_keep_returns_the_users_file(self):
        self.ctl("consent", "grant")
        self.ctl("apply", "--preview", json.dumps(self.draft()))
        self.ctl("confirm")
        with open(self.monitors_lua, "a") as fh:
            fh.write("-- my later note\n")
        code, data, _ = self.ctl("release")
        self.assertEqual(code, 0)
        self.assertEqual(data["monitors"], "removed")
        self.assertEqual(self.text(), USER_MONITORS_LUA + "-- my later note\n")

    def test_unadvertised_mode_is_refused_before_any_reload(self):
        self.ctl("consent", "grant")
        before = len(self.load_state()["calls"])
        code, data, _ = self.ctl("apply", "--preview", json.dumps(self.draft("1920x1080@240.00")))
        self.assertEqual(code, 2)
        self.assertEqual(data["error"]["code"], "mode_not_advertised")
        calls = self.load_state()["calls"][before:]
        self.assertNotIn(["reload"], calls)
        self.assertEqual(self.text(), USER_MONITORS_LUA)


if __name__ == "__main__":
    unittest.main()
