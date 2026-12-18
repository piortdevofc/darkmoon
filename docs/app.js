// Dark Moon - interacoes do site
const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

/* ---------- terminal: efeito de digitacao ---------- */
const TERMINAL_LINES = [
  { text: '$ python agent_cli.py run --goal "implemente X e rode os testes" --wait', cls: "cmd" },
  { text: "run criado: run_7f3a9c2d1e04 (llm)", cls: "muted" },
  { text: "id: run_7f3a9c2d1e04 | status: running | mode: llm", cls: "muted" },
  { text: "  [ok ] #1 read  :: 1: import argparse", cls: "ok" },
  { text: "  [ERR] #2 shell :: exit_code=1 (suite falhou)", cls: "err" },
  { text: "  [ok ] #3 patch :: patch aplicado em agent.py", cls: "ok" },
  { text: "  [ok ] #4 shell :: exit_code=0 (Ran 9 tests OK)", cls: "ok" },
  { text: "final: succeeded", cls: "final" },
]

async function typeTerminal() {
  const target = document.querySelector("#terminal code")
  if (!target) return
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches
  if (reduce) {
    target.innerHTML = TERMINAL_LINES.map((l) => `<span class="line ${l.cls}">${esc(l.text)}</span>`).join("")
    return
  }
  const caret = document.createElement("span")
  caret.className = "caret"
  for (const line of TERMINAL_LINES) {
    const span = document.createElement("span")
    span.className = "line " + line.cls
    target.appendChild(span)
    span.appendChild(caret)
    for (const ch of line.text) {
      caret.insertAdjacentText("beforebegin", ch)
      await sleep(line.cls === "cmd" ? 9 : 3)
    }
    caret.remove()
    await sleep(200)
  }
}

/* ---------- copiar ---------- */
function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    return navigator.clipboard.writeText(text)
  }
  const ta = document.createElement("textarea")
  ta.value = text
  ta.style.position = "fixed"
  ta.style.opacity = "0"
  document.body.appendChild(ta)
  ta.select()
  document.execCommand("copy")
  ta.remove()
  return Promise.resolve()
}

document.querySelectorAll(".copy").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const sel = btn.getAttribute("data-copy")
    const source = document.querySelector(sel)
    if (!source) return
    await copyText(source.innerText)
    btn.textContent = "copiado"
    btn.classList.add("done")
    setTimeout(() => {
      btn.textContent = "copiar"
      btn.classList.remove("done")
    }, 1500)
  })
})

/* ---------- reveal no scroll ---------- */
const revealables = document.querySelectorAll(
  ".card, .flow li, .panel, .codeblock, .table-wrap, .faq > div, .stat, .improve-flow li, .roadmap li, .chip",
)
revealables.forEach((el) => el.classList.add("reveal"))
document.querySelectorAll(".grid, .flow, .roadmap, .chips, .improve-flow, .faq, .stats").forEach((parent) => {
  ;[...parent.children].forEach((child, i) => {
    if (child.classList.contains("reveal")) child.style.transitionDelay = `${Math.min(i, 8) * 50}ms`
  })
})
const io = new IntersectionObserver(
  (entries) => {
    entries.forEach((entry) => {
      if (entry.isIntersecting) {
        entry.target.classList.add("visible")
        io.unobserve(entry.target)
      }
    })
  },
  { threshold: 0.12 },
)
revealables.forEach((el) => io.observe(el))

/* ---------- passos expansíveis ---------- */
document.querySelectorAll(".step button").forEach((btn) => {
  btn.addEventListener("click", () => {
    const step = btn.closest(".step")
    const open = step.classList.toggle("open")
    btn.setAttribute("aria-expanded", String(open))
  })
})

/* ---------- scroll: nav + barra de progresso ---------- */
const nav = document.querySelector(".nav")
const progress = document.querySelector(".progress")
const onScroll = () => {
  if (nav) nav.classList.toggle("scrolled", window.scrollY > 12)
  if (progress) {
    const max = document.documentElement.scrollHeight - window.innerHeight
    progress.style.transform = `scaleX(${max > 0 ? Math.min(window.scrollY / max, 1) : 0})`
  }
}
onScroll()
window.addEventListener("scroll", onScroll, { passive: true })

/* ---------- contagem dos numeros ---------- */
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches
if (!reduceMotion) {
  const counterIO = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return
        counterIO.unobserve(entry.target)
        const el = entry.target
        const text = el.textContent.trim()
        const target = parseInt(text, 10)
        if (Number.isNaN(target)) return
        const start = performance.now()
        const tick = (now) => {
          const t = Math.min((now - start) / 900, 1)
          el.textContent = String(Math.round(target * (1 - Math.pow(1 - t, 3))))
          if (t < 1) requestAnimationFrame(tick)
          else el.textContent = text
        }
        requestAnimationFrame(tick)
      })
    },
    { threshold: 0.4 },
  )
  document.querySelectorAll(".stat b").forEach((el) => counterIO.observe(el))
}

typeTerminal()
