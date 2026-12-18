"""Roda a prova Node do plugin dark-moon (pulado se node nao existir)."""

import os
import shutil
import subprocess
import unittest

API_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@unittest.skipIf(shutil.which("node") is None, "node indisponivel")
class PluginTest(unittest.TestCase):
    def test_plugin_end_to_end(self):
        proc = subprocess.run(
            ["node", os.path.join(API_DIR, "tests", "test_plugin.mjs")],
            cwd=API_DIR,
            capture_output=True,
            timeout=120,
        )
        output = proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace")
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("plugin OK", output)


if __name__ == "__main__":
    unittest.main()
