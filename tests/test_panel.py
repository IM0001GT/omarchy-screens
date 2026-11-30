"""Static checks on the panel's commands."""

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


class NightLight(unittest.TestCase):
    def test_off_restores_identity_like_omarchy(self):
        with open(os.path.join(os.path.dirname(HERE), "Screens.qml"), encoding="utf-8") as fh:
            qml = fh.read()
        start = qml.index("function setNightlight(value)")
        body = qml[start:qml.index("function previewNightlight", start)]
        self.assertIn("hyprctl hyprsunset identity", body)
        self.assertNotIn("pkill", qml)
        self.assertIn("uwsm-app -- hyprsunset", body)


if __name__ == "__main__":
    unittest.main()


if __name__ == "__main__":
    unittest.main()
