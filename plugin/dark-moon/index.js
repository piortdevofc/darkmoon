import { Plugin } from "@opencode/plugin"

const DEFAULT_BASE_URL = "http://127.0.0.1:8787"

function baseUrl() {
  return (process.env.AGENT_API_URL ?? DEFAULT_BASE_URL).replace(/\/$/, "")
}

async function callApi(path, options = {}, signal) {
  let response
  try {
    response = await fetch(baseUrl() + path, { ...options, signal })
  } catch (error) {
    throw new Error(
      `Dark Moon indisponivel em ${baseUrl()}: ${error.message}. ` +
        `Suba o servidor: python "D:\\projetos piort\\api\\server.py" --port 8787`,
    )
  }
  const text = await response.text()
  let data
  try {
    data = text ? JSON.parse(text) : {}
  } catch {
    data = { raw: text }
  }
  if (!response.ok) {
    throw new Error(`Dark Moon ${response.status}: ${text.slice(0, 2000)}`)
  }
  return data
}

function formatRun(run) {
  const lines = [`run ${run.id} | status: ${run.status} | mode: ${run.mode ?? "-"}`]
  if (run.result) lines.push(`resultado: ${run.result}`)
  if (run.error) lines.push(`erro: ${run.error}`)
  for (const step of run.steps_log ?? []) {
    const first = (String(step.output ?? "").trim().split("\n")[0] ?? "").slice(0, 160)
    lines.push(`  [${step.ok ? "ok " : "ERR"}] #${step.n} ${step.tool} :: ${first}`)
  }
  return lines.join("\n")
}

async function waitRun(id, signal, timeoutMs = 600000) {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    if (signal?.aborted) throw new Error("cancelado")
    const run = await callApi(`/v1/runs/${id}`, {}, signal)
    if (["succeeded", "failed", "cancelled"].includes(run.status)) return run
    await new Promise((resolve) => setTimeout(resolve, 500))
  }
  throw new Error(`timeout esperando o run ${id}`)
}

export default Plugin.define({
  id: "dark-moon",
  async setup(ctx) {
    await ctx.tool.transform((editor) => {
      editor.namespace({
        name: "dark_moon",
        description: "Dark Moon local: agente autonomo com shell, arquivos e retries ate conseguir",
      })

      editor.add({
        name: "run",
        description:
          "Dispara um run na Dark Moon local. Modo script (passos deterministicos, sem modelo) quando steps e enviado; " +
          "modo LLM quando goal e enviado (requer provedor configurado no servidor).",
        input: {
          type: "object",
          properties: {
            goal: { type: "string", description: "objetivo em linguagem natural (modo LLM)" },
            steps: {
              type: "array",
              items: { type: "object" },
              description: "lista [{tool, input}] para modo script",
            },
            cwd: { type: "string", description: "diretorio de trabalho das tools" },
            max_steps: { type: "number" },
            retries: { type: "number" },
            wait: { type: "boolean", description: "esperar terminar e retornar o resultado final" },
          },
          additionalProperties: false,
        },
        options: { namespace: "dark_moon", codemode: true },
        execute: async (input, context) => {
          const body = {}
          if (input.goal) body.goal = input.goal
          if (input.steps) body.steps = input.steps
          if (input.cwd) body.cwd = input.cwd
          if (input.max_steps != null) body.max_steps = input.max_steps
          if (input.retries != null) body.retries = input.retries
          const created = await callApi(
            "/v1/runs",
            { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) },
            context.signal,
          )
          const run = input.wait ? await waitRun(created.id, context.signal) : created
          return { content: formatRun(run) }
        },
      })

      editor.add({
        name: "status",
        description: "Estado completo de um run da Dark Moon (passos, resultado, erro).",
        input: {
          type: "object",
          properties: { id: { type: "string", description: "id do run (run_xxx)" } },
          required: ["id"],
          additionalProperties: false,
        },
        options: { namespace: "dark_moon", codemode: true },
        execute: async (input, context) => {
          const run = await callApi(`/v1/runs/${encodeURIComponent(input.id)}`, {}, context.signal)
          return { content: formatRun(run) }
        },
      })

      editor.add({
        name: "cancel",
        description: "Pede o cancelamento de um run em execucao.",
        input: {
          type: "object",
          properties: { id: { type: "string" } },
          required: ["id"],
          additionalProperties: false,
        },
        options: { namespace: "dark_moon", codemode: true },
        execute: async (input, context) => {
          const out = await callApi(
            `/v1/runs/${encodeURIComponent(input.id)}/cancel`,
            { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" },
            context.signal,
          )
          return { content: JSON.stringify(out) }
        },
      })

      editor.add({
        name: "list",
        description: "Lista os runs recentes da Dark Moon.",
        input: { type: "object", properties: {}, additionalProperties: false },
        options: { namespace: "dark_moon", codemode: true },
        execute: async (_input, context) => {
          const data = await callApi("/v1/runs", {}, context.signal)
          const runs = data.runs ?? []
          const lines = runs.map(
            (run) => `${run.id}  ${run.status}  ${run.mode ?? ""}  ${(run.goal ?? "").slice(0, 80)}`,
          )
          return { content: lines.join("\n") || "(nenhum run)" }
        },
      })
    })
  },
})
