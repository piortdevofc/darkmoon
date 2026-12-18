# Dark Moon

> ⚠️ **Aviso de responsabilidade e uso**
> Este software é fornecido **"como está"**, sem garantias de qualquer natureza, expressas ou implícitas, incluindo, sem limitação, garantias de comercialização, adequação a um propósito específico e não violação. Ele executa comandos reais na máquina (shell, leitura/escrita de arquivos, requisições HTTP) com as permissões do processo do servidor. **O autor não se responsabiliza pelos atos cometidos com ela**, nem por perdas, danos diretos ou indiretos, interrupção de serviço, vazamento de dados ou consequências legais decorrentes do uso, do mau uso ou da impossibilidade de uso. Cabe exclusivamente ao operador garantir autorização sobre as máquinas e sistemas em que a ferramenta roda e sobre os alvos de qualquer comando executado por ela. Você é o único responsável pelo que executar.

**Agente autônomo local via HTTP** que lê, age, programa e insiste até conseguir: cada ação é executada de verdade e o resultado real volta para o loop, que corrige a rota e tenta de novo quando algo falha.

`Python 3.9+` · `zero dependências` · `Windows / Linux / macOS` · `API HTTP + SSE`

Repo: [github.com/piortdevofc/Dark-Moon](https://github.com/piortdevofc/Dark-Moon) · Guia do Kore: [`docs/kore.html`](docs/kore.html) ou [`GUIA-KORE.md`](GUIA-KORE.md)

---

## Recursos

- **Loop autônomo (modo LLM opcional)** — o modelo decide a próxima ação, a API executa a tool real, devolve a observação e continua até concluir ou atingir `max_steps`. Erro não encerra o run: vira observação e o modelo tenta outra abordagem.
- **Modo script determinístico** — executa uma lista de passos com retries por passo, **sem precisar de nenhum modelo**.
- **Tools reais** no diretório de trabalho do run: `shell`, `read`, `write`, `patch`, `list`, `fetch`.
- **Runs persistentes** em disco, com histórico de passos e stream de eventos por SSE.
- **Auto-melhoria** do próprio código-fonte com snapshot, gate de testes e rollback automático.
- **Skill + plugin** para ser dirigida pelos modelos do IDE (OpenCode).
- **Auth bearer opcional** e escuta em `127.0.0.1` por padrão.

## Começando

Nenhuma dependência para instalar.

```powershell
python server.py --port 8787
```

Saída: `dark moon em http://127.0.0.1:8787 | dados: <projeto>\data | auth: off`

Rodar os testes:

```powershell
python -m unittest discover -s tests -v
```

## Uso rápido

### Modo script (sem modelo)

```powershell
curl.exe -s -X POST http://127.0.0.1:8787/v1/runs -H "Content-Type: application/json" -d '{
  "goal": "criar arquivo e validar",
  "cwd": "D:\\meu-projeto",
  "retries": 2,
  "steps": [
    {"tool": "write", "input": {"path": "tmp\\hello.txt", "content": "oi"}},
    {"tool": "shell", "input": {"command": "python -c \"print(open('tmp/hello.txt').read())\""}},
    {"tool": "read",  "input": {"path": "tmp\\hello.txt"}}
  ]
}'
```

Cada passo é tentado de novo `retries` vezes se falhar. `{"tool":"finish","input":{"summary":"..."}}` encerra antes.

### Modo LLM (agente autônomo)

```powershell
$env:AGENT_BASE_URL = "https://api.openai.com/v1"   # ou Ollama, OpenRouter, LM Studio, vLLM...
$env:AGENT_API_KEY  = "sk-..."                      # opcional em servidores locais
$env:AGENT_MODEL    = "gpt-4o-mini"
```

```powershell
curl.exe -s -X POST http://127.0.0.1:8787/v1/runs -H "Content-Type: application/json" -d '{
  "goal": "crie um script que baixa a home de example.com, rode e valide o HTML",
  "cwd": "D:\\meu-projeto",
  "max_steps": 40,
  "retries": 3
}'
```

### CLI cliente

```powershell
python agent_cli.py health
python agent_cli.py run --cwd "D:\meu-projeto" --steps steps.json --wait
python agent_cli.py run --goal "implemente X e rode os testes" --cwd "D:\meu-projeto" --wait
python agent_cli.py status <id>
python agent_cli.py watch <id>
python agent_cli.py cancel <id>
python agent_cli.py list
```

Exit code: `0` = succeeded; `1` = failed/cancelado.

## Endpoints

| Método | Rota | Descrição |
|---|---|---|
| GET | `/health` | liveness |
| GET | `/v1/tools` | schemas das tools |
| POST | `/v1/self-improve` | auto-melhoria do próprio código (com rollback) |
| POST | `/v1/runs` | cria e dispara um run |
| GET | `/v1/runs` | lista runs |
| GET | `/v1/runs/{id}` | estado completo do run |
| GET | `/v1/runs/{id}/events` | stream SSE de eventos |
| POST | `/v1/runs/{id}/cancel` | pede cancelamento |
| DELETE | `/v1/runs/{id}` | cancela e apaga |

Campos do `POST /v1/runs`: `goal`, `steps`, `cwd`, `max_steps` (default 40), `retries`, `timeout` (segundos por comando) e `provider` (`{base_url, api_key, model, temperature}`).

Eventos SSE: `status`, `assistant`, `step`, `retry`, `error`, `end`.

## Skill e plugin do IDE

O projeto se integra ao OpenCode de duas formas:

- **Skill** `dark-moon` em `~/.config/opencode/skills/dark-moon/SKILL.md` (cópia em `skills/dark-moon/`): ensina qualquer modelo do IDE a dirigir a API pelo `agent_cli.py`.
- **Plugin** `dark-moon` em `~/.config/opencode/plugins/dark-moon/index.js` (cópia em `plugin/dark-moon/`): registra as tools `dark_moon_run`, `dark_moon_status`, `dark_moon_cancel` e `dark_moon_list` no IDE.

Nenhum modelo é exigido para a API funcionar: o modo script roda sozinho. O modo LLM é opcional e usa o provedor configurado.

## Auto-melhoria

`POST /v1/self-improve` coloca o agente para trabalhar sobre o próprio código-fonte:

1. snapshot de `*.py` + `tests/` antes de qualquer coisa;
2. o agente lê, pesquisa na web pública quando útil (docs oficiais, OWASP, CVEs, GitHub) e implementa **uma** melhoria;
3. a suíte roda ao final;
4. se quebrar (ou o run falhar/cancelar), o snapshot é restaurado automaticamente.

```powershell
curl.exe -s -X POST http://127.0.0.1:8787/v1/self-improve -H "Content-Type: application/json" -d '{"goal":"foque em robustez do parser","max_steps":30}'
```

Requer provedor LLM configurado. Backups em `data/backups/<run-id>/`.

## Configuração

| Variável | Uso |
|---|---|
| `AGENT_BASE_URL` | endpoint OpenAI-compatible do provedor |
| `AGENT_API_KEY` | chave do provedor (ou `OPENAI_API_KEY`) |
| `AGENT_MODEL` | modelo usado no modo LLM |
| `AGENT_TEMPERATURE` | temperatura (default 0.2) |
| `AGENT_API_TOKEN` | exige `Authorization: Bearer` na API |
| `AGENT_API_URL` | base URL usada pelo CLI e pelo plugin (default `http://127.0.0.1:8787`) |

`server.py` carrega um `.env` local se existir (veja `.env.example`).

## Site

Página do projeto em `docs/` (HTML/CSS/JS estático, zero dependências), pronta para GitHub Pages:

```powershell
python -m http.server 8899 --directory docs
# abra http://127.0.0.1:8899
```

## Estrutura

```
server.py        HTTP + rotas + SSE
agent.py         loop autônomo (LLM e script), parser do protocolo de tool call
provider.py      cliente OpenAI-compatible (urllib) + resolução de config
tools.py         shell/read/write/patch/list/fetch + schemas
prompts.py       system prompt do agente e objetivo de auto-melhoria
store.py         persistência em disco por run
self_improve.py  snapshot, restore e gate de testes
agent_cli.py     CLI cliente
plugin/          plugin do IDE (index.js)
skills/          skill do IDE (SKILL.md)
tests/           integração (inclui provedor mock e prova do plugin)
```

Estado de cada run: `data/runs/<id>/run.json` (resumo + passos) e `data/runs/<id>/events.jsonl` (stream completo).

## Segurança e limites

- Escuta em `127.0.0.1` por padrão; se expuser a API, configure `AGENT_API_TOKEN`.
- As tools executam com as permissões do processo do servidor: trate como acesso shell completo. Não há sandbox de filesystem emulado.
- A API não aplica filtro de conteúdo próprio: o que o modelo aceita ou recusa depende do provedor plugado.
- No modo LLM o run é limitado por `max_steps`; no modo script, por `retries` por passo.

## Licença

Distribuído sob a licença [MIT](LICENSE).
