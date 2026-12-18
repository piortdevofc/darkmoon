// Prova de integracao do plugin dark-moon:
// stub do SDK @opencode/plugin + API real rodando + execucao das tools registradas.
import assert from "node:assert"
import { spawn } from "node:child_process"
import { mkdir, mkdtemp, readFile, writeFile } from "node:fs/promises"
import net from "node:net"
import { tmpdir } from "node:os"
import path from "node:path"
import { fileURLToPath, pathToFileURL } from "node:url"

const here = path.dirname(fileURLToPath(import.meta.url))
const API_DIR = path.dirname(here)

function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer()
    s.on("error", reject)
    s.listen(0, "127.0.0.1", () => {
      const port = s.address().port
      s.close(() => resolve(port))
    })
  })
}

async function waitHealth(port) {
  const deadline = Date.now() + 15000
  while (Date.now() < deadline) {
    try {
      const r = await fetch(`http://127.0.0.1:${port}/health`)
      if (r.ok) return
    } catch {}
    await new Promise((r) => setTimeout(r, 200))
  }
  throw new Error("servidor nao subiu")
}

const work = await mkdtemp(path.join(tmpdir(), "plugin-proof-"))
const stub = path.join(work, "node_modules", "@opencode", "plugin")
await mkdir(stub, { recursive: true })
await writeFile(path.join(work, "package.json"), JSON.stringify({ type: "module" }))
await writeFile(
  path.join(stub, "package.json"),
  JSON.stringify({ name: "@opencode/plugin", type: "module", main: "index.js" }),
)
await writeFile(path.join(stub, "index.js"), "export const Plugin = { define: (definition) => definition }\n")
await writeFile(path.join(work, "index.js"), await readFile(path.join(API_DIR, "plugin", "dark-moon", "index.js")))

const plugin = (await import(pathToFileURL(path.join(work, "index.js")).href)).default
const tools = new Map()
const ctx = {
  tool: {
    transform: async (callback) => {
      callback({
        namespace() {},
        add(tool) {
          tools.set(tool.name, tool)
        },
      })
    },
  },
}
await plugin.setup(ctx)
assert.deepEqual([...tools.keys()].sort(), ["cancel", "list", "run", "status"], "tools registradas")

const port = await freePort()
process.env.AGENT_API_URL = `http://127.0.0.1:${port}`
const server = spawn(process.env.PYTHON ?? "python", ["server.py", "--port", String(port), "--data-dir", path.join(work, "data")], {
  cwd: API_DIR,
  stdio: "ignore",
})

try {
  await waitHealth(port)
  const run = await tools.get("run").execute(
    {
      cwd: work,
      wait: true,
      steps: [
        { tool: "shell", input: { command: "echo plugin-ok" } },
        { tool: "write", input: { path: "plugin_proof.txt", content: "ok" } },
      ],
    },
    {},
  )
  assert.match(run.content, /status: succeeded/, run.content)
  const runId = run.content.split(" ")[1]

  const status = await tools.get("status").execute({ id: runId }, {})
  assert.match(status.content, /status: succeeded/, status.content)

  const listed = await tools.get("list").execute({}, {})
  assert.match(listed.content, new RegExp(runId), listed.content)

  console.log("plugin OK")
} finally {
  server.kill()
}
