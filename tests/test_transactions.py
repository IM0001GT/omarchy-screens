"""Transactions on monitors.lua: a preview writes the Screens block, and a
revert puts back only what Screens wrote."""

import copy
import os
import time
import unittest

from display_fixtures import USER_MONITORS_LUA, Sandbox, want_asus, want_msi
from test_workspaces import load_ctl


class FilePreview(Sandbox):
    def setUp(self):
        super().setUp()
        self.grant()

    def adopt_requested(self, live):
        out = copy.deepcopy(live)
        for m in out:
            if m["name"] == "DP-2":
                m["refreshRate"] = 180.0
        return out

    def preview(self, msi="1920x1080@180.00", **extra):
        payload = {"monitors": [want_asus(), want_msi(msi)]}
        payload.update(extra)
        return self.run_cmd(self.ctl.apply, payload, preview=True)

    def test_preview_then_revert_restores_bytes(self):
        self.adopt = self.adopt_requested
        code, data = self.preview()
        self.assertEqual(code, 0, data)
        self.assertEqual(data["transaction"], "pending")
        self.assertIn("1920x1080@180.00", self.text())
        code, data = self.run_cmd(self.ctl.revert_layout)
        self.assertEqual(data["transaction"], "reverted")
        self.assertEqual(self.text(), USER_MONITORS_LUA)
        self.assertFalse(self.ctl.load_store().get("pendingRevert"))

    def test_config_errors_roll_back(self):
        self.errors = "monitors.lua:3: bad"
        code, _ = self.preview()
        self.assertEqual(code, 1)
        self.assertEqual(self.text(), USER_MONITORS_LUA)

    def test_outside_edit_during_preview_survives_revert(self):
        self.preview()
        text = self.text().replace("-- ASUS: force 200Hz.", "-- ASUS: my note")
        with open(self.ctl.MONITORS_LUA, "w") as fh:
            fh.write(text)
        code, data = self.run_cmd(self.ctl.revert_layout)
        self.assertEqual(data["transaction"], "reverted")
        self.assertIn("-- ASUS: my note", self.text())
        self.assertNotIn("im0001gt.screens", self.text())

    def test_block_edit_during_preview_makes_revert_a_conflict(self):
        self.preview()
        edited = self.text().replace("1920x1080@180.00", "1920x1080@165.00")
        with open(self.ctl.MONITORS_LUA, "w") as fh:
            fh.write(edited)
        code, data = self.run_cmd(self.ctl.revert_layout)
        self.assertEqual(code, 5)
        self.assertEqual(data["transaction"], "conflict")
        self.assertEqual(self.text(), edited)

    def test_stale_config_hash_is_refused(self):
        code, data = self.preview(configHash="0" * 64)
        self.assertEqual(code, 3)
        self.assertEqual(data["error"]["code"], "changed_externally")
        self.assertEqual(self.text(), USER_MONITORS_LUA)

    def test_second_apply_keeps_the_first_undo_point(self):
        self.preview()
        self.preview("1920x1080@143.98")
        self.run_cmd(self.ctl.revert_layout)
        self.assertEqual(self.text(), USER_MONITORS_LUA)

    def test_keep(self):
        self.preview()
        code, data = self.run_cmd(self.ctl.confirm_layout)
        self.assertEqual(data["transaction"], "kept")
        self.assertIn("1920x1080@180.00", self.text())

    def test_pending_revert_survives_a_restart(self):
        self.preview()
        store = self.ctl.load_store()
        store["pendingRevert"]["deadline"] = time.time() - 1
        self.ctl.save_store(store)
        fresh = load_ctl()
        for name in ("BACKUP_DIR", "PROFILES_PATH", "MONITORS_LUA", "REVERT_LUA", "PANEL_STATE"):
            setattr(fresh, name, getattr(self.ctl, name))
        fresh.reload_hypr = lambda: None
        fresh.snapshot = lambda: {"monitors": []}
        self.assertTrue(fresh.pending_revert_due())
        self.run_cmd(fresh.revert_layout)
        self.assertEqual(self.text(), USER_MONITORS_LUA)


if __name__ == "__main__":
    unittest.main()
