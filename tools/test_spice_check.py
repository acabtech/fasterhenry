"""Unit tests for tools/spice_check.py (no ngspice needed for preflight checks)."""

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import spice_check


class FrequencyPreflightTests(unittest.TestCase):
    def run_main(self, payload, freq="1000"):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            js, cir = root / "a.json", root / "a.cir"
            js.write_text(json.dumps(payload))
            cir.write_text("")
            with mock.patch.object(sys, "argv", ["spice_check.py", str(js), str(cir), freq]), \
                 mock.patch.object(spice_check, "subckt") as sub:
                rc = spice_check.main()
            return rc, sub.called

    def test_mismatched_or_empty_sweep_fails_before_ngspice(self):
        payload = {"frequencies_hz": [2000], "impedance_ohm": [[[{"re": 1, "im": 0}]]]}
        self.assertEqual(self.run_main(payload, "1000"), (1, False))
        self.assertEqual(self.run_main({"frequencies_hz": [], "impedance_ohm": []}), (1, False))


if __name__ == "__main__":
    unittest.main()
