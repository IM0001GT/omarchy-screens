"""Transactions: read-back verification, live preview, Keep, Revert, profiles, legacy previews."""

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


class Verification(Sandbox):
    def test_refresh_within_a_tenth_of_a_hertz_matches(self):
        live = [live_asus(refresh=200.006)]
        self.assertEqual(self.ctl.compare_applied([want_asus()], live), [])

    def test_each_field_is_checked(self):
        cases = [
            (live_msi(refresh=60.0), "refresh"),
            (live_msi(refresh=180.0, x=0), "position"),
            (live_msi(refresh=180.0, scale=1.25), "scale"),
            (live_msi(refresh=180.0, transform=1), "transform"),
            (live_msi(refresh=180.0, disabled=True), "enabled"),
        ]
        for live, field in cases:
            problems = self.ctl.compare_applied([want_msi()], [live])
            self.assertEqual([p["field"] for p in problems], [field], field)

    def test_a_different_display_on_the_connector_is_caught(self):
        swapped = live_msi(refresh=180.0)
        swapped["description"] = "Dell Inc. U2720Q ABC"
        problems = self.ctl.compare_applied([want_msi()], [swapped])
        self.assertEqual(problems[0]["field"], "identity")

    def test_hdr_and_vrr_are_warnings_not_failures(self):
        mon = want_msi()
        mon.update(hdrMode=2, cm="hdredid", bitdepth=10, vrr=1, hdrCapable=True)
        live = live_msi(refresh=180.0)
        self.assertEqual(self.ctl.compare_applied([mon], [live]), [])
        fields = sorted(w["field"] for w in self.ctl.advisory_checks([mon], [live]))
        self.assertEqual(fields, ["bitdepth", "hdr", "vrr"])


class Transactions(Sandbox):
    def setUp(self):
        super().setUp()
        self.grant()

    def adopt_requested(self, live):
        """Hyprland takes the 180 Hz mode."""
        out = copy.deepcopy(live)
        for m in out:
            if m["name"] == "DP-2":
                m["refreshRate"] = 180.0
        return out

    def preview(self, msi="1920x1080@180.00", **extra):
        payload = {"monitors": [want_asus(), want_msi(msi)]}
        payload.update(extra)
        return self.run_cmd(self.ctl.apply, payload, preview=True)

    def refresh(self, name="DP-2"):
        return next(m for m in self.live if m["name"] == name)["refreshRate"]

    def test_preview_leaves_the_file_and_revert_reloads(self):
        self.adopt = self.adopt_requested
        code, data = self.preview()
        self.assertEqual(code, 0, data)
        self.assertEqual(data["transaction"], "pending")
        self.assertEqual(self.text(), USER_MONITORS_LUA)
        self.assertEqual(self.refresh(), 180.0)
        self.assertEqual(len(self.spawned), 1)
        pending = self.ctl.load_store()["pendingRevert"]
        self.assertEqual(pending["txid"], self.spawned[0])
        self.assertEqual(pending["configHash"], self.ctl.sha256_text(USER_MONITORS_LUA))
        code, data = self.run_cmd(self.ctl.revert_layout)
        self.assertEqual(data["transaction"], "reverted")
        self.assertEqual(self.refresh(), 60.0)
        self.assertEqual(self.text(), USER_MONITORS_LUA)
        self.assertFalse(self.ctl.load_store().get("pendingRevert"))

    def test_keep_writes_the_block_and_verifies(self):
        self.adopt = self.adopt_requested
        self.preview()
        code, data = self.run_cmd(self.ctl.confirm_layout)
        self.assertEqual(code, 0, data)
        self.assertEqual(data["transaction"], "kept")
        self.assertIn('mode = "1920x1080@180.00"', self.text())
        self.assertEqual(self.refresh(), 180.0)
        store = self.ctl.load_store()
        self.assertFalse(store.get("pendingRevert"))
        self.assertEqual(store["lastTransaction"]["status"], "kept")

    def test_hyprland_refusing_the_mode_undoes_the_preview(self):
        code, data = self.preview()
        self.assertEqual(code, 4)
        self.assertEqual(data["error"]["code"], "not_adopted")
        self.assertEqual(data["error"]["details"]["mismatches"][0]["field"], "refresh")
        self.assertEqual(self.text(), USER_MONITORS_LUA)
        self.assertGreaterEqual(self.reloads, 1)
        self.assertFalse(self.ctl.load_store().get("pendingRevert"))
        self.assertEqual(self.spawned, [])

    def test_config_errors_undo_the_preview(self):
        self.adopt = self.adopt_requested
        self.errors = "monitors.lua:3: bad"
        code, _ = self.preview()
        self.assertEqual(code, 1)
        self.assertEqual(self.text(), USER_MONITORS_LUA)
        self.assertEqual(self.refresh(), 60.0)

    def test_unadvertised_mode_never_reaches_hyprland(self):
        code, data = self.preview("1920x1080@240.00")
        self.assertEqual(code, 2)
        self.assertEqual(data["error"]["code"], "mode_not_advertised")
        self.assertEqual((self.reloads, self.evals), (0, 0))

    def test_outside_edit_during_preview_is_never_overwritten(self):
        self.adopt = self.adopt_requested
        self.preview()
        edited = USER_MONITORS_LUA + "-- edited during the preview\n"
        with open(self.ctl.MONITORS_LUA, "w") as fh:
            fh.write(edited)
        code, data = self.run_cmd(self.ctl.confirm_layout)
        self.assertEqual(code, 5)
        self.assertEqual(data["transaction"], "conflict")
        self.assertEqual(self.text(), edited)
        self.assertEqual(self.refresh(), 60.0)  # back on what the file says
        self.assertFalse(self.ctl.load_store().get("pendingRevert"))

    def test_stale_config_hash_from_the_panel_is_refused(self):
        code, data = self.preview(configHash="0" * 64)
        self.assertEqual(code, 3)
        self.assertEqual(data["error"]["code"], "changed_externally")
        self.assertEqual(self.evals, 0)

    def test_second_preview_replaces_the_first(self):
        self.adopt = self.adopt_requested
        self.preview()
        first = self.spawned[-1]

        def at_144(live):
            out = copy.deepcopy(live)
            out[1]["refreshRate"] = 143.98
            return out

        self.adopt = at_144
        code, data = self.preview("1920x1080@143.98")
        self.assertEqual(code, 0, data)
        pending = self.ctl.load_store()["pendingRevert"]
        self.assertNotEqual(pending["txid"], first)
        self.assertEqual(pending["configHash"], self.ctl.sha256_text(USER_MONITORS_LUA))
        # The first watchdog no longer owns anything.
        self.assertEqual(self.ctl.revert_runtime(first), "nothing")
        self.run_cmd(self.ctl.revert_layout)
        self.assertEqual(self.text(), USER_MONITORS_LUA)

    def test_second_preview_after_a_file_change_is_refused(self):
        self.adopt = self.adopt_requested
        self.preview()
        with open(self.ctl.MONITORS_LUA, "a") as fh:
            fh.write("-- changed\n")
        code, data = self.preview("1920x1080@143.98")
        self.assertEqual(code, 3)
        self.assertEqual(data["error"]["code"], "changed_externally")

    def test_keep_after_the_deadline_reverts_instead(self):
        self.adopt = self.adopt_requested
        self.preview()
        store = self.ctl.load_store()
        store["pendingRevert"]["deadline"] = time.time() - 1
        self.ctl.save_store(store)
        code, data = self.run_cmd(self.ctl.confirm_layout)
        self.assertEqual(data["transaction"], "expired")
        self.assertEqual(self.text(), USER_MONITORS_LUA)
        self.assertEqual(self.refresh(), 60.0)

    def test_revert_twice_is_a_no_op(self):
        self.adopt = self.adopt_requested
        self.preview()
        txid = self.spawned[-1]
        self.assertEqual(self.ctl.revert_runtime(txid), "reverted")
        reloads = self.reloads
        self.assertEqual(self.ctl.revert_runtime(txid), "nothing")
        self.assertEqual(self.ctl.revert_runtime(), "nothing")
        self.assertEqual(self.reloads, reloads)

    def test_watchdog_only_acts_on_its_own_transaction(self):
        self.adopt = self.adopt_requested
        self.preview()
        self.assertEqual(self.ctl.revert_runtime("someone-else"), "nothing")
        self.assertTrue(self.ctl.load_store().get("pendingRevert"))

    def test_watch_returns_after_keep_without_reverting(self):
        self.adopt = self.adopt_requested
        self.preview()
        txid = self.spawned[-1]
        self.run_cmd(self.ctl.confirm_layout)
        reloads = self.reloads
        self.assertEqual(self.ctl.watch(txid), 0)
        self.assertEqual(self.reloads, reloads)
        self.assertEqual(self.refresh(), 180.0)

    def test_watch_reverts_at_the_deadline(self):
        self.adopt = self.adopt_requested
        self.preview()
        txid = self.spawned[-1]
        store = self.ctl.load_store()
        store["pendingRevert"]["deadline"] = time.time() + 0.2
        self.ctl.save_store(store)
        self.assertEqual(self.ctl.watch(txid), 0)
        self.assertEqual(self.refresh(), 60.0)
        self.assertEqual(self.ctl.load_store()["lastTransaction"]["status"], "reverted")

    def test_restart_with_a_pending_preview_is_recovered(self):
        self.adopt = self.adopt_requested
        self.preview()
        store = self.ctl.load_store()
        store["pendingRevert"]["deadline"] = time.time() - 1
        self.ctl.save_store(store)
        fresh = load_ctl()
        for name in ("BACKUP_DIR", "PROFILES_PATH", "MONITORS_LUA", "PANEL_STATE"):
            setattr(fresh, name, getattr(self.ctl, name))
        fresh.reload_hypr = self._reload
        self.assertEqual(fresh.ensure_watchdog(), "reverted")
        self.assertEqual(self.refresh(), 60.0)
        self.assertEqual(self.text(), USER_MONITORS_LUA)

    def test_new_session_discards_without_touching_anything(self):
        self.adopt = self.adopt_requested
        os.environ["HYPRLAND_INSTANCE_SIGNATURE"] = "session-a"
        try:
            self.preview()
            os.environ["HYPRLAND_INSTANCE_SIGNATURE"] = "session-b"
            reloads = self.reloads
            self.assertEqual(self.ctl.ensure_watchdog(), "discarded")
            self.assertEqual(self.reloads, reloads)
            self.assertFalse(self.ctl.load_store().get("pendingRevert"))
            self.assertEqual(self.text(), USER_MONITORS_LUA)
        finally:
            os.environ.pop("HYPRLAND_INSTANCE_SIGNATURE", None)

    def test_dead_watchdog_is_replaced(self):
        self.adopt = self.adopt_requested
        self.preview()
        self.assertEqual(self.ctl.ensure_watchdog(), "respawned")  # pid 4242 is not a watchdog
        self.assertEqual(len(self.spawned), 2)

    def test_direct_write_is_refused_during_a_preview(self):
        self.adopt = self.adopt_requested
        self.preview()
        code, data = self.run_cmd(self.ctl.apply, {"monitors": [want_asus(), want_msi()]})
        self.assertEqual(code, 3)
        self.assertEqual(data["error"]["code"], "preview_pending")

    def test_direct_apply_writes_verifies_and_rolls_back(self):
        code, data = self.run_cmd(self.ctl.apply, {"monitors": [want_asus(), want_msi()]})
        self.assertEqual(code, 4)
        self.assertEqual(data["error"]["details"]["rollback"], "reverted")
        self.assertEqual(self.text(), USER_MONITORS_LUA)
        self.adopt = self.adopt_requested
        code, data = self.run_cmd(self.ctl.apply, {"monitors": [want_asus(), want_msi()]})
        self.assertEqual(code, 0, data)
        self.assertIn("1920x1080@180.00", self.text())

    def test_profile_goes_through_preview(self):
        self.adopt = self.adopt_requested
        self.ctl.merge_profile = lambda profile, live: [want_asus(), want_msi()]
        store = self.ctl.load_store()
        store["profiles"] = [{"name": "desk", "monitors": []}]
        self.ctl.save_store(store)
        code, data = self.run_cmd(self.ctl.apply_profile, "desk")
        self.assertEqual(code, 0, data)
        self.assertEqual(self.text(), USER_MONITORS_LUA)
        pending = self.ctl.load_store()["pendingRevert"]
        self.assertEqual(pending["profile"], "desk")
        self.assertNotEqual(self.ctl.load_store()["active"], "desk")
        self.run_cmd(self.ctl.confirm_layout)
        self.assertEqual(self.ctl.load_store()["active"], "desk")


class LegacyFilePreview(Sandbox):
    """A preview started by upstream Screens 1.16.1, which wrote the file."""

    def setUp(self):
        super().setUp()
        self.grant()
        written = USER_MONITORS_LUA + "-- BEGIN im0001gt.screens\n-- END im0001gt.screens\n"
        with open(self.ctl.MONITORS_LUA, "w") as fh:
            fh.write(written)
        self.written = written
        with open(self.ctl.REVERT_LUA, "w") as fh:
            fh.write(USER_MONITORS_LUA)
        store = self.ctl.load_store()
        store["pendingRevert"] = {"deadline": time.time() + 20, "layout": []}
        self.ctl.save_store(store)

    def test_revert_never_copies_the_old_file_back(self):
        code, data = self.run_cmd(self.ctl.revert_layout)
        self.assertEqual(code, 5)
        self.assertEqual(data["transaction"], "conflict")
        self.assertEqual(self.text(), self.written)
        self.assertFalse(self.ctl.load_store().get("pendingRevert"))
        self.assertIn(self.ctl.REVERT_LUA, data["error"]["message"])

    def test_keep_clears_it(self):
        code, data = self.run_cmd(self.ctl.confirm_layout)
        self.assertEqual(data["transaction"], "kept")
        self.assertFalse(self.ctl.load_store().get("pendingRevert"))
        self.assertEqual(self.text(), self.written)


class ReloadGuard(Sandbox):
    def test_reload_waits_while_omarchy_updates_config(self):
        ctl = load_ctl()
        answers = [0, 0, 1]
        calls = []

        def fake_run(cmd, timeout=4):
            calls.append(cmd)
            if cmd[0] == "omarchy-hyprland-reload-guard":
                return subprocess.CompletedProcess(cmd, answers.pop(0) if answers else 1, "", "")
            return subprocess.CompletedProcess(cmd, 0, "ok", "")

        ctl.run = fake_run
        ctl.time = type("T", (), {"time": staticmethod(time.time), "sleep": staticmethod(lambda s: None)})
        ctl.reload_hypr()
        self.assertEqual([c[0] for c in calls].count("omarchy-hyprland-reload-guard"), 3)
        self.assertEqual(calls[-1], ["hyprctl", "reload"])

    def test_no_background_write_during_a_preview(self):
        self.grant()
        store = self.ctl.load_store()
        store["pendingRevert"] = {"mode": "runtime", "txid": "x", "deadline": time.time() + 20}
        self.ctl.save_store(store)
        self.assertFalse(self.ctl.try_write_monitors_lua([want_asus(), want_msi()]))
        self.assertEqual(self.text(), USER_MONITORS_LUA)


if __name__ == "__main__":
    unittest.main()
