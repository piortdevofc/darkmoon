"""Testes das utilidades de auto-melhoria (snapshot/restore/gate de testes)."""

import os
import sys
import tempfile
import unittest

API_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, API_DIR)

from self_improve import restore, run_tests, snapshot  # noqa: E402


class SelfImproveUtilsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="selfimp_")
        self.api = os.path.join(self.tmp, "api")
        os.makedirs(os.path.join(self.api, "tests"))

    def _write(self, rel, content):
        path = os.path.join(self.api, rel)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def test_snapshot_e_restore(self):
        self._write("server.py", "v1\n")
        self._write(os.path.join("tests", "test_x.py"), "t1\n")
        backup = snapshot(self.api, os.path.join(self.tmp, "bk"))
        self._write("server.py", "v2\n")
        self._write(os.path.join("tests", "test_y.py"), "novo\n")
        restore(self.api, backup)
        with open(os.path.join(self.api, "server.py"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "v1\n")
        self.assertTrue(os.path.exists(os.path.join(self.api, "tests", "test_x.py")))
        self.assertFalse(os.path.exists(os.path.join(self.api, "tests", "test_y.py")))

    def test_run_tests_gate(self):
        self._write(
            os.path.join("tests", "test_ok.py"),
            "import unittest\n\nclass T(unittest.TestCase):\n"
            "    def test_ok(self):\n        self.assertTrue(True)\n",
        )
        ok, out = run_tests(self.api)
        self.assertTrue(ok, out)
        self._write(
            os.path.join("tests", "test_bad.py"),
            "import unittest\n\nclass T(unittest.TestCase):\n"
            "    def test_bad(self):\n        self.fail('quebrado')\n",
        )
        ok, _ = run_tests(self.api)
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
