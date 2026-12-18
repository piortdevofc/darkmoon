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

    def req_raw(self, method, path, body=None, headers=None):
        """Como req, mas devolve (codigo, json) tambem para respostas de erro."""
        data = json.dumps(body).encode("utf-8") if body is not None else None
        r = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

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

    def test_docs_estaticos_na_mesma_origem(self):
        with urllib.request.urlopen(self.base + "/docs/runs.html", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("text/html", resp.headers.get("Content-Type"))
            self.assertIn("states.js", resp.read().decode("utf-8"))
        with urllib.request.urlopen(self.base + "/docs/", timeout=10) as resp:
            self.assertIn("DARK MOON", resp.read().decode("utf-8"))

    def test_docs_bloqueia_traversal(self):
        for path in ("/docs/%2e%2e/server.py", "/docs/..%2fserver.py", "/docs/%00index.html"):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(self.base + path, timeout=10)
            self.assertEqual(ctx.exception.code, 404, path)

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

    def test_payload_invalido_retorna_400(self):
        steps = [{"tool": "shell", "input": {"command": "echo x"}}]
        casos = [
            {"goal": "x", "cwd": self.tmp, "steps": steps, "max_steps": "abc"},
            {"goal": "x", "cwd": self.tmp, "steps": steps, "retries": [1]},
            {"goal": "x", "cwd": self.tmp, "steps": steps, "timeout": "zzz"},
            {"goal": 123, "cwd": self.tmp, "steps": steps},
            {"goal": "x", "cwd": 5, "steps": steps},
            [],
        ]
        for body in casos:
            code, out = self.req_raw("POST", "/v1/runs", body)
            self.assertEqual(code, 400, body)
            self.assertIn("error", out)

    def test_idempotency_key(self):
        body = {
            "goal": "idem",
            "cwd": self.tmp,
            "steps": [{"tool": "shell", "input": {"command": "echo idem"}}],
        }
        code1, run1 = self.req_raw("POST", "/v1/runs", body, {"Idempotency-Key": "chave-teste"})
        code2, run2 = self.req_raw("POST", "/v1/runs", body, {"Idempotency-Key": "chave-teste"})
        code3, run3 = self.req_raw("POST", "/v1/runs", body, {"Idempotency-Key": "outra-chave"})
        self.assertEqual((code1, code2, code3), (202, 202, 202))
        self.assertEqual(run1["id"], run2["id"])
        self.assertNotEqual(run1["id"], run3["id"])
        self.assertEqual(self.wait(run1["id"])["status"], "succeeded")

    def test_reconcile_de_orfao_no_boot(self):
        tmp = tempfile.mkdtemp(prefix="agentapi_orphan_")
        data = os.path.join(tmp, "data")
        for run_id, status in (("run_orphan000001", "running"), ("run_done000000001", "succeeded")):
            run_dir = os.path.join(data, run_id)
            os.makedirs(run_dir)
            with open(os.path.join(run_dir, "run.json"), "w", encoding="utf-8") as f:
                json.dump({"id": run_id, "status": status, "created_at": time.time()}, f)
        port = free_port()
        proc = subprocess.Popen(
            [
                sys.executable,
                os.path.join(API_DIR, "server.py"),
                "--port", str(port),
                "--data-dir", data,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(base + "/health", timeout=1)
                    break
                except Exception:
                    time.sleep(0.1)
            with urllib.request.urlopen(base + "/v1/runs/run_orphan000001", timeout=10) as resp:
                orfao = json.loads(resp.read().decode("utf-8"))
            with urllib.request.urlopen(base + "/v1/runs/run_done000000001", timeout=10) as resp:
                concluido = json.loads(resp.read().decode("utf-8"))
        finally:
            proc.terminate()
            proc.wait(timeout=5)
        self.assertEqual(orfao["status"], "failed")
        self.assertIn("reinicio", orfao["error"])
        self.assertEqual(concluido["status"], "succeeded")


if __name__ == "__main__":
    unittest.main()
