"""Modes are checked against what each display advertises, exactly."""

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


class Modes(Sandbox):
    def test_fractional_modes_are_kept_exactly(self):
        self.assertEqual(self.ctl.validate_modes([want_asus("2560x1080@200.01")], self.live), [])
        self.assertEqual(self.ctl.validate_modes([want_msi("1920x1080@180.00")], self.live), [])
        self.assertEqual(self.ctl.validate_modes([want_msi("1920x1080@143.98")], self.live), [])

    def test_unadvertised_or_rounded_modes_are_refused(self):
        for mode in ("2560x1080@200", "2560x1080@200.00", "2560x1080@240.00", "3840x2160@60.00"):
            bad = self.ctl.validate_modes([want_asus(mode)], self.live)
            self.assertEqual(len(bad), 1, mode)
            self.assertEqual(bad[0]["requested"], mode)

    def test_preferred_and_disabled_pass(self):
        off = want_msi("9999x9999@1")
        off["enabled"] = False
        self.assertEqual(self.ctl.validate_modes([want_asus("preferred"), off], self.live), [])

    def test_disconnected_display_is_refused_unless_drm_sees_it(self):
        ghost = want_msi()
        ghost["name"] = "HDMI-A-1"
        self.assertTrue(self.ctl.validate_modes([ghost], self.live, drm_names=[]))
        ghost["mode"] = "preferred"
        self.assertEqual(self.ctl.validate_modes([ghost], self.live, drm_names=["HDMI-A-1"]), [])

    def test_display_without_a_mode_list_keeps_only_its_current_mode(self):
        self.live[1]["availableModes"] = []
        self.assertEqual(self.ctl.validate_modes([want_msi("1920x1080@60")], self.live), [])
        self.assertTrue(self.ctl.validate_modes([want_msi("1920x1080@180.00")], self.live))

    def test_labels_round_but_ids_do_not(self):
        parsed = self.ctl.parse_mode("2560x1080@200.01Hz")
        self.assertEqual(parsed["id"], "2560x1080@200.01")
        self.assertEqual(parsed["refreshLabel"], "200.01 Hz")


if __name__ == "__main__":
    unittest.main()
