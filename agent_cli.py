"""CLI cliente da Dark Moon API (stdlib) para qualquer modelo/skill do IDE usar.

Exemplos:
  python agent_cli.py health
  python agent_cli.py run --goal "corrija o bug" --cwd D:\\projeto --wait
  python agent_cli.py run --steps steps.json --wait
  python agent_cli.py status run_abc123
  python agent_cli.py watch run_abc123
  python agent_cli.py cancel run_abc123
  python agent_cli.py list

O servidor precisa estar no ar (python server.py --port 8787).
Base URL: --base ou AGENT_API_URL (default http://127.0.0.1:8787).
Token: --token ou AGENT_API_TOKEN (se a API exigir).
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request


def api(base, method, path, body=None, token=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(base.rstrip("/") + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"error": raw}
    except urllib.error.URLError as exc:
        sys.exit(f"API indisponivel em {base}: {exc.reason}. Suba o servidor: python server.py --port 8787")


def cmd_health(args):
    print(json.dumps(api(args.base, "GET", "/health", token=args.token)[1]))


def cmd_tools(args):
    print(json.dumps(api(args.base, "GET", "/v1/tools", token=args.token)[1], indent=1, ensure_ascii=False))


def _load_steps(value):
    if os.path.isfile(value):
        with open(value, encoding="utf-8-sig") as f:
            return json.load(f)
    return json.loads(value)


def cmd_run(args):
    body = {"cwd": args.cwd} if args.cwd else {}
    if args.goal:
        body["goal"] = args.goal
    if args.steps:
        body["steps"] = _load_steps(args.steps)
    if not body.get("goal") and not body.get("steps"):
        sys.exit("informe --goal ou --steps")
    for field in ("max_steps", "retries", "timeout"):
        value = getattr(args, field)
        if value is not None:
            body[field] = value
    code, run = api(args.base, "POST", "/v1/runs", body, token=args.token)
    if code != 202:
        print(json.dumps(run, ensure_ascii=False))
        sys.exit(1)
    print(f"run criado: {run['id']} ({run.get('mode')})")
    if args.wait:
        sys.exit(cmd_watch(args, run["id"]))


def cmd_status(args):
    code, run = api(args.base, "GET", f"/v1/runs/{args.id}", token=args.token)
    if code != 200:
        print(json.dumps(run, ensure_ascii=False))
        sys.exit(1)
    _print_run(run)
    sys.exit(0 if run.get("status") == "succeeded" else 1)


def _print_run(run):
    print(f"id: {run.get('id')} | status: {run.get('status')} | mode: {run.get('mode')}")
    if run.get("result"):
        print(f"resultado: {run['result']}")
    if run.get("error"):
        print(f"erro: {run['error']}")
    for step in run.get("steps_log") or []:
        flag = "ok " if step.get("ok") else "ERR"
        out = (step.get("output") or "").strip().splitlines()
        preview = out[0][:140] if out else ""
        print(f"  [{flag}] #{step.get('n')} {step.get('tool')} :: {preview}")


def cmd_watch(args, run_id=None):
    run_id = run_id or args.id
    interval = getattr(args, "interval", 0.5)
    last = None
    while True:
        code, run = api(args.base, "GET", f"/v1/runs/{run_id}", token=args.token)
        if code != 200:
            print(json.dumps(run, ensure_ascii=False))
            return 1
        steps = len(run.get("steps_log") or [])
        if steps != last:
            _print_run(run)
            last = steps
        if run.get("status") in ("succeeded", "failed", "cancelled"):
            print(f"final: {run.get('status')}")
            return 0 if run.get("status") == "succeeded" else 1
        time.sleep(interval)


def cmd_cancel(args):
    print(json.dumps(api(args.base, "POST", f"/v1/runs/{args.id}/cancel", {}, token=args.token)[1]))


def cmd_list(args):
    runs = api(args.base, "GET", "/v1/runs", token=args.token)[1].get("runs", [])
    for run in runs:
        print(f"{run.get('id')}  {run.get('status'):<10} {run.get('mode'):<13} {(run.get('goal') or '')[:80]}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="CLI da Dark Moon")
    parser.add_argument("--base", default=os.environ.get("AGENT_API_URL", "http://127.0.0.1:8787"))
    parser.add_argument("--token", default=os.environ.get("AGENT_API_TOKEN"))
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("health").set_defaults(fn=cmd_health)
    sub.add_parser("tools").set_defaults(fn=cmd_tools)

    run = sub.add_parser("run")
    run.add_argument("--goal")
    run.add_argument("--steps", help="arquivo JSON ou JSON inline da lista de passos")
    run.add_argument("--cwd")
    run.add_argument("--max-steps", dest="max_steps", type=int)
    run.add_argument("--retries", type=int)
    run.add_argument("--timeout", type=float)
    run.add_argument("--wait", action="store_true")
    run.set_defaults(fn=cmd_run)

    status = sub.add_parser("status")
    status.add_argument("id")
    status.set_defaults(fn=cmd_status)

    watch = sub.add_parser("watch")
    watch.add_argument("id")
    watch.add_argument("--interval", type=float, default=0.5)
    watch.set_defaults(fn=cmd_watch)

    cancel = sub.add_parser("cancel")
    cancel.add_argument("id")
    cancel.set_defaults(fn=cmd_cancel)

    sub.add_parser("list").set_defaults(fn=cmd_list)

    args = parser.parse_args(argv)
    if args.command == "watch":
        sys.exit(cmd_watch(args))
    args.fn(args)


if __name__ == "__main__":
    main()
