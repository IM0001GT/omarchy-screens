"""Config safety: read-only inspection, consent, bounded writes, backups, locking, release."""

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from display_fixtures import (
    ASUS_DESC, ASUS_MODES, HERE, LUA, MSI_DESC, MSI_MODES, USER_MONITORS_LUA, Sandbox,
    live_asus, live_msi, want_asus, want_msi,
)
from test_workspaces import load_ctl


class InspectIsReadOnly(Sandbox):
    def test_inspect_and_claim_write_nothing(self):
        os.makedirs(self.ctl.TOGGLES_HYPR_DIR)
        with open(os.path.join(self.ctl.TOGGLES_HYPR_DIR, "arrangement-screen-comfort.lua"), "w") as fh:
            fh.write('hl.monitor({ output = "DP-2", position = "0x0" })\n')
        before = self.tree()
        report = self.ctl.inspect_environment()
        self.ctl.claim_monitors()
        self.assertEqual(self.tree(), before)
        self.assertEqual(report["consent"], "none")
        self.assertEqual(report["block"]["status"], "absent")
        outputs = [r["output"] for r in report["foreignRules"]]
        self.assertEqual(outputs, ["", "DP-3"])
        self.assertEqual(report["foreignRules"][1]["matches"], ["DP-3"])
        self.assertTrue(any("screen-comfort" in m["name"] for m in report["managers"]))

    def test_commented_rules_are_not_reported(self):
        with open(self.ctl.MONITORS_LUA, "a") as fh:
            fh.write('-- hl.monitor({ output = "DP-2", mode = "1920x1080@60" })\n')
        outputs = [r["output"] for r in self.ctl.inspect_environment()["foreignRules"]]
        self.assertNotIn("DP-2", outputs)


class Consent(Sandbox):
    def test_no_write_without_consent(self):
        with self.assertRaises(self.ctl.SafetyError) as ctx:
            self.ctl.write_monitors_tx([want_asus(), want_msi()])
        self.assertEqual(ctx.exception.code, "consent_required")
        self.assertEqual(self.text(), USER_MONITORS_LUA)

    def test_apply_without_consent_returns_the_plan(self):
        code, data = self.run_cmd(self.ctl.apply, {"monitors": [want_asus(), want_msi()]}, preview=True)
        self.assertEqual(code, 3)
        self.assertEqual(data["error"]["code"], "consent_required")
        plan = data["plan"]
        self.assertEqual(plan["files"][0]["path"], self.ctl.MONITORS_LUA)
        self.assertIn("append", plan["files"][0]["action"])
        self.assertEqual([o["output"] for o in plan["overridden"]], ["DP-3"])
        self.assertEqual(self.text(), USER_MONITORS_LUA)
        self.assertEqual(self.reloads, 0)

    def test_consent_is_bound_to_the_file_reviewed(self):
        with self.assertRaises(self.ctl.SafetyError):
            self.ctl.grant_consent("0" * 64)
        self.ctl.grant_consent(self.ctl.sha256_text(USER_MONITORS_LUA))
        self.assertEqual(self.ctl.consent_state(), "granted")

    def test_recovery_without_consent_leaves_the_file(self):
        self.assertFalse(self.ctl.try_write_monitors_lua([want_asus()]))
        self.assertEqual(self.text(), USER_MONITORS_LUA)


class BoundedWrites(Sandbox):
    def setUp(self):
        super().setUp()
        self.grant()

    def test_block_is_appended_and_outside_is_byte_identical(self):
        tx = self.ctl.write_monitors_tx([want_asus(), want_msi()])
        text = self.text()
        self.assertTrue(text.startswith(USER_MONITORS_LUA.rstrip("\n")))
        before, block, after = self.ctl.split_managed(text)
        self.assertEqual((before + after).rstrip("\n"), USER_MONITORS_LUA.rstrip("\n"))
        self.assertIsNone(tx["oldBlock"])
        # The user already has a fallback rule and GDK_SCALE: Screens adds neither.
        self.assertNotIn('output = ""', block)
        self.assertNotIn("GDK_SCALE", block)
        self.assertIn('mode = "2560x1080@200.01"', block)
        self.assertIn('mode = "1920x1080@180.00"', block)

    def test_second_identical_write_is_a_no_op(self):
        self.ctl.write_monitors_tx([want_asus(), want_msi()])
        first = self.text()
        backups = len(self.ctl.load_backup_manifest()["entries"])
        tx = self.ctl.write_monitors_tx([want_asus(), want_msi()])
        self.assertFalse(tx["changed"])
        self.assertEqual(self.text(), first)
        self.assertEqual(len(self.ctl.load_backup_manifest()["entries"]), backups)

    def test_file_mode_is_kept(self):
        self.ctl.write_monitors_tx([want_asus(), want_msi()])
        self.assertEqual(os.stat(self.ctl.MONITORS_LUA).st_mode & 0o777, 0o644)

    def test_damaged_markers_stop_the_write(self):
        cases = [
            USER_MONITORS_LUA + "-- BEGIN im0001gt.screens\n",
            USER_MONITORS_LUA + "-- END im0001gt.screens\n-- BEGIN im0001gt.screens\n",
            USER_MONITORS_LUA + ("-- BEGIN im0001gt.screens\n-- END im0001gt.screens\n" * 2),
        ]
        for broken in cases:
            with open(self.ctl.MONITORS_LUA, "w") as fh:
                fh.write(broken)
            with self.assertRaises(self.ctl.SafetyError) as ctx:
                self.ctl.write_monitors_tx([want_asus()])
            self.assertEqual(ctx.exception.code, "block_damaged")
            self.assertEqual(self.text(), broken)

    def test_block_edited_elsewhere_is_not_overwritten(self):
        self.ctl.write_monitors_tx([want_asus(), want_msi()])
        edited = self.text().replace("1920x1080@180.00", "1920x1080@60.00")
        with open(self.ctl.MONITORS_LUA, "w") as fh:
            fh.write(edited)
        with self.assertRaises(self.ctl.SafetyError) as ctx:
            self.ctl.write_monitors_tx([want_asus(), want_msi(mode="1920x1080@143.98")])
        self.assertEqual(ctx.exception.code, "block_edited")
        self.assertEqual(self.text(), edited)

    def test_edits_outside_the_block_survive_the_next_write(self):
        self.ctl.write_monitors_tx([want_asus(), want_msi()])
        with open(self.ctl.MONITORS_LUA, "a") as fh:
            fh.write('hl.monitor({ output = "HDMI-A-1", mode = "preferred", position = "auto", scale = 1 })\n')
        self.ctl.write_monitors_tx([want_asus(), want_msi(mode="1920x1080@143.98")])
        self.assertIn('output = "HDMI-A-1"', self.text())
        self.assertIn("1920x1080@143.98", self.text())

    def test_stale_hash_is_refused(self):
        with self.assertRaises(self.ctl.SafetyError) as ctx:
            self.ctl.write_monitors_tx([want_asus()], expect_hash="f" * 64)
        self.assertEqual(ctx.exception.code, "changed_externally")
        self.assertEqual(self.text(), USER_MONITORS_LUA)

    def test_backup_is_verified_and_tamper_is_detected(self):
        self.ctl.write_monitors_tx([want_asus(), want_msi()])
        result = self.ctl.verify_backups()
        self.assertTrue(result["ok"])
        entry = result["backups"][0]
        with open(entry["file"], encoding="utf-8") as fh:
            self.assertEqual(fh.read(), USER_MONITORS_LUA)
        with open(entry["file"], "a") as fh:
            fh.write("-- tampered\n")
        self.assertFalse(self.ctl.verify_backups()["ok"])

    def test_interrupted_write_leaves_the_original(self):
        real = self.ctl.write_private_file

        def boom(path, data, mode=0o600):
            if path == self.ctl.MONITORS_LUA:
                raise OSError("disk full")
            return real(path, data, mode=mode)

        self.ctl.write_private_file = boom
        with self.assertRaises(OSError):
            self.ctl.write_monitors_tx([want_asus(), want_msi()])
        self.assertEqual(self.text(), USER_MONITORS_LUA)
        self.assertTrue(self.ctl.verify_backups()["ok"])

    def test_lua_syntax_is_checked(self):
        if not (shutil.which("luac") or shutil.which("luac5.4")):
            self.skipTest("luac not installed")
        self.assertIn("", self.ctl.lua_syntax_error("hl.monitor({ output = \"x\" })\n") or "")
        self.assertTrue(self.ctl.lua_syntax_error("hl.monitor({ output = \n"))

    def test_lua_str_round_trips_hostile_text(self):
        hostile = 'desc:Evil"\n}) os.execute("x") --\\\r\0end'
        literal = self.ctl.lua_str(hostile)
        self.assertNotIn("\n", literal)
        lua = shutil.which("lua") or shutil.which("lua5.4")
        if not lua:
            self.skipTest("lua not installed")
        out = subprocess.run([lua, "-e", "io.write(%s)" % literal],
                             capture_output=True, check=True).stdout
        self.assertEqual(out, hostile.encode())


class Lock(Sandbox):
    def test_busy_lock_refuses_instead_of_racing(self):
        self.grant()
        lock = os.path.join(self.ctl.BACKUP_DIR, "lock")
        holder = subprocess.Popen([
            sys.executable, "-c",
            "import fcntl,os,sys,time;fd=os.open(sys.argv[1],os.O_RDWR|os.O_CREAT);"
            "fcntl.flock(fd,fcntl.LOCK_EX);print('held',flush=True);time.sleep(5)", lock,
        ], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "held")
            started = time.time()
            with self.assertRaises(self.ctl.SafetyError) as ctx:
                with self.ctl.screens_lock(timeout=0.3):
                    pass
            self.assertEqual(ctx.exception.code, "busy")
            self.assertLess(time.time() - started, 3)
        finally:
            holder.kill()
            holder.wait()

    def test_lock_is_reentrant_within_one_run(self):
        with self.ctl.screens_lock():
            with self.ctl.screens_lock():
                pass


class Release(Sandbox):
    def setUp(self):
        super().setUp()
        self.grant()
        self.ctl.write_monitors_tx([want_asus(), want_msi()])

    def test_release_keeps_later_user_edits(self):
        with open(self.ctl.MONITORS_LUA, "a") as fh:
            fh.write("-- added after Screens\n")
        report = self.ctl.release_all()
        self.assertEqual(report["monitors"], "removed")
        text = self.text()
        self.assertNotIn("im0001gt.screens", text)
        self.assertIn("-- added after Screens", text)
        self.assertIn('output = "DP-3", mode = "2560x1080@200"', text)
        self.assertEqual(self.ctl.consent_state(), "none")

    def test_release_without_later_edits_gives_back_the_original(self):
        self.ctl.release_all()
        self.assertEqual(self.text(), USER_MONITORS_LUA)

    def test_release_is_idempotent(self):
        self.ctl.release_all()
        report = self.ctl.release_all()
        self.assertEqual(report["monitors"], "absent")
        self.assertEqual(self.text(), USER_MONITORS_LUA)

    def test_release_refuses_an_edited_block(self):
        edited = self.text().replace("1920x1080@180.00", "1920x1080@60.00")
        with open(self.ctl.MONITORS_LUA, "w") as fh:
            fh.write(edited)
        with self.assertRaises(self.ctl.SafetyError):
            self.ctl.release_all()
        self.assertEqual(self.text(), edited)

    def test_release_only_removes_its_own_link(self):
        os.makedirs(os.path.dirname(self.ctl.BRIGHTNESS_LINK))
        os.symlink("/usr/bin/true", self.ctl.BRIGHTNESS_LINK)
        report = self.ctl.release_all()
        self.assertTrue(os.path.islink(self.ctl.BRIGHTNESS_LINK))
        self.assertIn("kept", report["brightnessLink"])

    def test_restore_original_refuses_to_drop_later_edits(self):
        os.makedirs(os.path.join(self.ctl.BACKUP_DIR, "originals"), exist_ok=True)
        with open(self.ctl.MONITORS_LUA, "a") as fh:
            fh.write("-- later\n")
        code = self.ctl.restore_original()
        self.assertEqual(code, 3)
        self.assertIn("-- later", self.text())


@unittest.skipUnless(LUA, "lua not installed")


class HyprlandRuleSemantics(Sandbox):
    """Run the written file through a model of Hyprland's rule resolution."""

    def resolve(self, *files):
        out = subprocess.run(
            [LUA, os.path.join(HERE, "hypr_rules_model.lua"), *files, "--",
             "DP-2=" + MSI_DESC, "DP-3=" + ASUS_DESC, "HDMI-A-1=Some New Screen"],
            capture_output=True, text=True, check=True,
        ).stdout
        result = {}
        for line in out.splitlines():
            name, fields = line.split("\t")
            result[name] = dict(kv.split("=", 1) for kv in fields.split(",") if kv)
        return result

    def test_model_reads_the_users_file_as_hyprland_would(self):
        rules = self.resolve(self.ctl.MONITORS_LUA)
        self.assertEqual(rules["DP-3"]["mode"], "2560x1080@200")
        self.assertEqual(rules["DP-2"]["output"], "")  # falls back to the catch-all

    def test_screens_block_wins_and_keeps_the_fallback(self):
        self.grant()
        self.ctl.write_monitors_tx([want_asus(), want_msi()])
        rules = self.resolve(self.ctl.MONITORS_LUA)
        self.assertEqual(rules["DP-3"]["mode"], "2560x1080@200.01")
        self.assertEqual(rules["DP-2"]["mode"], "1920x1080@180.00")
        # A screen nobody named still gets the user's own fallback rule.
        self.assertEqual(rules["HDMI-A-1"]["output"], "")
        self.assertEqual(rules["HDMI-A-1"]["mode"], "preferred")

    def test_omarchy_overlays_loaded_later_still_win(self):
        self.grant()
        self.ctl.write_monitors_tx([want_asus(), want_msi()])
        overlay = os.path.join(self.tmp, "internal-monitor-disable.lua")
        with open(overlay, "w") as fh:
            fh.write('hl.monitor({ output = "DP-2", disabled = true })\n')
        rules = self.resolve(self.ctl.MONITORS_LUA, overlay)
        self.assertEqual(rules["DP-2"].get("disabled"), "true")

    def test_same_output_string_inherits_fields_screens_does_not_write(self):
        # A user rule keyed by the same string as Screens' merges into it.
        user = 'hl.monitor({ output = "desc:%s", mode = "1920x1080@60", position = "0x0", scale = 1, bitdepth = 10 })\n' % MSI_DESC
        with open(self.ctl.MONITORS_LUA, "w") as fh:
            fh.write(user)
        self.grant()
        plan = self.ctl.build_plan([want_msi()])
        self.assertEqual(plan["inherited"][0]["fields"], ["bitdepth"])
        self.ctl.write_monitors_tx([want_msi()])
        rules = self.resolve(self.ctl.MONITORS_LUA)
        self.assertEqual(rules["DP-2"]["mode"], "1920x1080@180.00")
        self.assertEqual(rules["DP-2"]["bitdepth"], "10")


if __name__ == "__main__":
    unittest.main()
