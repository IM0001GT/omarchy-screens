"""The preview watchdog, with real processes and real signals.

Same sandbox as test_cli_integration (temp HOME, fake hyprctl, no system
tools). The preview lasts two seconds here. "The shell" is a separate Python
process that runs `display-ctl apply --preview` and then stays alive, like
omarchy-shell does; tests kill it, stop it, or leave it.
"""

import json
import os
import signal
import subprocess
import sys
import time
import unittest

import test_cli_integration as base

PREVIEW = 2.0


@unittest.skipUnless({"python3", "lua"} <= set(base.TOOLS), "needs python3 and lua")
class Watchdog(unittest.TestCase):
    setUp_cli = base.Cli.setUp
    tearDown = base.Cli.tearDown
    save_state = base.Cli.save_state
    load_state = base.Cli.load_state
    ctl = base.Cli.ctl
    env = base.Cli.env
    text = base.Cli.text
    store = base.Cli.store
    draft = base.Cli.draft
    watchdog_pids = base.Cli.watchdog_pids
    kill_watchdogs = base.Cli.kill_watchdogs

    def setUp(self):
        self.setUp_cli()
        self.extra_env["SCREENS_PREVIEW_SECONDS"] = str(PREVIEW)
        code, _, err = self.ctl("consent", "grant")
        self.assertEqual(code, 0, err)

    # -- helpers --------------------------------------------------------------

    def refresh(self, name="DP-2"):
        return next(m for m in self.load_state()["monitors"] if m["name"] == name)["refreshRate"]

    def reloads(self):
        return self.load_state().get("reloads", 0)

    def wait_for(self, predicate, timeout=10.0):
        end = time.time() + timeout
        while time.time() < end:
            if predicate():
                return True
            time.sleep(0.1)
        return predicate()

    def start_preview(self):
        code, data, err = self.ctl("apply", "--preview", json.dumps(self.draft()))
        self.assertEqual(code, 0, err)
        self.assertEqual(data["transaction"], "pending")
        self.assertAlmostEqual(self.refresh(), 180.0, delta=0.1)
        return self.store()["pendingRevert"]

    def start_shell(self):
        """A stand-in for omarchy-shell: runs the preview, then stays alive."""
        payload = json.dumps(self.draft())
        script = (
            "import subprocess, sys, time\n"
            "r = subprocess.run([sys.executable, '-B', %r, 'apply', '--preview', %r],"
            " stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
            "print('applied', r.returncode, flush=True)\n"
            "time.sleep(60)\n"
        ) % (base.CTL, payload)
        shell = subprocess.Popen([sys.executable, "-c", script], env=self.env(),
                                 stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (shell.kill(), shell.wait(), shell.stdout.close()))
        self.assertEqual(shell.stdout.readline().split(), ["applied", "0"])
        return shell

    def assert_reverted(self, file_text=None):
        self.assertTrue(self.wait_for(lambda: abs(self.refresh() - 60.0) < 0.1),
                        "display was not put back")
        self.assertEqual(self.text(), file_text if file_text is not None else base.USER_MONITORS_LUA)
        self.assertTrue(self.wait_for(lambda: not self.store().get("pendingRevert")))
        self.assertTrue(self.wait_for(lambda: not self.watchdog_pids()), "watchdog did not exit")

    # -- 1-10 -----------------------------------------------------------------

    def test_01_shell_closes_during_the_preview(self):
        shell = self.start_shell()
        shell.send_signal(signal.SIGKILL)
        shell.wait()
        self.assert_reverted()
        self.assertEqual(self.store()["lastTransaction"]["status"], "reverted")

    def test_02_shell_hangs_during_the_preview(self):
        shell = self.start_shell()
        shell.send_signal(signal.SIGSTOP)
        try:
            self.assert_reverted()
        finally:
            shell.send_signal(signal.SIGCONT)

    def test_03_main_process_dies_before_the_watchdog_starts(self):
        self.extra_env["SCREENS_FAULT"] = "before-watchdog"
        code, _, _ = self.ctl("apply", "--preview", json.dumps(self.draft()))
        del self.extra_env["SCREENS_FAULT"]
        self.assertEqual(code, 70)
        self.assertTrue(self.store().get("pendingRevert"))
        self.assertEqual(self.watchdog_pids(), [])
        # The next panel refresh notices the unsupervised preview.
        self.ctl("state")
        self.assertEqual(len(self.watchdog_pids()), 1)
        self.assert_reverted()

    def test_03b_main_process_dies_and_the_deadline_passes(self):
        self.extra_env["SCREENS_FAULT"] = "before-watchdog"
        self.ctl("apply", "--preview", json.dumps(self.draft()))
        del self.extra_env["SCREENS_FAULT"]
        time.sleep(PREVIEW + 0.3)
        self.ctl("revert-if-due")  # the shell's timer
        self.assert_reverted()

    def test_04_watchdog_dies(self):
        self.start_preview()
        self.kill_watchdogs()
        time.sleep(PREVIEW + 0.5)
        # Nobody was watching: the preview is still on screen. The file never
        # changed, so a logout or reload would already undo it.
        self.assertAlmostEqual(self.refresh(), 180.0, delta=0.1)
        self.assertEqual(self.text(), base.USER_MONITORS_LUA)
        self.ctl("revert-if-due")  # the shell's timer, the second line
        self.assert_reverted()

    def test_04b_dead_watchdog_is_replaced_before_the_deadline(self):
        self.start_preview()
        self.kill_watchdogs()
        self.ctl("state")
        self.assertEqual(len(self.watchdog_pids()), 1)
        self.assert_reverted()

    def test_05_deadline_expires(self):
        self.start_preview()
        before = self.reloads()
        self.assert_reverted()
        self.assertEqual(self.reloads(), before + 1)

    def test_06_keep(self):
        self.start_preview()
        code, data, _ = self.ctl("confirm")
        self.assertEqual(data["transaction"], "kept")
        kept_text = self.text()
        self.assertIn("1920x1080@180.00", kept_text)
        reloads = self.reloads()
        self.assertTrue(self.wait_for(lambda: not self.watchdog_pids()))
        time.sleep(PREVIEW)
        self.assertEqual(self.reloads(), reloads)
        self.assertAlmostEqual(self.refresh(), 180.0, delta=0.1)
        self.assertEqual(self.text(), kept_text)

    def test_07_revert(self):
        self.start_preview()
        before = self.reloads()
        code, data, _ = self.ctl("revert")
        self.assertEqual(data["transaction"], "reverted")
        self.assert_reverted()
        time.sleep(PREVIEW)
        self.assertEqual(self.reloads(), before + 1)

    def test_08_external_change_during_the_preview(self):
        self.start_preview()
        edited = base.USER_MONITORS_LUA + "-- another tool wrote this\n"
        with open(self.monitors_lua, "w") as fh:
            fh.write(edited)
        # The watchdog reloads; the reload reads the other tool's file as is.
        self.assert_reverted(file_text=edited)

    def test_08b_keep_after_an_external_change_is_refused(self):
        self.start_preview()
        edited = base.USER_MONITORS_LUA + "-- another tool wrote this\n"
        with open(self.monitors_lua, "w") as fh:
            fh.write(edited)
        code, data, _ = self.ctl("confirm")
        self.assertEqual(code, 5)
        self.assertEqual(data["transaction"], "conflict")
        self.assert_reverted(file_text=edited)

    def test_09_reboot_with_a_pending_preview(self):
        self.start_preview()
        # Reboot: every process is gone and Hyprland starts from the file.
        self.kill_watchdogs()
        state = self.load_state()
        for m in state["monitors"]:
            if m["name"] == "DP-2":
                m["refreshRate"] = 60.0
        self.save_state(state)
        self.extra_env["HYPRLAND_INSTANCE_SIGNATURE"] = "after-reboot"
        before = self.reloads()
        self.ctl("state")
        self.assertEqual(self.store()["lastTransaction"]["status"], "discarded")
        self.assertFalse(self.store().get("pendingRevert"))
        self.assertEqual(self.reloads(), before)
        self.assertEqual(self.text(), base.USER_MONITORS_LUA)

    def test_10_the_same_revert_twice(self):
        self.start_preview()
        before = self.reloads()
        procs = [subprocess.Popen([sys.executable, "-B", base.CTL, "revert"], env=self.env(),
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                 for _ in range(3)]
        for p in procs:
            p.wait(timeout=30)
        self.assert_reverted()
        time.sleep(PREVIEW)
        self.ctl("revert-if-due")
        self.assertEqual(self.reloads(), before + 1)


if __name__ == "__main__":
    unittest.main()
