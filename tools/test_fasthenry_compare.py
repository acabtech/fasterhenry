#!/usr/bin/env python3
"""Unit tests for `tools/fasthenry_compare.py`.

Run with:
    python3 -m unittest discover -s tools -p test_fasthenry_compare.py
"""

import argparse
import json
import os
import pathlib
import stat
import tempfile
import unittest

import fasthenry_compare as fc

FH_STUB = """#!/usr/bin/env python3
open("Zc.mat", "w").write(
    "Row 1: a to b\\n"
    "Impedance matrix for frequency = 1000 1 x 1\\n"
    "   1.0 +2.0j\\n")
"""

OURS_STUB = """#!/usr/bin/env python3
import json, sys
out = sys.argv[sys.argv.index("--json") + 1]
json.dump({"ports": [{"name": "a/b"}], "frequencies_hz": [1000],
           "impedance_ohm": [[[{"re": 1.0, "im": 2.0}]]],
           "provenance": {}}, open(out, "w"))
"""


def write_exe(path, text):
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


class CompareTests(unittest.TestCase):
    def test_reordered_ports_align_by_name(self) -> None:
        fh = [(1.0, [[1, 2], [3, 4]])]
        ours = [(1.0, [[4, 3], [2, 1]])]
        errs = fc.compare(["a", "b"], fh, ["b", "a"], ours)
        self.assertEqual(errs, [(1.0, 0.0)])

    def test_name_mismatch_raises(self) -> None:
        with self.assertRaises(ValueError):
            fc.compare(["a", "b"], [(1.0, [[1, 0], [0, 1]])],
                       ["x", "y"], [(1.0, [[1, 0], [0, 1]])])

    def test_duplicate_port_names_raise(self) -> None:
        # With names ['p', 'p'] every entry would be read from z[0][0],
        # hiding a difference confined to the second port.
        fh = [(1.0, [[1, 0], [0, 1]])]
        ours = [(1.0, [[1, 0], [0, 9]])]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            fc.compare(["p", "p"], fh, ["p", "p"], ours)

    def test_our_matrix_must_be_square_of_port_count(self) -> None:
        fh = [(1.0, [[1, 0], [0, 1]])]
        with self.assertRaisesRegex(ValueError, "not 2 x 2"):
            fc.compare(["a", "b"], fh, ["a", "b"], [(1.0, [[1]])])

    def test_messages_do_not_echo_port_names(self) -> None:
        sentinel = "SENTINELPORT"
        for fh_names, our_names in ((["p", "p"], ["p", "p"]),
                                    ([sentinel], ["other"])):
            with self.assertRaises(ValueError) as cm:
                fc.compare(fh_names, [(1.0, [[1]])], our_names, [(1.0, [[1]])])
            self.assertNotIn(sentinel, str(cm.exception))
            self.assertNotIn("other", str(cm.exception))


class ResolveExeTests(unittest.TestCase):
    def test_path_is_made_absolute_and_bare_name_kept(self) -> None:
        self.assertEqual(fc.resolve_exe("target/release/x"),
                         os.path.abspath("target/release/x"))
        self.assertEqual(fc.resolve_exe("fasterhenry"), "fasterhenry")


class OneDeckRelativeBinaryTests(unittest.TestCase):
    def test_relative_binary_paths_survive_temp_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            (root / "bin").mkdir()
            write_exe(root / "bin" / "fh", FH_STUB)
            write_exe(root / "bin" / "ours", OURS_STUB)
            (root / "deck.inp").write_text("title\n")
            old = os.getcwd()
            os.chdir(root)
            try:
                args = argparse.Namespace(
                    fasthenry="bin/fh", fasterhenry="bin/ours",
                    timeout=60, single_thread=False)
                row = fc.one_deck("deck.inp", args)
            finally:
                os.chdir(old)
        self.assertEqual(row["fasthenry"], "ok")
        self.assertEqual(row["fasterhenry"], "ok")
        self.assertNotIn("compare_error", row)
        self.assertEqual(row["err_worst"], (1000.0, 0.0))


LEAKY_STUB = """#!/usr/bin/env python3
import sys
sys.stderr.write("Error: bad token SENTINELTOKEN at node SENTINELNODE\\n")
sys.exit(3)
"""

BAD_SHAPE_STUB = """#!/usr/bin/env python3
import json, sys
out = sys.argv[sys.argv.index("--json") + 1]
json.dump({"ports": [{"name": "a/b"}], "frequencies_hz": [1000],
           "impedance_ohm": [[]], "provenance": {}}, open(out, "w"))
"""


class ReportLeakTests(unittest.TestCase):
    def _run(self, ours_stub):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            write_exe(root / "fh", FH_STUB)
            write_exe(root / "ours", ours_stub)
            (root / "deck.inp").write_text("title\n")
            args = argparse.Namespace(
                fasthenry=str(root / "fh"), fasterhenry=str(root / "ours"),
                timeout=60, single_thread=False)
            return fc.one_deck(str(root / "deck.inp"), args)

    def test_stderr_never_reaches_table_or_json(self) -> None:
        row = self._run(LEAKY_STUB)
        self.assertIn("exit 3", row["fasterhenry"])
        for text in (fc.table([row]), json.dumps(row)):
            self.assertNotIn("SENTINEL", text)

    def test_malformed_our_matrix_is_a_per_deck_error(self) -> None:
        row = self._run(BAD_SHAPE_STUB)
        self.assertIn("compare_error", row)
        self.assertIn("not 1 x 1", row["compare_error"])


NO_JSON_STUB = """#!/usr/bin/env python3
import sys
sys.exit(0)
"""

BROKEN_JSON_STUB = """#!/usr/bin/env python3
import sys
out = sys.argv[sys.argv.index("--json") + 1]
open(out, "w").write("{broken SENTINELTOKEN")
"""


class UnreadableJsonTests(unittest.TestCase):
    def test_missing_or_broken_json_is_per_deck_and_does_not_leak(self) -> None:
        for stub in (NO_JSON_STUB, BROKEN_JSON_STUB):
            with tempfile.TemporaryDirectory() as d:
                root = pathlib.Path(d)
                write_exe(root / "fh", FH_STUB)
                write_exe(root / "ours", stub)
                (root / "deck.inp").write_text("title\n")
                args = argparse.Namespace(
                    fasthenry=str(root / "fh"), fasterhenry=str(root / "ours"),
                    timeout=60, single_thread=False)
                rows = [fc.one_deck(str(root / "deck.inp"), args),
                        fc.one_deck(str(root / "deck.inp"), args)]
            for row in rows:
                self.assertEqual(row["fasterhenry"], "unreadable JSON")
                self.assertIn("fasterhenry_json_error", row)
                for text in (fc.table(rows), json.dumps(rows)):
                    self.assertNotIn("SENTINEL", text)
                # The other deck/tool columns are still populated and reportable.
                self.assertEqual(row["fasthenry"], "ok")


class LaunchAndTableTests(unittest.TestCase):
    def test_missing_binary_is_per_deck_and_does_not_abort(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            write_exe(root / "ours", OURS_STUB)
            (root / "deck.inp").write_text("title\n")
            args = argparse.Namespace(
                fasthenry=str(root / "bin" / "missing"), fasterhenry=str(root / "ours"),
                timeout=10, single_thread=False)
            row = fc.one_deck(str(root / "deck.inp"), args)
        self.assertEqual(row["fasthenry"], "failed (could not start)")
        self.assertEqual(row["fasterhenry"], "ok")
        self.assertIn("FastHenry failed (could not start)", fc.table([row]))

    def test_table_handles_none_counts_and_pipe_in_deck_name(self) -> None:
        row = {"deck": "two|ports\n.inp", "fasthenry": "ok", "fasterhenry": "ok",
               "filaments": None, "fasthenry_filaments": None}
        line = fc.table([row]).splitlines()[-1]
        self.assertNotIn("None", line)
        self.assertIn("two\\|ports .inp", line)
        self.assertIn("| — / — |", line)

    def test_empty_our_sweep_reports_clear_compare_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "sweep is empty"):
            fc.compare(["a"], [(1.0, [[1.0]])], ["a"], [])


if __name__ == "__main__":
    unittest.main()
