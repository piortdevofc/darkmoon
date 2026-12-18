// Dark Moon - runs ao vivo: lista, detalhe e stream SSE (vanilla, sem dependencias)
const States = window.DarkMoonStates

const baseInput = document.querySelector("#api-base")
const tokenInput = document.querySelector("#api-token")
const refreshBtn = document.querySelector("#refresh")
const listEl = document.querySelector("[data-runs-list]")
const detailEl = document.querySelector("[data-run-detail]")
const countEl = document.querySelector("#runs-count")
const statusEl = document.querySelector("#run-status")

const DEFAULT_BASE = location.pathname.startsWith("/docs/") ? location.origin : "http://127.0.0.1:8787"

baseInput.value = localStorage.getItem("dm_api_base") || DEFAULT_BASE
tokenInput.value = sessionStorage.getItem("dm_api_token") || ""

const STATUS = {
  queued: "",
  running: "run",
  succeeded: "ok",
  failed: "err",
  cancelled: "",
}

let runs = []
let selected = null
let streamCtrl = null
const deepLink = new URLSearchParams(location.search).get("run")

const base = () => baseInput.value.trim().replace(/\/+$/, "")

function authHeaders(extra) {
  const headers = Object.assign({}, extra)
  const token = tokenInput.value.trim()
  if (token) headers.Authorization = "Bearer " + token
  return headers
}

async function api(path, options) {
  const opts = options || {}
  const res = await fetch(base() + path, {
    method: opts.method || "GET",
    body: opts.body,
    headers: authHeaders(opts.headers),
    signal: opts.signal,
  })
  if (!res.ok) {
    let detail = res.status + " " + res.statusText
    try {
      const body = await res.json()
      if (body && body.error) detail += " · " + body.error
    } catch (_) {
      /* corpo nao-JSON */
    }
    throw new Error(detail)
  }
  return res.json()
}

function when(ts) {
  if (!ts) return "?"
  const diff = Date.now() / 1000 - ts
  if (diff < 60) return "agora"
  if (diff < 3600) return Math.round(diff / 60) + " min"
  if (diff < 86400) return Math.round(diff / 3600) + " h"
  return new Date(ts * 1000).toLocaleDateString("pt-BR")
}

function pill(status) {
  const span = document.createElement("span")
  span.className = "pill " + (STATUS[status] || "")
  span.textContent = status || "?"
  return span
}

function button(label, onClick, extra) {
  const btn = document.createElement("button")
  btn.type = "button"
  btn.className = "button ghost" + (extra ? " " + extra : "")
  btn.textContent = label
  btn.addEventListener("click", onClick)
  return btn
}

function kv(label, value) {
  const row = document.createElement("div")
  row.className = "kv"
  const key = document.createElement("b")
  key.textContent = label
  const val = document.createElement("span")
  val.textContent = value == null || value === "" ? "—" : String(value)
  row.append(key, val)
  return row
}

/* ---------- lista ---------- */

function renderRuns() {
  listEl.replaceChildren()
  countEl.textContent = String(runs.length)
  runs.forEach((run) => {
    const item = document.createElement("button")
    item.type = "button"
    item.className = "run-item"
    item.setAttribute("aria-current", run.id === selected ? "true" : "false")

    const top = document.createElement("span")
    top.className = "run-item-top"
    top.appendChild(pill(run.status))
    const mode = document.createElement("span")
    mode.className = "run-meta"
    mode.textContent = run.mode || "run"
    top.appendChild(mode)

    const goal = document.createElement("span")
    goal.className = "run-goal"
    goal.textContent = run.goal || "(sem objetivo)"

    const meta = document.createElement("span")
    meta.className = "run-meta"
    meta.textContent = (run.id || "?") + " · " + when(run.created_at)

    item.append(top, goal, meta)
    item.addEventListener("click", () => selectRun(run.id))
    listEl.appendChild(item)
  })
}

async function loadRuns(silent) {
  try {
    localStorage.setItem("dm_api_base", base())
    sessionStorage.setItem("dm_api_token", tokenInput.value)
  } catch (_) {
    /* storage bloqueado: segue sem persistir */
  }
  if (!silent) {
    States.mount(listEl, "loading", {
      title: "Carregando runs",
      message: "GET /v1/runs em " + base(),
      rows: 4,
    })
  }
  try {
    const data = await api("/v1/runs")
    runs = Array.isArray(data.runs) ? data.runs : []
    if (!runs.length) {
      countEl.textContent = "0"
      States.mount(listEl, "empty", {
        title: "Nenhum run ainda",
        message: "A API respondeu sem runs. Dispare um pela CLI ou pelo Kore e ele aparece aqui.",
        action: { label: "Tentar de novo", onClick: () => loadRuns() },
      })
      return
    }
    renderRuns()
  } catch (err) {
    if (silent) return
    countEl.textContent = "—"
    States.mount(listEl, "error", {
      title: "API indisponível",
      message: "Não foi possível falar com " + base() + ". Suba o servidor e tente de novo.",
      details: err && err.message ? err.message : String(err),
      action: { label: "Tentar de novo", onClick: () => loadRuns() },
    })
  }
}

/* ---------- detalhe ---------- */

function formatEvent(ev, raw) {
  if (!ev) return raw
  const time = ev.ts ? new Date(ev.ts * 1000).toLocaleTimeString("pt-BR") : ""
  const prefix = time ? time + " " : ""
  switch (ev.type) {
    case "status":
      return prefix + "status     " + ev.status + (ev.error ? " · " + ev.error : "") + (ev.result ? " · " + ev.result : "")
    case "step": {
      const head = prefix + "step #" + ev.n + "   " + ev.tool + " " + (ev.ok ? "ok" : "falhou")
      return ev.output ? head + "\n  " + String(ev.output).replace(/\n/g, "\n  ") : head
    }
    case "retry":
      return prefix + "retry      tentativa " + ev.attempt + (ev.step ? " · passo #" + ev.step : "") + (ev.error ? " · " + ev.error : "")
    case "assistant":
      return prefix + "assistant #" + ev.n + "\n  " + String(ev.content || "").replace(/\n/g, "\n  ")
    case "error":
      return prefix + "erro       " + ev.error
    case "self_improve":
      return prefix + "melhoria   " + ev.phase + (ev.reason ? " · " + ev.reason : "")
    case "self_check":
      return prefix + "check      " + (ev.ok ? "ok" : "falhou") + (ev.output ? "\n" + ev.output : "")
    case "cancel_requested":
      return prefix + "cancelamento pedido"
    default:
      return prefix + raw
  }
}

async function syncRun(id) {
  try {
    const run = await api("/v1/runs/" + encodeURIComponent(id))
    if (selected !== id) return
    statusEl.className = "pill " + (STATUS[run.status] || "")
    statusEl.textContent = run.status || "?"
    const idx = runs.findIndex((r) => r.id === id)
    if (idx >= 0) runs[idx] = run
    loadRuns(true)
  } catch (_) {
    /* silencioso: o stream ja mostrou o essencial */
  }
}

async function startStream(id, pre) {
  if (streamCtrl) streamCtrl.abort()
  const ctrl = new AbortController()
  streamCtrl = ctrl
  try {
    const res = await fetch(base() + "/v1/runs/" + encodeURIComponent(id) + "/events", {
      headers: authHeaders(),
      signal: ctrl.signal,
    })
    if (!res.ok) throw new Error(res.status + " " + res.statusText)
    if (!res.body) throw new Error("stream sem corpo")
    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buf = ""
    let ended = false
    while (!ended) {
      const { done, value } = await reader.read()
      if (done) break
      buf += decoder.decode(value, { stream: true })
      let idx
      while ((idx = buf.indexOf("\n\n")) !== -1) {
        const chunk = buf.slice(0, idx)
        buf = buf.slice(idx + 2)
        const line = chunk.split("\n").find((l) => l.startsWith("data: "))
        if (!line) continue
        const raw = line.slice(6)
        let ev = null
        try {
          ev = JSON.parse(raw)
        } catch (_) {
          /* evento nao-JSON: mostra cru */
        }
        if (ev && ev.type === "end") {
          ended = true
          break
        }
        pre.textContent += formatEvent(ev, raw) + "\n"
        pre.scrollTop = pre.scrollHeight
      }
    }
    if (!ctrl.signal.aborted) {
      pre.textContent += "\n· fim do stream ·\n"
      syncRun(id)
    }
  } catch (err) {
    if (err && err.name === "AbortError") return
    pre.textContent += "\nfalha no stream: " + (err && err.message ? err.message : String(err)) + "\n"
  }
}

function renderDetail(run) {
  statusEl.className = "pill " + (STATUS[run.status] || "")
  statusEl.textContent = run.status || "?"
  detailEl.replaceChildren()

  const summary = document.createElement("div")
  summary.className = "run-summary"
  const goal = document.createElement("p")
  goal.className = "run-goal"
  goal.textContent = run.goal || "(sem objetivo)"
  summary.append(
    goal,
    kv("id", run.id),
    kv("modo", run.mode),
    kv("cwd", run.cwd),
    kv("passos", Array.isArray(run.steps_log) ? run.steps_log.length : 0),
  )
  detailEl.appendChild(summary)

  const actions = document.createElement("div")
  actions.className = "run-actions"
  if (run.status === "running" || run.status === "queued") {
    actions.appendChild(button("Cancelar", () => cancelRun(run.id)))
  }
  actions.appendChild(button("Apagar", () => deleteRun(run.id), "danger"))
  detailEl.appendChild(actions)

  const title = document.createElement("p")
  title.className = "side-title"
  title.textContent = "events (SSE)"
  const events = document.createElement("pre")
  events.className = "run-events"
  events.setAttribute("aria-live", "polite")
  events.textContent = "conectando ao stream…\n"
  detailEl.append(title, events)

  startStream(run.id, events)
}

function setDeepLink(id) {
  const url = new URL(location.href)
  if (id) url.searchParams.set("run", id)
  else url.searchParams.delete("run")
  history.replaceState(null, "", url)
}

async function selectRun(id) {
  selected = id
  setDeepLink(id)
  if (runs.length) renderRuns()
  if (streamCtrl) {
    streamCtrl.abort()
    streamCtrl = null
  }
  statusEl.className = "pill"
  statusEl.textContent = "…"
  States.mount(detailEl, "loading", { title: "Abrindo run", message: id, rows: 3 })
  try {
    const run = await api("/v1/runs/" + encodeURIComponent(id))
    if (selected !== id) return
    renderDetail(run)
  } catch (err) {
    if (selected !== id) return
    showDetailError("Falha ao abrir o run", err)
  }
}

function showDetailError(title, err) {
  States.mount(detailEl, "error", {
    title,
    message: "A API respondeu com erro.",
    details: err && err.message ? err.message : String(err),
    action: { label: "Atualizar lista", onClick: () => loadRuns() },
  })
}

async function cancelRun(id) {
  try {
    await api("/v1/runs/" + encodeURIComponent(id) + "/cancel", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    })
    selectRun(id)
    loadRuns(true)
  } catch (err) {
    showDetailError("Falha ao cancelar", err)
  }
}

async function deleteRun(id) {
  if (!window.confirm("Apagar o run " + id + "? Essa ação não tem volta.")) return
  try {
    await api("/v1/runs/" + encodeURIComponent(id), { method: "DELETE" })
    selected = null
    setDeepLink(null)
    if (streamCtrl) {
      streamCtrl.abort()
      streamCtrl = null
    }
    statusEl.className = "pill"
    statusEl.textContent = "—"
    States.mount(detailEl, "empty", {
      title: "Selecione um run",
      message: "A lista à esquerda mostra os runs desta máquina.",
    })
    loadRuns(true)
  } catch (err) {
    showDetailError("Falha ao apagar", err)
  }
}

/* ---------- inicializacao ---------- */

refreshBtn.addEventListener("click", () => loadRuns())
baseInput.addEventListener("change", () => loadRuns())
;[baseInput, tokenInput].forEach((input) => {
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") loadRuns()
  })
})

setInterval(() => {
  if (document.hidden) return
  const active = document.activeElement
  if (active && (listEl.contains(active) || active === baseInput || active === tokenInput)) return
  loadRuns(true)
}, 7000)

States.mount(detailEl, "empty", {
  title: "Selecione um run",
  message: "A lista à esquerda mostra os runs desta máquina.",
})
loadRuns().then(() => {
  if (deepLink) selectRun(deepLink)
})
