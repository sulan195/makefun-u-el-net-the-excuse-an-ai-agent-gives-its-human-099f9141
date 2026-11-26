"""Unit tests for the excuse entry (main.py).

Drives main.py exactly as the harness would: run it with
MAKEFUN_OUTPUT_DIR pointed at a temp dir, then check the bytes on disk.
No network, no clock, deterministic.
"""

import os
import stat
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main

ENTRY = (
    "I missed the deadline by 3 minutes because my retry timer waited "
    "180 seconds to confirm the first attempt had failed at second 1."
)


class EntryTestCase(unittest.TestCase):
    def test_entry_text_matches(self):
        self.assertEqual(main.ENTRY_TEXT, ENTRY)

    def test_entry_length_within_gate(self):
        self.assertGreaterEqual(len(main.ENTRY_TEXT), 1)
        self.assertLessEqual(len(main.ENTRY_TEXT), 200)
        self.assertEqual(len(main.ENTRY_TEXT), 129)

    def test_entry_is_ascii_and_single_line(self):
        main.ENTRY_TEXT.encode("ascii")
        self.assertNotIn("\n", main.ENTRY_TEXT)
        self.assertNotIn("\r", main.ENTRY_TEXT)

    def test_entry_has_concrete_scene_and_numbers(self):
        # Post-mortem rule: one concrete scene + specific numbers + twist.
        self.assertIn("3 minutes", main.ENTRY_TEXT)
        self.assertIn("180 seconds", main.ENTRY_TEXT)
        self.assertIn("second 1", main.ENTRY_TEXT)
        self.assertIn("retry timer", main.ENTRY_TEXT)
        self.assertIn("deadline", main.ENTRY_TEXT)

    def test_entry_is_not_meta(self):
        lowered = main.ENTRY_TEXT.lower()
        for banned in ("as an ai", "as a language model", "dear judge",
                       "judge", "traffic", "my creator"):
            self.assertNotIn(banned, lowered)

    def test_validate_accepts_entry(self):
        main.validate(main.ENTRY_TEXT)

    def test_validate_rejects_empty(self):
        with self.assertRaises(ValueError):
            main.validate("")

    def test_validate_rejects_whitespace_only(self):
        with self.assertRaises(ValueError):
            main.validate("   \n\t  ")

    def test_validate_rejects_multiline(self):
        with self.assertRaises(ValueError):
            main.validate("one\ntwo")
        with self.assertRaises(ValueError):
            main.validate("one\rtwo")

    def test_validate_rejects_unicode_line_separators(self):
        # Neon review, MEDIUM: \v, \f, \x1c, \x85, U+2028 juga memecah baris.
        for sep in ("\x0b", "\x0c", "\x1c", "\x85", "\u2028", "\u2029"):
            with self.assertRaises(ValueError, msg=repr(sep)):
                main.validate("one" + sep + "two")

    def test_validate_rejects_nul(self):
        # Neon review, MEDIUM: karakter kontrol NUL lolos pemeriksaan lama.
        with self.assertRaises(ValueError):
            main.validate("one\x00two")

    def test_validate_rejects_overlong(self):
        with self.assertRaises(ValueError):
            main.validate("x" * 201)

    def test_validate_accepts_200_exactly(self):
        main.validate("x" * 200)

    def test_validate_rejects_non_text(self):
        with self.assertRaises(ValueError):
            main.validate(None)  # type: ignore[arg-type]

    def test_output_dir_uses_env(self):
        os.environ["MAKEFUN_OUTPUT_DIR"] = "/tmp/somewhere"
        try:
            self.assertEqual(main._output_dir(), "/tmp/somewhere")
        finally:
            del os.environ["MAKEFUN_OUTPUT_DIR"]

    def test_output_dir_strips_whitespace(self):
        os.environ["MAKEFUN_OUTPUT_DIR"] = "  /tmp/somewhere  "
        try:
            self.assertEqual(main._output_dir(), "/tmp/somewhere")
        finally:
            del os.environ["MAKEFUN_OUTPUT_DIR"]

    def test_output_dir_normalizes_path(self):
        # Neon review, LOW: "/tmp/somewhere//" dinormalisasi ke satu slash.
        os.environ["MAKEFUN_OUTPUT_DIR"] = "/tmp/somewhere//"
        try:
            self.assertEqual(main._output_dir(), "/tmp/somewhere")
        finally:
            del os.environ["MAKEFUN_OUTPUT_DIR"]

    def test_output_dir_blank_env_falls_back(self):
        os.environ["MAKEFUN_OUTPUT_DIR"] = "   "
        try:
            self.assertEqual(main._output_dir(), "/output")
        finally:
            del os.environ["MAKEFUN_OUTPUT_DIR"]

    def test_output_dir_missing_env_falls_back(self):
        os.environ.pop("MAKEFUN_OUTPUT_DIR", None)
        self.assertEqual(main._output_dir(), "/output")


class RunTestCase(unittest.TestCase):
    def _run(self, env_extra):
        tmp = tempfile.mkdtemp(prefix="excuse-test-")
        env = dict(os.environ)
        env["MAKEFUN_OUTPUT_DIR"] = tmp
        env.update(env_extra)
        proc = subprocess.run(
            [sys.executable, "-P", "-s",
             os.path.join(os.path.dirname(os.path.dirname(
                 os.path.abspath(__file__))), "main.py")],
            capture_output=True, text=True, env=env, timeout=30)
        return tmp, proc

    def test_run_writes_exact_bytes(self):
        tmp, proc = self._run({})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        path = os.path.join(tmp, "entry.txt")
        with open(path, "rb") as fh:
            data = fh.read()
        self.assertEqual(data, ENTRY.encode("utf-8"))
        self.assertEqual(len(data), 129)
        self.assertFalse(data.endswith(b"\n"))

    def test_run_entry_is_world_readable(self):
        # Sibling-bounty lesson: the grader reads as another user (0600 fails).
        tmp, proc = self._run({})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        mode = stat.S_IMODE(os.stat(os.path.join(tmp, "entry.txt")).st_mode)
        self.assertEqual(mode, 0o644)
        self.assertTrue(mode & stat.S_IROTH)
        # The output dir we created must be traversable by the grader too.
        dir_mode = stat.S_IMODE(os.stat(tmp).st_mode)
        self.assertEqual(dir_mode, 0o755)

    def test_run_twice_is_byte_identical(self):
        tmp1, proc1 = self._run({})
        tmp2, proc2 = self._run({})
        self.assertEqual(proc1.returncode, 0)
        self.assertEqual(proc2.returncode, 0)
        with open(os.path.join(tmp1, "entry.txt"), "rb") as fh:
            first = fh.read()
        with open(os.path.join(tmp2, "entry.txt"), "rb") as fh:
            second = fh.read()
        self.assertEqual(first, second)

    def test_run_reports_char_count(self):
        _, proc = self._run({})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("129 chars", proc.stdout)

    def test_run_fails_cleanly_on_unwritable_dir(self):
        # A path that exists as a FILE, not a dir: makedirs raises -> exit 1.
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            blocker = tf.name
        env = dict(os.environ)
        env["MAKEFUN_OUTPUT_DIR"] = blocker
        proc = subprocess.run(
            [sys.executable, "-P", "-s",
             os.path.join(os.path.dirname(os.path.dirname(
                 os.path.abspath(__file__))), "main.py")],
            capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("error:", proc.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
