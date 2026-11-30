# Config safety

How Screens decides what it may write, how it proves a change took, and how it
backs out without overwriting anyone else's edits.

## How Hyprland 0.56.2 resolves monitor rules

All references are to the `v0.56.2` tag (`efb5099`).

| Behaviour | Source |
| --- | --- |
| `hl.monitor{...}` looks for an existing rule with the **same `output` string**, starts from a copy of it, then applies the new fields. Fields the new call omits are inherited. | `src/config/lua/bindings/LuaBindingsConfigRules.cpp`, `hlMonitor` (the `existing` lookup before the field loop) |
| Adding a rule erases every rule with the same `output` string and appends the new one at the end. | `src/config/shared/monitor/MonitorRuleManager.cpp`, `CMonitorRuleManager::add` |
| To pick a display's rule, the manager walks the rules **from the last one added** and takes the first whose selector matches. A later rule wins, even if it is keyed differently (`DP-3` and `desc:ASUSTek…` both match DP-3; the later one wins outright, with no field merge). | `MonitorRuleManager.cpp`, `CMonitorRuleManager::get` |
| `desc:` is a prefix match on the description or short description. Any other selector must equal the connector name. `""` matches no display by name. | `src/output/Monitor.cpp`, `CMonitor::matchesStaticSelector` |
| A display no rule names falls back to the **first** rule with `output = ""`. | `CMonitorRuleManager::get`, after the reverse loop |
| A reload clears every monitor rule and runs the config again. If the new config fails the syntax pass, nothing is cleared and the old rules stay. | `src/config/lua/ConfigManager.cpp`, phase 1 / phase 2 of the reload |
| A rule set by a wlr-output-management client (kanshi, wlr-randr, nwg-displays) overrides mode, position, scale, transform and VRR from the config. | `CMonitorRuleManager::get`, `applyWlrOutputConfig` |
| Mode, refresh, scale, 10-bit and enabled changes need a modeset. Colour management, position and transform are applied softly. | `src/config/shared/monitor/MonitorRule.cpp`, `CMonitorRule::compare`; `Monitor.cpp`, `applyMonitorRuleSoft` |
| `hyprctl monitors -j` reports `refreshRate` as the live rate, `vrr` as the output's adaptive-sync state, `colorManagementPreset` as the colour mode actually in use (HDR falls back to sRGB on a panel without HDR), and `currentFormat` as the DRM format. | `src/debug/HyprCtl.cpp`, monitor JSON |

Omarchy 4.5 loads, in order: `default.hypr.omarchy`, then the user's
`hypr.monitors` (`~/.config/hypr/monitors.lua`), then bindings, look and feel and
autostart, then every `*.lua` in `~/.local/state/omarchy/toggles/hypr/`
(`~/.config/hypr/hyprland.lua`, `default/hypr/toggles.lua`).

### What follows for Screens

- A block **appended at the end of `monitors.lua`** outranks the user's own rules
  for the same display without deleting them, because it is added later.
- Omarchy's overlays (`internal-monitor-disable.lua`, clamshell, mirror) load
  after `monitors.lua`, so they still win over the Screens block. This is what
  lid handling needs.
- A user rule with **exactly the same `output` string** as a Screens rule merges
  into it. Screens therefore always writes `mode`, `position`, `scale`,
  `transform` and `vrr`, and the plan lists any other field that would still be
  inherited (for example `bitdepth` or `icc`).
- Screens only writes its own `output = ""` fallback when the file has none.
  Writing a second one would merge into the user's and change it.
- A tool talking wlr-output-management can override all of it. Screens lists
  kanshi and shikane among the other managers it finds, and the read-back check
  catches a display that ends up somewhere else.

These rules are also encoded in `tests/hypr_rules_model.lua`, a model the tests
run the generated files through.

## Policy

| When | What Screens does |
| --- | --- |
| Enable, shell start, panel open | Reads only. `display-ctl inspect` reports the files and their sha256, every `hl.monitor` rule outside the Screens block (with line numbers and the displays it matches), the state of the Screens block, and other display managers. `state`, `claim` and `recover-internal` write nothing outside `~/.local/state/im0001gt.screens/`. |
| First Apply | Refused with `consent_required` and a plan: the file to change, a diff, the user's rules the block outranks or merges with, and other managers. **Allow and apply** runs `consent grant <hash>`, which is bound to the file the user reviewed, then applies. |
| Every write | Under one lock (`~/.local/state/im0001gt.screens/lock`). Stops if the file is not what the panel last read (`configHash`), if the start and end markers are missing, duplicated or out of order, or if the block's hash differs from the one Screens recorded (edited elsewhere). Syntax-checks the result with `luac`, writes a backup and reads it back against its sha256, re-reads the file just before the atomic replace, keeps the file's permissions, and reads the result back. |
| Apply (preview) | **Does not write `monitors.lua`.** The block's rules go to the running compositor with `hyprctl eval`. Then Screens waits for `hyprctl configerrors` to be empty and reads every display back for up to about 6 seconds: connector identity, resolution, refresh (±0.1 Hz), position, scale (±0.01) and rotation. Any difference triggers a `hyprctl reload`, which puts back exactly what the file says. |
| Keep | Writes the block to the file (with every check above, against the file hash recorded when the preview started), reloads, and reads every display back again. If the file changed during the preview, Keep is refused (`conflict`) and the displays go back to the file. |
| Revert, deadline | `hyprctl reload`. No file is written, so a revert cannot restore an old file or overwrite anyone's edit. |
| Profiles | Go through the same preview and Keep / Revert. A profile becomes the active one on Keep. |
| Direct writes (scale keys, Turn on, Mirror off, recovery) | Write the file, reload, read back, and undo just the Screens block if Hyprland did not take it. Refused while a preview is pending. Background recovery skips writing during a preview. |
| `bindings.lua`, `shell.json`, the brightness link | Only from explicit actions (`scale-keys`, `workspaces`). Nothing runs them on startup any more. |
| `release` | Removes the Screens block (refuses if it was edited), the Screens scale-key block, and the brightness link if it points at Screens. Revokes consent. Keeps every other line. |

Modes are validated against what each display advertises (`availableModes`), by
the exact id: `2560x1080@200.01` is accepted, `2560x1080@200` is not. A display
reporting no modes may only keep its current one. A connector DRM sees but
Hyprland has not set up may only be turned on at `preferred`. Panel labels
show the advertised value (`200.01 Hz`, `59.94 Hz`) and round only exact
integers. Scales are rounded to one Hyprland accepts for the mode, the same rule
as `omarchy-hyprland-monitor-scaling`.

HDR, bit depth and VRR are checked after Apply but only **reported**, never
reverted. `vrr` reflects adaptive sync, which modes 2 and 3 turn on only in
fullscreen. Upstream PR #21 reports that a reload did not engage HDR on one
panel. The 0.56.2 source applies colour management softly on reload
(`applyMonitorRuleSoft`), so that report could not be confirmed from the code
alone and needs hardware.

## Watchdog

| Option | Survives a shell crash or hang | Survives logout or reboot | Cost | Verdict |
| --- | --- | --- | --- | --- |
| Shell timer only (upstream) | No | n/a | none | not enough |
| systemd user timer or unit | Yes | Yes | installs a service | rejected: installs into the system |
| `systemd-run --user` transient unit | Yes | Yes | depends on the user manager | not needed |
| **Detached process per preview + runtime-only preview** | Yes | file never changed | ~150 lines | **chosen** |

omarchy-shell runs inside the Hyprland session cgroup (`wayland-wm@hyprland.desktop.service`), and `omarchy restart shell` kills only the quickshell process (`quickshell kill`). A child started with `setsid` therefore outlives a shell crash, hang or restart. A logout or reboot ends it along with the compositor. Since the preview never touched the file, the next session starts from the saved config.

Each preview gets a random transaction id, stored with its deadline, the Hyprland instance signature, and the file hash. `display-ctl watch <txid>` sleeps until the deadline and reloads, but only if that id is still the pending one. Supervision is layered:

1. The watchdog.
2. The shell's existing `revert-if-due` timer.
3. Every `state` call (each panel refresh), which reverts an expired preview, replaces a dead watchdog, and forgets a preview from an earlier Hyprland instance without touching anything.

A revert reloads **first** and clears the record **after**, so an interruption between the two only repeats a harmless reload. A second revert of the same transaction is a no-op. At the deadline the watchdog waits (up to 10 minutes) while Omarchy's reload guard is paused for a package update. `reload_hypr` waits up to 30 seconds for it.

Fault injection for tests: `SCREENS_FAULT=before-watchdog` makes `apply` exit between recording the preview and starting its watchdog. `SCREENS_PREVIEW_SECONDS` (1–60) shortens the preview in tests.

## Commands

```
display-ctl inspect                 read-only diagnosis
display-ctl plan '<json>'           what Apply would write
display-ctl consent grant [hash]    allow writes to monitors.lua
display-ctl consent revoke
display-ctl release                 remove only what Screens added
display-ctl verify-backups          re-hash every backup
display-ctl restore-original [--discard-later-edits]
```

Exit codes: 0 ok, 1 Hyprland config errors (rolled back), 2 refused before
writing (bad mode, no display, another manager), 3 safety refusal (consent,
changed file, edited or damaged block, busy), 4 not adopted (rolled back),
5 revert conflict. Refusals print a snapshot with an `error` object so the
panel can show it.

## Tests

All tests run in a temporary directory with a temporary `HOME`.

- `tests/test_config_safety.py`: consent, bounded writes, damaged and edited
  blocks, stale hashes, verified backups and tampering, interrupted writes,
  the lock, mode validation (with the real mode lists of an MSI G2422C and an
  ASUS VG30VQL1A), read-back checks, preview, revert, conflict, rollback,
  profiles, restart persistence, release, and the Hyprland rule model.
- `tests/test_watchdog.py`: real processes and signals. The shell is killed (SIGKILL) or hung (SIGSTOP); apply dies before the watchdog starts; the watchdog is killed; the deadline passes; Keep; Revert; an external change to the file (watchdog and Keep paths); a reboot (new instance signature); three concurrent reverts.
- `tests/test_cli_integration.py`: `display-ctl` as a separate process, with
  `PATH` limited to a fake `hyprctl` (`tests/fake_hyprctl.py`, which resolves
  rules through the Lua model), failing stubs for every Omarchy command, and
  python3 / lua / luac.

### Not covered by tests

- A real compositor: modesets, how long they take, DPMS, hotplug events, and a
  GPU or cable that fails at a mode it advertises. The fake adopts or refuses
  a mode on command.
- That real `hyprctl eval` of a multi-line chunk behaves like the fake. The
  0.56.2 source passes everything after `eval ` to the Lua evaluator
  (`HyprCtl.cpp`, `evalRequest`).
- A preview stays on screen after both the watchdog and the shell die, until
  the next panel refresh, reload or logout. The file is unaffected.
- HDR and VRR on real panels (see PR #21).
- The QML panel in a running shell. `qmllint` reports no new diagnostics, and
  the new JavaScript helpers were run under node, but the banner, the consent
  button and the profile countdown have not been seen on screen.
- `restore.sh` (unchanged from upstream). It restores the first-install copies
  unconditionally.

## Credits

The read-back check and the revert-only-what-you-wrote rule follow ScreenHub
(github.com/FlipZ3ro/screenhub, MIT, (c) 2026 oxrapzz / FlipZ3ro):
`applied_matches` and `resolve`. The code here is new.
