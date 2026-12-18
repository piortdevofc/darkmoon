"""Loop autonomo: chama o modelo, executa a tool, observa e insiste ate concluir."""

import json
import re
import time

from prompts import FORMAT_REMINDER, SYSTEM_PROMPT
from provider import chat_completion
from self_improve import restore, run_tests, snapshot
from tools import execute_tool

MAX_OBS = 12000
MAX_HISTORY = 60


def clip(text, limit=MAX_OBS):
    text = text or ""
    if len(text) <= limit:
        return text
    head = text[: limit * 6 // 10]
    tail = text[-(limit * 4 // 10):]
    return f"{head}\n... [{len(text) - limit} chars omitidos] ...\n{tail}"


def parse_tool_call(text):
    """Extrai {"tool": ..., "input": ...} de um texto, preferindo blocos ```json."""
    for candidate in _candidates(text):
        obj = _first_json_object(candidate)
        if isinstance(obj, dict) and isinstance(obj.get("tool"), str):
            return {"tool": obj["tool"], "input": obj.get("input") or {}}
    return None


def _candidates(text):
    for m in re.finditer(r"```(?:json)?\s*(.*?)```", text or "", re.S):
        yield m.group(1)
    yield text or ""


def _first_json_object(s):
    for i, ch in enumerate(s):
        if ch != "{":
            continue
        depth = 0
        in_str = False
        esc = False
        for j in range(i, len(s)):
            c = s[j]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
            else:
                if c == '"':
                    in_str = True
                elif c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(s[i:j + 1])
                        except json.JSONDecodeError:
                            break
    return None


def execute_run(run_id, store, config):
    """Ponto de entrada executado em background pelo servidor."""
    try:
        run = store.get(run_id)
        if run is None:
            return
        store.update(run_id, status="running")
        store.append_event(run_id, {"type": "status", "status": "running"})
        if run.get("steps"):
            _run_script(run, store)
        else:
            _run_llm(run, store, config or {})
    except Exception as exc:  # noqa: BLE001 - falha do run vira estado
        message = f"{type(exc).__name__}: {exc}"
        store.append_event(run_id, {"type": "error", "error": message})
        store.update(run_id, status="failed", error=message)


def execute_self_improve(run_id, store, config, api_dir, backup_root):
    """Roda o loop LLM sobre o proprio fonte e valida com a suite; rollback se quebrar."""
    try:
        run = store.get(run_id)
        if run is None:
            return
        store.update(run_id, status="running")
        store.append_event(run_id, {"type": "status", "status": "running"})
        backup = snapshot(api_dir, backup_root)
        store.append_event(run_id, {"type": "self_improve", "phase": "snapshot", "backup": backup})
        _run_llm(run, store, config or {})
        cur = store.get(run_id) or {}
        if cur.get("status") != "succeeded":
            restore(api_dir, backup)
            store.append_event(run_id, {"type": "self_improve", "phase": "rollback", "reason": cur.get("status")})
            return
        ok, out = run_tests(api_dir)
        store.append_event(run_id, {"type": "self_check", "ok": ok, "output": clip(out, 4000)})
        if not ok:
            restore(api_dir, backup)
            _finish(
                store,
                run_id,
                "failed",
                error="suite de testes quebrou apos a auto-melhoria; codigo revertido para o snapshot",
            )
        else:
            store.update(run_id, self_check="ok")
    except Exception as exc:  # noqa: BLE001 - falha do run vira estado
        message = f"{type(exc).__name__}: {exc}"
        store.append_event(run_id, {"type": "error", "error": message})
        store.update(run_id, status="failed", error=message)


def _cancelled(store, run_id):
    return bool((store.get(run_id) or {}).get("cancel_requested"))


def _finish(store, run_id, status, result=None, error=None):
    store.update(run_id, status=status, result=result, error=error)
    store.append_event(run_id, {"type": "status", "status": status, "result": result, "error": error})


def _record_step(store, run_id, n, tool, tool_input, ok, output):
    store.add_step(run_id, {
        "n": n,
        "tool": tool,
        "input": tool_input,
        "ok": ok,
        "output": clip(output or "", 1600),
    })
    store.append_event(run_id, {"type": "step", "n": n, "tool": tool, "ok": ok, "output": clip(output or "", 600)})


def _run_script(run, store):
    """Modo deterministico: executa 'steps' na ordem, com retries por passo."""
    run_id = run["id"]
    cwd = run["cwd"]
    default_retries = int(run.get("retries") or 0)
    timeout = run.get("timeout")
    all_ok = True
    n = 0
    summary = None
    for step in run["steps"]:
        if _cancelled(store, run_id):
            _finish(store, run_id, "cancelled")
            return
        tool = step.get("tool") or "shell"
        tool_input = step.get("input") or {}
        if tool == "finish":
            summary = tool_input.get("summary") or "concluido"
            break
        retries = int(step.get("retries", default_retries))
        ok = False
        for attempt in range(retries + 1):
            n += 1
            ok, out = execute_tool(tool, tool_input, cwd, timeout=timeout)
            _record_step(store, run_id, n, tool, tool_input, ok, out)
            if ok:
                break
            if attempt < retries:
                store.append_event(run_id, {"type": "retry", "step": n, "attempt": attempt + 1})
                time.sleep(min(2 ** attempt, 5))
        if not ok:
            all_ok = False
    if _cancelled(store, run_id):
        _finish(store, run_id, "cancelled")
    elif all_ok:
        _finish(store, run_id, "succeeded", result=summary or "todos os passos concluiram com sucesso")
    else:
        _finish(store, run_id, "failed", error="um ou mais passos falharam apos as tentativas")


def _call_model(messages, provider, store, run_id, retries):
    last = None
    for attempt in range(retries + 1):
        try:
            return chat_completion(messages, provider)
        except Exception as exc:  # noqa: BLE001 - provedor pode oscilar
            last = exc
            store.append_event(run_id, {"type": "retry", "attempt": attempt + 1, "error": str(exc)[:500]})
            if attempt < retries:
                time.sleep(min(2 ** attempt, 8))
    raise last


def _run_llm(run, store, config):
    run_id = run["id"]
    cwd = run["cwd"]
    provider = config.get("provider")
    if not provider:
        _finish(store, run_id, "failed", error="nenhum provedor configurado")
        return
    max_steps = int(run.get("max_steps") or 40)
    retries = int(run.get("retries") or 3)
    timeout = run.get("timeout")
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"OBJETIVO: {run.get('goal') or '(sem texto)'}\n"
                f"DIRETORIO DE TRABALHO: {cwd}\n"
                f"PLATAFORMA: {run.get('platform') or ''}"
            ),
        },
    ]
    for n in range(1, max_steps + 1):
        if _cancelled(store, run_id):
            _finish(store, run_id, "cancelled")
            return
        content = _call_model(messages, provider, store, run_id, retries)
        store.append_event(run_id, {"type": "assistant", "n": n, "content": clip(content, 3000)})
        call = parse_tool_call(content)
        if call is None:
            messages.append({"role": "assistant", "content": content})
            messages.append({"role": "user", "content": FORMAT_REMINDER})
            continue
        tool = call["tool"]
        tool_input = call["input"]
        if tool == "finish":
            ok = tool_input.get("ok", True)
            summary = tool_input.get("summary") or "concluido"
            if ok:
                _finish(store, run_id, "succeeded", result=summary)
            else:
                _finish(store, run_id, "failed", error=summary)
            return
        ok, out = execute_tool(tool, tool_input, cwd, timeout=timeout)
        _record_step(store, run_id, n, tool, tool_input, ok, out)
        messages.append({"role": "assistant", "content": content})
        messages.append({
            "role": "user",
            "content": f"OBSERVACAO passo {n} | tool={tool} | ok={ok}\n{clip(out)}",
        })
        if len(messages) > MAX_HISTORY:
            messages[:] = messages[:2] + messages[-(MAX_HISTORY - 2):]
    _finish(store, run_id, "failed", error=f"limite de {max_steps} passos atingido sem finish")
