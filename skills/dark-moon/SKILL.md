---
name: dark-moon
description: Dirigir a Dark Moon API local (agente autonomo com shell, read/write/patch e retries ate conseguir) a partir de qualquer modelo do IDE. Use para tarefas longas, execucao com validacao real, rodar passos deterministicos sem gastar modelo, ou auto-melhoria com snapshot e rollback.
---

# Dark Moon

API HTTP local que executa um loop autonomo: age, observa o resultado real e insiste ate concluir (ou ate `max_steps`). Nao exige modelo proprio: no modo script roda sozinha; no modo LLM usa o provedor configurado (`AGENT_BASE_URL`/`AGENT_MODEL`) ou nenhum.

- Projeto: `D:\projetos piort\api`
- Servidor: `python server.py --port 8787` (escuta em 127.0.0.1)
- CLI: `python "D:\projetos piort\api\agent_cli.py" ...`

## Quando usar
- Executar tarefa longa em segundo plano e acompanhar por id.
- Rodar passos deterministicos com retries, sem gastar modelo.
- Auto-melhorar um projeto com snapshot + suite de testes + rollback automatico.

## Passo 1 - garantir o servidor no ar

```
python "D:\projetos piort\api\agent_cli.py" health
```

Se falhar, subir em background (ou abrir um terminal e rodar `python server.py --port 8787`):

```
Start-Process python -ArgumentList '"D:\projetos piort\api\server.py"','--port','8787' -WindowStyle Hidden
```

## Passo 2 - disparar runs

Modo script (zero modelo), com `steps.json`:

```json
[{"tool": "shell", "input": {"command": "npm test"}},
 {"tool": "read",  "input": {"path": "relatorio.txt"}}]
```

```
python "D:\projetos piort\api\agent_cli.py" run --cwd "D:\projeto" --steps "D:\projeto\steps.json" --wait
```

Modo LLM (usa o provedor configurado no ambiente/.env):

```
python "D:\projetos piort\api\agent_cli.py" run --goal "implemente X e rode os testes" --cwd "D:\projeto" --max-steps 40 --wait
```

Acompanhar / cancelar / listar:

```
python "D:\projetos piort\api\agent_cli.py" status <id>
python "D:\projetos piort\api\agent_cli.py" watch <id>
python "D:\projetos piort\api\agent_cli.py" cancel <id>
python "D:\projetos piort\api\agent_cli.py" list
```

Auto-melhoria (a API edita o proprio codigo; se a suite quebrar, volta o snapshot) - requer provedor:

```powershell
curl.exe -s -X POST http://127.0.0.1:8787/v1/self-improve -H "Content-Type: application/json" -d '{"goal":"foque em robustez","max_steps":30}'
```

## Regras
- Tools do run: `shell`, `read`, `write`, `patch`, `list`, `fetch`, `finish`.
- Exit code da CLI: 0 = succeeded; 1 = failed/cancelado.
- Sempre ler o `steps_log` do run; nunca inventar saida.
- `max_steps` limita o loop LLM; no modo script cada passo tem `retries`.
