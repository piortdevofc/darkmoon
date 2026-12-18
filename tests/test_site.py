"""Checagem automatizada do site em docs/: estrutura + screenshots em duas larguras."""

import functools
import http.server
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

API_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(API_DIR, "docs")

BROWSER_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)


def find_browser():
    for path in BROWSER_CANDIDATES:
        if os.path.isfile(path):
            return path
    for name in ("msedge", "google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass


class SiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handler = functools.partial(_QuietHandler, directory=DOCS)
        cls.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def test_assets_paginas_e_links(self):
        for name in ("index.html", "kore.html", "runs.html", "style.css", "app.js", "states.js", "runs.js"):
            self.assertTrue(os.path.isfile(os.path.join(DOCS, name)), name)

        with open(os.path.join(DOCS, "index.html"), encoding="utf-8") as f:
            index = f.read()
        with open(os.path.join(DOCS, "kore.html"), encoding="utf-8") as f:
            kore = f.read()
        with open(os.path.join(DOCS, "runs.html"), encoding="utf-8") as f:
            runs = f.read()

        for needle in (
            "https://github.com/piortdevofc/darkmoon",
            'href="kore.html"',
            'id="recursos"',
            'id="provedores"',
            'id="run-por-dentro"',
            'id="arquitetura"',
            'id="roadmap"',
            'src="app.js"',
            'src="states.js"',
            'data-states-demo',
        ):
            self.assertIn(needle, index)
        for needle in (
            "https://github.com/RyanNXZ9/Kore",
            "https://github.com/piortdevofc/darkmoon",
            "dark_moon_run",
            "AGENT_API_TOKEN",
            'href="index.html"',
        ):
            self.assertIn(needle, kore)
        for needle in (
            'src="states.js"',
            'src="runs.js"',
            "data-runs-list",
            "data-run-detail",
            'id="api-base"',
        ):
            self.assertIn(needle, runs)

    @unittest.skipIf(find_browser() is None, "navegador headless indisponivel")
    def test_screenshots_duas_larguras(self):
        browser = find_browser()
        tmp = tempfile.mkdtemp(prefix="site_shot_")
        for label, width, height in (("mobile", 390, 844), ("desktop", 1440, 900)):
            out = os.path.join(tmp, f"{label}.png")
            profile = os.path.join(tmp, f"profile_{label}")
            proc = subprocess.run(
                [
                    browser,
                    "--headless=new",
                    "--disable-gpu",
                    "--no-first-run",
                    f"--user-data-dir={profile}",
                    f"--window-size={width},{height}",
                    "--hide-scrollbars",
                    "--virtual-time-budget=2500",
                    f"--screenshot={out}",
                    f"http://127.0.0.1:{self.port}/index.html",
                ],
                capture_output=True,
                timeout=120,
            )
            detail = proc.stderr.decode("utf-8", "replace")[:2000]
            # o processo headless pode sair antes da escrita final do PNG: espera o arquivo
            deadline = time.time() + 90
            while time.time() < deadline and not os.path.isfile(out):
                time.sleep(0.5)
            self.assertTrue(os.path.isfile(out), f"{label}: sem screenshot\n{detail}")
            size = os.path.getsize(out)
            self.assertGreater(size, 20000, f"{label}: screenshot suspeito ({size} bytes)\n{detail}")


if __name__ == "__main__":
    unittest.main()
