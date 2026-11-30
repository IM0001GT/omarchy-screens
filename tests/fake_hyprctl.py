#!/usr/bin/env python3
"""A stand-in for hyprctl, for the CLI integration tests only.

State lives in $FAKE_HYPR_STATE (JSON): {"monitors": [...], "reject": [names],
"errors": "", "calls": [...]}. `reload` resolves ~/.config/hypr/monitors.lua and
the toggles overlays through tests/hypr_rules_model.lua (the same rule order
Hyprland 0.56.2 uses) plus rules added with `eval`, then moves each display to its rule, but only to a mode
that display advertises and only if it is not listed in "reject" (a display
that does not take a mode it advertises). It never talks to a compositor.
"""

import fcntl
import glob
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.environ["FAKE_HYPR_STATE"]


def load():
    with open(STATE, encoding="utf-8") as fh:
        return json.load(fh)


def save(state):
    with open(STATE, "w", encoding="utf-8") as fh:
        json.dump(state, fh)


def resolve(state):
    """Run the config, then any rules added at runtime with eval, as Hyprland does."""
    home = os.environ["HOME"]
    files = [os.path.join(home, ".config/hypr/monitors.lua")]
    files += sorted(glob.glob(os.path.join(home, ".local/state/omarchy/toggles/hypr/*.lua")))
    files = [f for f in files if os.path.isfile(f)]
    for i, chunk in enumerate(state.get("runtime", [])):
        path = STATE + ".runtime%d.lua" % i
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(chunk)
        files.append(path)
    displays = ["%s=%s" % (m["name"], m["description"]) for m in state["monitors"]]
    out = subprocess.run(
        ["lua", os.path.join(HERE, "hypr_rules_model.lua"), *files, "--", *displays],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        state["errors"] = out.stderr.strip() or "lua error"
        return
    state["errors"] = ""
    rules = {}
    for line in out.stdout.splitlines():
        name, fields = line.split("\t")
        rules[name] = dict(kv.split("=", 1) for kv in fields.split(",") if kv)
    for mon in state["monitors"]:
        rule = rules.get(mon["name"]) or {}
        mon["disabled"] = rule.get("disabled") == "true"
        mode = rule.get("mode", "preferred")
        advertised = [m[:-2] if m.endswith("Hz") else m for m in mon["availableModes"]]
        if mode == "preferred":
            mode = advertised[0]
        if mode in advertised and mon["name"] not in state.get("reject", []):
            w, rest = mode.split("x", 1)
            h, hz = rest.split("@", 1)
            mon["width"], mon["height"] = int(w), int(h)
            # Real panels report the pixel clock's rate, a hair off the label.
            mon["refreshRate"] = float(hz) - 0.004
        pos = rule.get("position", "")
        if re.fullmatch(r"-?\d+x-?\d+", pos):
            mon["x"], mon["y"] = (int(v) for v in pos.split("x"))
        try:
            mon["scale"] = float(rule.get("scale", mon["scale"]))
        except ValueError:
            pass
        mon["transform"] = int(rule.get("transform", mon.get("transform", 0)))


def main(argv):
    state = load()
    state.setdefault("calls", []).append(argv)
    args = [a for a in argv if a != "-j"]
    code = 0
    if args[:1] == ["monitors"]:
        print(json.dumps(state["monitors"]))
    elif args[:1] == ["reload"]:
        # A reload clears every rule, including ones added with eval.
        state["runtime"] = []
        state["reloads"] = state.get("reloads", 0) + 1
        resolve(state)
        print("ok")
    elif args[:1] == ["eval"] and len(args) > 1 and "hl.monitor" in args[1]:
        state.setdefault("runtime", []).append(args[1])
        state["evals"] = state.get("evals", 0) + 1
        resolve(state)
        print("ok")
    elif args[:1] == ["configerrors"]:
        print(state.get("errors", ""))
    elif args[:1] in (["eval"], ["dispatch"], ["keyword"]):
        print("ok")
    else:
        print("[]")
    save(state)
    return code


if __name__ == "__main__":
    # Several display-ctl processes (a watchdog and a Revert) may call at once.
    with open(STATE + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        sys.exit(main(sys.argv[1:]))
