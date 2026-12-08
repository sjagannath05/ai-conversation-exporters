// Run:  node --test opencode-conversation-exporter/tests/
// Bun and the event stream are faked, so no export is ever started.
import assert from "node:assert/strict"
import { test } from "node:test"

process.env.OPENCODE_EXPORT_DEBOUNCE_MS = "20"
process.env.OPENCODE_EXPORT_SCRIPT = "/fake/export.py"
process.env.OPENCODE_EXPORT_CONFIG = "/fake/config.json"
delete process.env.OPENCODE_EXPORT_DISABLED

const { default: plugin } = await import("../plugins/opencode-export.js")

async function exportsStartedBy(...events) {
  const started = []
  globalThis.Bun = {
    file: () => ({ exists: async () => true, text: async () => "{}" }),
    spawn: (args) => {
      started.push(args[args.indexOf("--session") + 1])
      return { exited: Promise.resolve(0), stderr: "" }
    },
  }
  const cleanup = await plugin.setup({
    event: { subscribe: async function* () { yield* events } },
    app: { log: async () => {} },
  })
  await new Promise((r) => setTimeout(r, 120))
  await cleanup()
  return started
}

for (const type of [
  "session.execution.succeeded",
  "session.execution.failed",
  "session.execution.interrupted",
  "session.idle",
]) {
  test(`${type} exports the session`, async () => {
    assert.deepEqual(await exportsStartedBy({ type, data: { sessionID: "s1" } }), ["s1"])
  })
}

test("events during a turn do not export", async () => {
  assert.deepEqual(await exportsStartedBy(
    { type: "session.execution.started", data: { sessionID: "s1" } },
    { type: "session.step.ended", data: { sessionID: "s1" } },
  ), [])
})

test("several turns in quick succession export once", async () => {
  const done = { type: "session.execution.succeeded", data: { sessionID: "s1" } }
  assert.deepEqual(await exportsStartedBy(done, done, done), ["s1"])
})
