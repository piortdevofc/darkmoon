"""Testes de integracao da API (stdlib unittest).

Rodar: python -m unittest discover -s tests -v
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

API_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.tmp = tempfile.mkdtemp(prefix="agentapi_")
        cls.proc = subprocess.Popen(
            [
                sys.executable,
                os.path.join(API_DIR, "server.py"),
                "--port", str(cls.port),
                "--data-dir", os.path.join(cls.tmp, "data"),
            ],
            cwd=cls.tmp,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(100):
            try:
                urllib.request.urlopen(cls.base + "/health", timeout=1)
                return
            except Exception:
                time.sleep(0.1)
        raise RuntimeError("servidor nao subiu")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()

    def req(self, method, path, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        r = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def wait(self, run_id, timeout=30):
        end = time.time() + timeout
        while time.time() < end:
            _, run = self.req("GET", f"/v1/runs/{run_id}")
            if run["status"] in ("succeeded", "failed", "cancelled"):
                return run
            time.sleep(0.2)
        self.fail("timeout esperando o run terminar")

    def test_tools_listados(self):
        code, body = self.req("GET", "/v1/tools")
        self.assertEqual(code, 200)
        for name in ("shell", "read", "write", "patch", "list", "finish"):
            self.assertIn(name, body["tools"])

    def test_script_run_success(self):
        target = os.path.join(self.tmp, "saida.txt")
        code, run = self.req("POST", "/v1/runs", {
            "goal": "criar e ler arquivo",
            "cwd": self.tmp,
            "steps": [
                {"tool": "shell", "input": {"command": "echo hello"}},
                {"tool": "write", "input": {"path": "saida.txt", "content": "conteudo"}},
                {"tool": "read", "input": {"path": "saida.txt"}},
            ],
        })
        self.assertEqual(code, 202)
        done = self.wait(run["id"])
        self.assertEqual(done["status"], "succeeded")
        self.assertTrue(os.path.exists(target))
        with open(target, encoding="utf-8") as f:
            self.assertEqual(f.read(), "conteudo")

    def test_script_run_failure(self):
        code, run = self.req("POST", "/v1/runs", {
            "goal": "falhar",
            "cwd": self.tmp,
            "retries": 0,
            "steps": [{"tool": "shell", "input": {"command": "exit 3"}}],
        })
        self.assertEqual(code, 202)
        done = self.wait(run["id"])
        self.assertEqual(done["status"], "failed")

    def test_fetch_tool(self):
        code, run = self.req("POST", "/v1/runs", {
            "goal": "buscar health pela web",
            "cwd": self.tmp,
            "retries": 0,
            "steps": [
                {"tool": "fetch", "input": {"url": f"http://127.0.0.1:{self.port}/health"}},
            ],
        })
        self.assertEqual(code, 202)
        done = self.wait(run["id"])
        self.assertEqual(done["status"], "succeeded")
        self.assertIn('"ok": true', done["steps_log"][0]["output"])

    def test_llm_run_with_mock_provider(self):
        prov_port = free_port()
        prov = subprocess.Popen(
            [sys.executable, os.path.join(API_DIR, "tests", "mock_provider.py"), str(prov_port)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(50):
                try:
                    socket.create_connection(("127.0.0.1", prov_port), timeout=0.2).close()
                    break
                except OSError:
                    time.sleep(0.1)
            target = os.path.join(self.tmp, "llm_proof.txt")
            code, run = self.req("POST", "/v1/runs", {
                "goal": "prove o loop llm",
                "cwd": self.tmp,
                "max_steps": 5,
                "provider": {"base_url": f"http://127.0.0.1:{prov_port}/v1", "model": "mock"},
            })
            self.assertEqual(code, 202)
            done = self.wait(run["id"])
            self.assertEqual(done["status"], "succeeded")
            self.assertEqual(done["result"], "objetivo atingido")
            self.assertTrue(os.path.exists(target))
            executed = [s for s in done["steps_log"] if s["tool"] != "finish"]
            self.assertEqual([s["tool"] for s in executed], ["shell", "write"])
        finally:
            prov.terminate()
            prov.wait(timeout=5)

    def test_sem_goal_nem_steps(self):
        r = urllib.request.Request(
            self.base + "/v1/runs",
            data=b"{}",
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(r, timeout=10)
        self.assertEqual(ctx.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
