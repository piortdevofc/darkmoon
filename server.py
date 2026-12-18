"""API HTTP do agente autonomo (stdlib, zero dependencias).

Endpoints:
  GET    /health
  GET    /v1/tools
  POST   /v1/runs
  GET    /v1/runs
  GET    /v1/runs/{id}
  GET    /v1/runs/{id}/events   (SSE)
  POST   /v1/runs/{id}/cancel
  DELETE /v1/runs/{id}

Rodar: python server.py --port 8787
"""

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

from agent import execute_run, execute_self_improve
from prompts import SELF_IMPROVE_GOAL
from provider import resolve_provider
from store import RunStore
from tools import TOOL_SCHEMAS

API_DIR = os.path.dirname(os.path.abspath(__file__))
DOCS_DIR = os.path.join(API_DIR, "docs")
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}
STORE = None
TOKEN = None
EXECUTOR = ThreadPoolExecutor(max_workers=8)


# ---------------------------------------------------------------- handlers

def h_health(req, match):
    req._json(200, {"ok": True})


def h_tools(req, match):
    req._json(200, {"tools": TOOL_SCHEMAS})


def h_create_run(req, match):
    try:
        body = req._body()
    except ValueError as exc:
        req._json(400, {"error": str(exc)})
        return
    if not isinstance(body, dict):
        req._json(400, {"error": "corpo deve ser um objeto JSON"})
        return
    goal = body.get("goal")
    if goal is not None and not isinstance(goal, str):
        req._json(400, {"error": "'goal' deve ser string"})
        return
    goal = (goal or "").strip()
    steps = body.get("steps")
    if isinstance(steps, list):
        steps = [s for s in steps if isinstance(s, dict)]
    else:
        steps = None
    if not goal and not steps:
        req._json(400, {"error": "informe 'goal' ou 'steps'"})
        return
    cwd_raw = body.get("cwd")
    if cwd_raw is not None and not isinstance(cwd_raw, str):
        req._json(400, {"error": "'cwd' deve ser string"})
        return
    cwd = os.path.abspath(os.path.expanduser(cwd_raw or os.getcwd()))
    if not os.path.isdir(cwd):
        req._json(400, {"error": f"cwd inexistente: {cwd}"})
        return
    provider = resolve_provider(body)
    if not steps and provider is None:
        req._json(400, {
            "error": "sem 'steps' e sem provedor: defina AGENT_BASE_URL/AGENT_MODEL (e AGENT_API_KEY se preciso) "
                     "ou envie provider no payload"
        })
        return
    try:
        max_steps = int(body.get("max_steps") or 40)
        retries = int(body.get("retries") if body.get("retries") is not None else (2 if steps else 3))
        timeout = float(body.get("timeout") or 120)
    except (TypeError, ValueError):
        req._json(400, {"error": "'max_steps', 'retries' e 'timeout' devem ser numericos"})
        return
    public_provider = None
    if provider:
        public_provider = {"base_url": provider["base_url"], "model": provider["model"]}
    run, created = STORE.create_idempotent({
        "goal": goal,
        "cwd": cwd,
        "platform": sys.platform,
        "mode": "script" if steps else "llm",
        "max_steps": max_steps,
        "retries": retries,
        "timeout": timeout,
        "provider": public_provider,
        "steps": steps or [],
    }, (req.headers.get("Idempotency-Key") or "").strip() or None)
    if created:
        EXECUTOR.submit(execute_run, run["id"], STORE, {"provider": provider})
    req._json(202, run)


def h_self_improve(req, match):
    provider = resolve_provider(None)
    if provider is None:
        req._json(400, {
            "error": "configure um provedor (AGENT_BASE_URL/AGENT_MODEL ou .env) para a auto-melhoria"
        })
        return
    body = {}
    if int(req.headers.get("Content-Length") or 0):
        try:
            body = req._body()
        except ValueError as exc:
            req._json(400, {"error": str(exc)})
            return
    if not isinstance(body, dict):
        req._json(400, {"error": "corpo deve ser um objeto JSON"})
        return
    try:
        max_steps = int(body.get("max_steps") or 30)
        retries = int(body.get("retries") or 3)
        timeout = float(body.get("timeout") or 120)
    except (TypeError, ValueError):
        req._json(400, {"error": "'max_steps', 'retries' e 'timeout' devem ser numericos"})
        return
    focus = body.get("goal")
    if focus is not None and not isinstance(focus, str):
        req._json(400, {"error": "'goal' deve ser string"})
        return
    focus = (focus or "").strip()
    goal = SELF_IMPROVE_GOAL + (f"\nFOCO PEDIDO PELO OPERADOR: {focus}" if focus else "")
    run, created = STORE.create_idempotent({
        "goal": goal,
        "cwd": API_DIR,
        "platform": sys.platform,
        "mode": "self_improve",
        "max_steps": max_steps,
        "retries": retries,
        "timeout": timeout,
        "provider": {"base_url": provider["base_url"], "model": provider["model"]},
        "steps": [],
    }, (req.headers.get("Idempotency-Key") or "").strip() or None)
    if created:
        EXECUTOR.submit(
            execute_self_improve,
            run["id"],
            STORE,
            {"provider": provider},
            API_DIR,
            os.path.join(STORE.root, "backups", run["id"]),
        )
    req._json(202, run)


def h_list_runs(req, match):
    req._json(200, {"runs": STORE.list_runs(limit=50)})


def h_get_run(req, match):
    run = STORE.get(match.group("id"))
    if not run:
        req._json(404, {"error": "run nao encontrado"})
        return
    req._json(200, run)


def h_cancel_run(req, match):
    run = STORE.get(match.group("id"))
    if not run:
        req._json(404, {"error": "run nao encontrado"})
        return
    STORE.update(run["id"], cancel_requested=True)
    STORE.append_event(run["id"], {"type": "cancel_requested"})
    req._json(202, {"id": run["id"], "cancel_requested": True})


def h_delete_run(req, match):
    run_id = match.group("id")
    if STORE.get(run_id) is None:
        req._json(404, {"error": "run nao encontrado"})
        return
    STORE.update(run_id, cancel_requested=True)
    STORE.delete(run_id)
    req._json(200, {"deleted": run_id})


def h_stream_events(req, match):
    run_id = match.group("id")
    if STORE.get(run_id) is None:
        req._json(404, {"error": "run nao encontrado"})
        return
    req.send_response(200)
    req.send_header("Content-Type", "text/event-stream; charset=utf-8")
    req.send_header("Cache-Control", "no-cache")
    req.send_header("Connection", "close")
    req.end_headers()
    path = STORE.events_path(run_id)
    pos = 0
    deadline = time.time() + 900
    try:
        while time.time() < deadline:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    f.seek(pos)
                    chunk = f.read()
                    pos = f.tell()
                if chunk:
                    for line in chunk.splitlines():
                        req.wfile.write(f"data: {line}\n\n".encode("utf-8"))
                    req.wfile.flush()
            cur = STORE.get(run_id) or {}
            if cur.get("status") in ("succeeded", "failed", "cancelled"):
                break
            time.sleep(0.25)
        req.wfile.write(b'data: {"type": "end"}\n\n')
        req.wfile.flush()
    except (BrokenPipeError, ConnectionResetError):
        pass


ROUTES = [
    ("GET", re.compile(r"^/health$"), h_health),
    ("GET", re.compile(r"^/v1/tools$"), h_tools),
    ("POST", re.compile(r"^/v1/self-improve$"), h_self_improve),
    ("POST", re.compile(r"^/v1/runs$"), h_create_run),
    ("GET", re.compile(r"^/v1/runs$"), h_list_runs),
    ("GET", re.compile(r"^/v1/runs/(?P<id>[\w.-]+)/events$"), h_stream_events),
    ("POST", re.compile(r"^/v1/runs/(?P<id>[\w.-]+)/cancel$"), h_cancel_run),
    ("GET", re.compile(r"^/v1/runs/(?P<id>[\w.-]+)$"), h_get_run),
    ("DELETE", re.compile(r"^/v1/runs/(?P<id>[\w.-]+)$"), h_delete_run),
]


# ---------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    server_version = "DarkMoon/1.0"

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _dispatch(self, method):
        path = self.path.split("?", 1)[0]
        if method == "GET" and self._serve_static(path):
            return
        if TOKEN and path != "/health":
            if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                self._json(401, {"error": "unauthorized"})
                return
        for m, regex, handler in ROUTES:
            if m != method:
                continue
            match = regex.match(path)
            if match:
                handler(self, match)
                return
        self._json(404, {"error": "not found", "path": path})

    def _serve_static(self, path):
        """Serve docs/ em /docs/ na mesma origem da API (sem CORS)."""
        prefix = "/docs/"
        if not path.startswith(prefix):
            return False
        rel = unquote(path[len(prefix):]) or "index.html"
        if "\x00" in rel:
            return False
        root = os.path.normpath(DOCS_DIR)
        target = os.path.normpath(os.path.join(root, rel.replace("/", os.sep)))
        if target != root and not target.startswith(root + os.sep):
            return False
        if not os.path.isfile(target):
            return False
        ctype = STATIC_TYPES.get(os.path.splitext(target)[1].lower(), "application/octet-stream")
        with open(target, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)
        return True

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"JSON invalido: {exc}") from exc

    def _json(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


# ---------------------------------------------------------------- main

def _load_dotenv(path):
    """Carrega KEY=VALUE de um .env local (sem sobrescrever o ambiente)."""
    if not os.path.isfile(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key:
                os.environ.setdefault(key, value)


def main(argv=None):
    global STORE, TOKEN
    parser = argparse.ArgumentParser(description="API do agente autonomo")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--data-dir", default=os.path.join(API_DIR, "data"))
    parser.add_argument("--token", default=os.environ.get("AGENT_API_TOKEN"))
    parser.add_argument("--base-url", default=None, help="override de AGENT_BASE_URL")
    parser.add_argument("--api-key", default=None, help="override de AGENT_API_KEY")
    parser.add_argument("--model", default=None, help="override de AGENT_MODEL")
    args = parser.parse_args(argv)
    _load_dotenv(os.path.join(API_DIR, ".env"))
    if args.base_url:
        os.environ["AGENT_BASE_URL"] = args.base_url
    if args.api_key:
        os.environ["AGENT_API_KEY"] = args.api_key
    if args.model:
        os.environ["AGENT_MODEL"] = args.model
    STORE = RunStore(args.data_dir)
    TOKEN = args.token
    orphans = STORE.reconcile()
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    httpd.daemon_threads = True
    print(
        f"dark moon em http://{args.host}:{args.port} | dados: {STORE.root} | "
        f"auth: {'on' if TOKEN else 'off'}",
        flush=True,
    )
    if orphans:
        print(f"runs orfaos marcados como failed: {', '.join(orphans)}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
