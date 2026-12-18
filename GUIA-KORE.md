# Guia Kore — usar o Dark Moon no Kore IDE

O [Kore](https://github.com/RyanNXZ9/Kore) é o cliente desktop onde o Dark Moon roda como **skill** e **plugin**. Este guia deixa tudo funcionando em quatro passos.

- Site: `docs/index.html` · Guia em página: `docs/kore.html`
- Repo do Dark Moon: <https://github.com/piortdevofc/Dark-Moon>

## Como as peças se encaixam

| Camada | O que é | Quem age |
|---|---|---|
| **API local** | `server.py` em `127.0.0.1:8787` | Executa os runs (shell, arquivos, fetch) |
| **Skill** | `SKILL.md` em `~/.config/opencode/skills/dark-moon/` | Ensina o modelo *quando e como* chamar a API |
| **Plugin** | `index.js` em `~/.config/opencode/plugins/dark-moon/` | Registra as tools `dark_moon_run`, `dark_moon_status`, `dark_moon_cancel`, `dark_moon_list` |

## Passo 1 — subir a API

```powershell
cd "D:\projetos piort\api"
python server.py --port 8787
# dark moon em http://127.0.0.1:8787 | auth: off
```

Deixe rodando enquanto usar o IDE. Para exigir token, defina `AGENT_API_TOKEN` no servidor e no cliente.

## Passo 2 — instalar a skill

```powershell
Copy-Item "D:\projetos piort\api\skills\dark-moon" `
  "$env:USERPROFILE\.config\opencode\skills\dark-moon" -Recurse -Force
```

O Kore carrega skills dessa pasta automaticamente (Configurações → Skills lista as ativas). A skill aparece como `dark-moon`.

## Passo 3 — instalar o plugin

```powershell
Copy-Item "D:\projetos piort\api\plugin\dark-moon" `
  "$env:USERPROFILE\.config\opencode\plugins\dark-moon" -Recurse -Force
```

O diretório de plugins carrega sozinho. Alternativa: adicionar o caminho absoluto ao array `plugins` do `opencode.json`.

## Passo 4 — usar no chat

Frases que funcionam:

- “Use a skill `dark-moon` para rodar os testes do projeto `D:\meu-projeto`.”
- “Chame `dark_moon_run` com este objetivo: ...”
- “Acompanhe o run `run_xxx` com `dark_moon_status`.”
- “Cancele o run `run_xxx`.”

Ou pelo CLI, direto:

```powershell
python agent_cli.py run --goal "implemente X e rode os testes" --cwd "D:\meu-projeto" --wait
python agent_cli.py status <id>
python agent_cli.py list
```

## Opcional — modo LLM dentro do run

A API não exige modelo: o modo script roda sozinho. Para o loop autônomo:

```dotenv
# .env na pasta da API (ou variáveis de ambiente)
AGENT_BASE_URL=https://api.openai.com/v1
AGENT_API_KEY=sk-...
AGENT_MODEL=gpt-4o-mini
```

Funciona igual com Ollama, LM Studio, OpenRouter, Groq, vLLM e qualquer endpoint OpenAI-compatible.

## Bônus — auto-melhoria pelo IDE

Com provedor configurado, peça no chat: “Rode a auto-melhoria do Dark Moon com foco em robustez do parser.” Ou direto:

```powershell
curl.exe -s -X POST http://127.0.0.1:8787/v1/self-improve `
  -H "Content-Type: application/json" `
  -d '{"goal":"foque em robustez","max_steps":30}'
```

Snapshot antes, suíte depois, rollback automático se quebrar. Backups em `data/backups/<run-id>/`.

## Troubleshooting

| Sintoma | Causa provável | Correção |
|---|---|---|
| Tool `dark_moon_*` não aparece | plugin não carregado | confira o caminho, use `/reload` ou reabra o Kore |
| Skill fora da lista | caminho/frontmatter errado | precisa existir `skills\dark-moon\SKILL.md` com `name` e `description` |
| “Dark Moon indisponível” | API fora do ar | `python server.py --port 8787` e teste `/health` |
| `401 unauthorized` | token exigido | configure `AGENT_API_TOKEN` nos dois lados |
| Porta ocupada | outro processo | `--port 8788` no servidor e `AGENT_API_URL=http://127.0.0.1:8788` no cliente |
| Onde ficam os runs | — | `data\runs\<id>\run.json` e `events.jsonl` |

## Publicar na loja do Kore

O Kore tem loja de plugins da comunidade:

1. adicione um manifesto `kore.json` no diretório do plugin;
2. abra <https://kore-plugins.vercel.app/> e entre com Discord;
3. informe o link do repositório GitHub com o manifesto;
4. o plugin entra na biblioteca e é instalado em 1 clique dentro do Kore.

---

Ferramenta que executa comandos reais na máquina. O autor não se responsabiliza pelos atos cometidos com ela, nem por danos diretos ou indiretos decorrentes do uso. Use apenas em máquinas que você possui ou tem autorização explícita para operar.
