"""Provedor OpenAI-compatible falso para testar o loop LLM offline.

Uso: python tests/mock_provider.py <porta>
Responde /v1/chat/completions com uma sequencia roteirizada de tool calls.
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCRIPT = [
    {"tool": "shell", "input": {"command": "echo passo1"}},
    {"tool": "write", "input": {"path": "llm_proof.txt", "content": "feito pelo loop llm"}},
    {"tool": "finish", "input": {"summary": "objetivo atingido"}},
]


class Handler(BaseHTTPRequestHandler):
    counter = 0

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        idx = min(Handler.counter, len(SCRIPT) - 1)
        Handler.counter += 1
        content = "```json\n" + json.dumps(SCRIPT[idx]) + "\n```"
        body = json.dumps(
            {"choices": [{"message": {"role": "assistant", "content": content}}]}
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9001
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
