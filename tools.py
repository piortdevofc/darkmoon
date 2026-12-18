"""Execucao das tools do agente dentro do diretorio de trabalho do run."""

import json
import os
import subprocess
import urllib.error
import urllib.request

MAX_OUTPUT = 30000

TOOL_SCHEMAS = {
    "shell": {
        "description": "Executa um comando no shell do sistema (PowerShell no Windows, sh no resto) dentro do diretorio do run.",
        "input": {"command": "string (obrigatorio)", "timeout": "number em segundos (opcional, max 600)"},
    },
    "read": {
        "description": "Le um arquivo de texto, com offset/limit por linha.",
        "input": {"path": "string (obrigatorio)", "offset": "int (opcional)", "limit": "int (opcional)"},
    },
    "write": {
        "description": "Cria ou sobrescreve um arquivo (cria diretorios pai).",
        "input": {"path": "string (obrigatorio)", "content": "string (obrigatorio)"},
    },
    "patch": {
        "description": "Substitui um trecho exato dentro de um arquivo existente.",
        "input": {
            "path": "string (obrigatorio)",
            "find": "string exata a localizar",
            "replace": "string nova",
            "replace_all": "bool (opcional)",
        },
    },
    "list": {
        "description": "Lista entradas de um diretorio.",
        "input": {"path": "string (opcional, default '.')"},
    },
    "fetch": {
        "description": "Faz uma requisicao HTTP(S) e devolve status + conteudo (pesquisa na web publica, docs, CVEs).",
        "input": {
            "url": "string http(s) (obrigatorio)",
            "method": "string (opcional, default GET/POST)",
            "headers": "object (opcional)",
            "body": "string ou object (opcional)",
            "max_chars": "int (opcional, default 20000)",
            "timeout": "number segundos (opcional)",
        },
    },
    "finish": {
        "description": "Encerra o run declarando o resultado.",
        "input": {"summary": "string", "ok": "bool (opcional, default true)"},
    },
}


def _resolve(cwd, path):
    path = os.path.expanduser(path or "")
    return path if os.path.isabs(path) else os.path.join(cwd, path)


def _clip(text, limit=MAX_OUTPUT):
    text = text or ""
    if len(text) <= limit:
        return text
    head = text[: limit * 6 // 10]
    tail = text[-(limit * 4 // 10):]
    return f"{head}\n... [{len(text) - limit} chars omitidos] ...\n{tail}"


def _decode(raw):
    return (raw or b"").decode("utf-8", "replace")


def tool_shell(cwd, inp):
    command = (inp.get("command") or "").strip()
    if not command:
        raise ValueError("input.command obrigatorio")
    timeout = min(float(inp.get("timeout") or 120), 600)
    if os.name == "nt":
        argv = ["powershell", "-NoProfile", "-NonInteractive", "-Command", command]
    else:
        argv = ["/bin/sh", "-c", command]
    try:
        proc = subprocess.run(argv, cwd=cwd, capture_output=True, timeout=timeout)
        code = proc.returncode
        out = _decode(proc.stdout)
        err = _decode(proc.stderr)
    except subprocess.TimeoutExpired as exc:
        out = _decode(exc.stdout)
        err = _decode(exc.stderr)
        return False, _clip(f"TIMEOUT apos {timeout}s\nstdout:\n{out}\nstderr:\n{err}")
    ok = code == 0
    return ok, _clip(f"exit_code={code}\nstdout:\n{out}\nstderr:\n{err}")


def tool_read(cwd, inp):
    path = _resolve(cwd, inp.get("path"))
    if not path or not os.path.isfile(path):
        return False, f"arquivo nao encontrado: {path}"
    offset = max(int(inp.get("offset") or 0), 0)
    limit = max(int(inp.get("limit") or 400), 1)
    lines = []
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f):
            if i < offset:
                continue
            if len(lines) >= limit:
                break
            lines.append(f"{i + 1}: {line.rstrip()}")
    return True, _clip("\n".join(lines) or "(vazio)")


def tool_write(cwd, inp):
    path = _resolve(cwd, inp.get("path"))
    content = inp.get("content")
    if not path or not isinstance(content, str):
        raise ValueError("input.path e input.content (string) obrigatorios")
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(content)
    return True, f"escrito {len(content)} chars em {path}"


def tool_patch(cwd, inp):
    path = _resolve(cwd, inp.get("path"))
    find = inp.get("find")
    replace = inp.get("replace") or ""
    if not path or not find:
        raise ValueError("input.path e input.find obrigatorios")
    if not os.path.isfile(path):
        return False, f"arquivo nao encontrado: {path}"
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    count = text.count(find)
    if count == 0:
        return False, "trecho nao encontrado; releia o arquivo e ajuste o 'find'"
    if count > 1 and not inp.get("replace_all"):
        return False, f"trecho ocorre {count}x; refine o 'find' ou use replace_all=true"
    new = text.replace(find, replace) if inp.get("replace_all") else text.replace(find, replace, 1)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    return True, f"patch aplicado ({count} ocorrencia(s)) em {path}"


def tool_list(cwd, inp):
    path = _resolve(cwd, inp.get("path") or ".")
    if not os.path.isdir(path):
        return False, f"diretorio nao encontrado: {path}"
    entries = []
    with os.scandir(path) as it:
        for e in sorted(it, key=lambda x: x.name.lower()):
            if e.is_dir():
                entries.append(f"dir  {'':>10} {e.name}")
            else:
                entries.append(f"file {e.stat().st_size:>10} {e.name}")
    return True, _clip("\n".join(entries) or "(vazio)")


def tool_fetch(cwd, inp):
    url = (inp.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return False, "input.url deve comecar com http:// ou https://"
    headers = {"User-Agent": "dark-moon/1.0 (+local)"}
    headers.update(inp.get("headers") or {})
    data = None
    body = inp.get("body")
    if body is not None:
        data = body.encode("utf-8") if isinstance(body, str) else json.dumps(body).encode("utf-8")
    method = (inp.get("method") or ("POST" if data else "GET")).upper()
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=min(float(inp.get("timeout") or 30), 120)) as resp:
            raw = resp.read()
            status = resp.status
            content_type = resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        status = exc.code
        content_type = exc.headers.get("Content-Type", "")
    except Exception as exc:  # noqa: BLE001 - rede/DNS/TLS viram observacao
        return False, f"{type(exc).__name__}: {exc}"
    text = raw.decode("utf-8", "replace")
    max_chars = int(inp.get("max_chars") or 20000)
    ok = 200 <= status < 400
    return ok, _clip(f"status={status} content_type={content_type}\n{text}", max_chars)


TOOLS = {
    "shell": tool_shell,
    "read": tool_read,
    "write": tool_write,
    "patch": tool_patch,
    "list": tool_list,
    "fetch": tool_fetch,
}


def execute_tool(name, tool_input, cwd, timeout=None):
    """Executa uma tool e devolve (ok, output). Nunca levanta excecao."""
    fn = TOOLS.get(name)
    if fn is None:
        return False, f"tool desconhecida: {name}"
    tool_input = dict(tool_input or {})
    if timeout and name == "shell" and "timeout" not in tool_input:
        tool_input["timeout"] = timeout
    try:
        return fn(cwd, tool_input)
    except Exception as exc:  # noqa: BLE001 - erro de tool vira observacao
        return False, f"{type(exc).__name__}: {exc}"
