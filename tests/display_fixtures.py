"""Shared fixtures: the two displays on the test desk and a sandboxed display-ctl.

Every test using Sandbox runs against files in a temporary directory. Hyprland is replaced
by an in-process fake (hypr_json / reload_hypr / config_errors); no test talks
to a real compositor. What the fake cannot show is listed in
docs/CONFIG-SAFETY.md under "Not covered by tests".
"""

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from test_workspaces import load_ctl

HERE = os.path.dirname(os.path.abspath(__file__))
LUA = shutil.which("lua") or shutil.which("lua5.4")

# The two displays on the desk this work was done for, as hyprctl reports them.
MSI_MODES = [
    "1920x1080@60.00Hz", "1920x1080@180.00Hz", "1920x1080@165.00Hz", "1920x1080@143.98Hz",
    "1920x1080@119.93Hz", "1920x1080@119.88Hz", "1920x1080@59.94Hz", "1280x720@59.94Hz",
]
ASUS_MODES = [
    "2560x1080@59.98Hz", "2560x1080@200.01Hz", "2560x1080@179.92Hz", "2560x1080@164.95Hz",
    "2560x1080@143.94Hz", "2560x1080@100.00Hz", "1920x1080@60.00Hz",
]
MSI_DESC = "Microstep MSI G2422C BB3H134700474"
ASUS_DESC = "ASUSTek COMPUTER INC VG30VQL1A R4LMDW008853"

USER_MONITORS_LUA = """-- See https://wiki.hypr.land/Configuring/Basics/Monitors/
local omarchy_gdk_scale = 2
local omarchy_monitor_scale = "auto"

hl.env("GDK_SCALE", tostring(omarchy_gdk_scale))
hl.monitor({ output = "", mode = "preferred", position = "auto", scale = omarchy_monitor_scale })

-- ASUS: force 200Hz.
hl.monitor({ output = "DP-3", mode = "2560x1080@200", position = "0x0", scale = 1 })
"""


def live_msi(refresh=60.0, x=2560, y=0, scale=1.0, transform=0, disabled=False):
    return {
        "name": "DP-2", "description": MSI_DESC, "width": 1920, "height": 1080,
        "refreshRate": refresh, "x": x, "y": y, "scale": scale, "transform": transform,
        "disabled": disabled, "availableModes": list(MSI_MODES), "vrr": False,
        "colorManagementPreset": "srgb", "currentFormat": "XRGB8888",
    }


def live_asus(refresh=200.006, x=0, y=0, scale=1.0):
    return {
        "name": "DP-3", "description": ASUS_DESC, "width": 2560, "height": 1080,
        "refreshRate": refresh, "x": x, "y": y, "scale": scale, "transform": 0,
        "disabled": False, "availableModes": list(ASUS_MODES), "vrr": False,
        "colorManagementPreset": "srgb", "currentFormat": "XRGB8888",
    }


def want_msi(mode="1920x1080@180.00", x=2560, y=0, scale=1.0, transform=0):
    return {"name": "DP-2", "description": MSI_DESC, "mode": mode, "x": x, "y": y,
            "scale": scale, "transform": transform, "vrr": 0, "enabled": True}


def want_asus(mode="2560x1080@200.01"):
    return {"name": "DP-3", "description": ASUS_DESC, "mode": mode, "x": 0, "y": 0,
            "scale": 1.0, "transform": 0, "vrr": 0, "enabled": True}


class Sandbox(unittest.TestCase):
    """A display-ctl whose every path lives in a temp dir, with a fake Hyprland."""

    def setUp(self):
        self.ctl = load_ctl()
        self.tmp = tempfile.mkdtemp()
        c = self.ctl
        c.BACKUP_DIR = os.path.join(self.tmp, "state")
        os.makedirs(c.BACKUP_DIR)
        c.PROFILES_PATH = os.path.join(c.BACKUP_DIR, "profiles.json")
        c.ORIGINAL_BACKUP = os.path.join(c.BACKUP_DIR, "original-monitors.lua")
        c.REVERT_LUA = os.path.join(c.BACKUP_DIR, "revert-monitors.lua")
        c.PANEL_STATE = os.path.join(c.BACKUP_DIR, "panel.json")
        c.WORKSPACES_JSON = os.path.join(c.BACKUP_DIR, "workspaces.json")
        os.makedirs(os.path.join(self.tmp, "hypr"))
        c.MONITORS_LUA = os.path.join(self.tmp, "hypr", "monitors.lua")
        c.BINDINGS_LUA = os.path.join(self.tmp, "hypr", "bindings.lua")
        c.SHELL_JSON = os.path.join(self.tmp, "omarchy", "shell.json")
        c.LAYOUTS_DIR = os.path.join(self.tmp, "layouts")
        c.TOGGLES_HYPR_DIR = os.path.join(self.tmp, "toggles")
        c.OMARCHY_PLUGINS_DIR = os.path.join(self.tmp, "plugins")
        c.BRIGHTNESS_LINK = os.path.join(self.tmp, "bin", "omarchy-brightness-display")
        c.INTERNAL_TOGGLE = os.path.join(c.TOGGLES_HYPR_DIR, "internal-monitor-disable.lua")
        c.VERIFY_ATTEMPTS = 2
        c.VERIFY_DELAY = 0
        with open(c.MONITORS_LUA, "w", encoding="utf-8") as fh:
            fh.write(USER_MONITORS_LUA)
        os.chmod(c.MONITORS_LUA, 0o644)
        # Fake Hyprland. `base` is the desk the user's own rules give; `adopt`
        # is how Hyprland treats Screens' rules (None: it does not take them).
        # Screens' rules count when they were added with eval or are in the
        # file; a reload drops eval'd ones, as ConfigManager does.
        self.base = [live_asus(), live_msi()]
        self.live = copy.deepcopy(self.base)
        self.adopt = None
        self.reloads = 0
        self.evals = 0
        self.errors = ""
        self.spawned = []
        c.hypr_json = lambda args: copy.deepcopy(self.live) if args[:1] == ["monitors"] else []
        c.reload_hypr = self._reload
        c.config_errors = lambda: self.errors
        c.run = self._run
        c.spawn_watchdog = lambda txid: self.spawned.append(txid) or 4242
        c.detect_conflicts = lambda: {}
        c.drm_connected_names = lambda: ["DP-2", "DP-3"]
        c.sync_internal_overlay = lambda monitors: None
        c.wake_new_outputs = lambda monitors, prev: None
        c.write_workspaces_json = lambda *a, **k: None
        c.process_named = lambda name: False
        c.snapshot = lambda: {"monitors": []}
        c.ensure_original_backup = lambda text=None: True

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _screens_rules(self):
        return self.adopt(copy.deepcopy(self.base)) if self.adopt else copy.deepcopy(self.base)

    def _reload(self):
        self.reloads += 1
        in_file = "BEGIN im0001gt.screens" in self.text()
        self.live = self._screens_rules() if in_file else copy.deepcopy(self.base)

    def _run(self, cmd, timeout=4):
        if cmd[:1] == ["omarchy-hyprland-reload-guard"]:
            return subprocess.CompletedProcess(cmd, 1, "", "")  # not paused
        if cmd[:2] == ["hyprctl", "eval"] and "hl.monitor" in cmd[2]:
            self.evals += 1
            self.live = self._screens_rules()
        return subprocess.CompletedProcess(cmd, 0, "ok", "")

    def text(self):
        with open(self.ctl.MONITORS_LUA, encoding="utf-8") as fh:
            return fh.read()

    def grant(self):
        self.ctl.grant_consent()

    def tree(self):
        out = {}
        for root, _, files in os.walk(self.tmp):
            for name in files:
                path = os.path.join(root, name)
                with open(path, "rb") as fh:
                    out[path] = fh.read()
        return out

    def run_cmd(self, fn, *args, **kwargs):
        """Call a command function, capture its JSON stdout."""
        import io
        from contextlib import redirect_stdout, redirect_stderr
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(io.StringIO()):
            code = fn(*args, **kwargs)
        out = buf.getvalue().strip()
        return code, (json.loads(out) if out else None)
