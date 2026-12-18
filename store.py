"""Persistencia em disco: <data>/runs/<id>/run.json + events.jsonl."""

import json
import os
import shutil
import threading
import time
import uuid

MAX_STEPS_LOG = 500


class RunStore:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        os.makedirs(self.root, exist_ok=True)
        self._lock = threading.RLock()
        self._idem = {}
        self._reindex_idempotency()

    def run_dir(self, run_id):
        return os.path.join(self.root, run_id)

    def events_path(self, run_id):
        return os.path.join(self.run_dir(run_id), "events.jsonl")

    def _run_path(self, run_id):
        return os.path.join(self.run_dir(run_id), "run.json")

    def _safe_id(self, run_id):
        return bool(run_id) and "/" not in run_id and "\\" not in run_id and ".." not in run_id

    def _write(self, run_id, run):
        path = self._run_path(run_id)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(run, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    def create(self, data):
        run_id = "run_" + uuid.uuid4().hex[:12]
        now = time.time()
        run = {
            "id": run_id,
            "status": "queued",
            "created_at": now,
            "updated_at": now,
            "cancel_requested": False,
            "steps_log": [],
            "result": None,
            "error": None,
        }
        run.update(data)
        with self._lock:
            os.makedirs(self.run_dir(run_id), exist_ok=True)
            self._write(run_id, run)
        return run

    def create_idempotent(self, data, key):
        """Cria o run uma unica vez por Idempotency-Key; replay devolve (run, False)."""
        with self._lock:
            if key:
                existing = self._idem.get(key)
                if existing:
                    run = self.get(existing)
                    if run is not None:
                        return run, False
            run = self.create(dict(data, idempotency_key=key) if key else data)
            if key:
                self._idem[key] = run["id"]
            return run, True

    def _reindex_idempotency(self):
        """Reconstroi o indice key -> run_id a partir do disco (sobrevive a restart)."""
        with self._lock:
            if not os.path.isdir(self.root):
                return
            for name in os.listdir(self.root):
                run = self.get(name)
                key = (run or {}).get("idempotency_key")
                if key and key not in self._idem:
                    self._idem[key] = name

    def reconcile(self, reason="interrompido por reinicio do servidor"):
        """Marca runs ativos de um processo anterior como failed (fila e em memoria)."""
        fixed = []
        with self._lock:
            if not os.path.isdir(self.root):
                return fixed
            for name in os.listdir(self.root):
                run = self.get(name)
                if run and run.get("status") in ("queued", "running"):
                    run.update(status="failed", error=reason, updated_at=time.time())
                    self._write(name, run)
                    self.append_event(name, {"type": "status", "status": "failed", "error": reason})
                    fixed.append(name)
        return fixed

    def get(self, run_id):
        if not self._safe_id(run_id):
            return None
        path = self._run_path(run_id)
        with self._lock:
            if not os.path.exists(path):
                return None
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)

    def update(self, run_id, **fields):
        with self._lock:
            run = self.get(run_id)
            if run is None:
                return None
            run.update(fields)
            run["updated_at"] = time.time()
            self._write(run_id, run)
            return run

    def add_step(self, run_id, record):
        with self._lock:
            run = self.get(run_id)
            if run is None:
                return
            log = run.setdefault("steps_log", [])
            log.append(record)
            if len(log) > MAX_STEPS_LOG:
                del log[: len(log) - MAX_STEPS_LOG]
            run["updated_at"] = time.time()
            self._write(run_id, run)

    def append_event(self, run_id, event):
        event = {"ts": time.time(), **event}
        with self._lock:
            if not os.path.isdir(self.run_dir(run_id)):
                return
            with open(self.events_path(run_id), "a", encoding="utf-8") as f:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())

    def list_runs(self, limit=50):
        out = []
        with self._lock:
            if not os.path.isdir(self.root):
                return out
            for name in os.listdir(self.root):
                run = self.get(name)
                if run:
                    out.append(run)
        out.sort(key=lambda r: r.get("created_at") or 0, reverse=True)
        return out[:limit]

    def delete(self, run_id):
        if not self._safe_id(run_id):
            return False
        with self._lock:
            path = self.run_dir(run_id)
            if os.path.isdir(path):
                shutil.rmtree(path, ignore_errors=True)
                for key, value in list(self._idem.items()):
                    if value == run_id:
                        del self._idem[key]
                return True
        return False
