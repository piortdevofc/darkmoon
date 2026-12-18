"""Auto-melhoria com snapshot, gate de testes e rollback.

O agente edita o proprio codigo-fonte; ao final a suite roda de novo.
Se quebrar, o snapshot e restaurado automaticamente.
"""

import os
import shutil
import subprocess
import sys
import time

SOURCE_FILES = ("server.py", "agent.py", "provider.py", "tools.py", "prompts.py", "store.py")
TESTS_DIR = "tests"


def snapshot(api_dir, backup_root):
    """Copia fontes + testes para um diretorio datado. Retorna o caminho do snapshot."""
    dest = os.path.join(backup_root, time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(dest, exist_ok=True)
    for name in SOURCE_FILES:
        src = os.path.join(api_dir, name)
        if os.path.isfile(src):
            shutil.copy2(src, dest)
    tests = os.path.join(api_dir, TESTS_DIR)
    if os.path.isdir(tests):
        shutil.copytree(tests, os.path.join(dest, TESTS_DIR), dirs_exist_ok=True)
    return dest


def restore(api_dir, backup_dir):
    """Restaura o projeto exatamente como no snapshot (tests removido e recopiado)."""
    tests = os.path.join(api_dir, TESTS_DIR)
    if os.path.isdir(tests):
        shutil.rmtree(tests, ignore_errors=True)
    for name in os.listdir(backup_dir):
        src = os.path.join(backup_dir, name)
        dst = os.path.join(api_dir, name)
        if os.path.isdir(src):
            shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dst)


def run_tests(api_dir, timeout=600):
    """Roda a suite do projeto. Retorna (ok, output)."""
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", TESTS_DIR],
            cwd=api_dir,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return False, f"TIMEOUT apos {timeout}s rodando a suite"
    out = (proc.stdout + proc.stderr).decode("utf-8", "replace")
    return proc.returncode == 0, out
