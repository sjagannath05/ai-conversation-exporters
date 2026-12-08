// opencode-export plugin (OpenCode 2 plugin API)
//
// Auto-exports OpenCode sessions to HTML/Markdown. Subscribes to the server
// event stream for end-of-turn events and runs the export script after a debounce
// delay.
//
// Why debounce: OpenCode fires these events after every assistant turn, not
// on session exit. To approximate "export on session end" without a real exit
// event, we wait for a quiet period (default 10 min). While you're actively
// chatting, nothing exports; when you pause, the export runs once. Re-running
// on the same session overwrites the same file (the filename is keyed to the
// session's creation time), so this is idempotent and keeps the export in sync
// with the latest conversation state.
//
// This file default-exports a definition with an `id` and a `setup(ctx)`, as
// required by the OpenCode 2 plugin API. The former named export
// (`OpenCodeExportPlugin`) was the OpenCode 1 plugin API; OpenCode 2 rejects
// it with:
//   "Plugin must export a default definition with an id and an effect or
//    setup function." (SchemaError: Missing key at ["default"])
//
// Configuration is read from the same JSON the export script uses:
//   ~/.config/opencode/conversation-export-config.json
//
// Recognized keys (all optional):
//   "auto_export": true|false             (default: true)  — enable/disable auto-export
//   "auto_export_format": "md|html|both"  (default: "html") — output format
//   "auto_export_debounce_ms": 600000     (default: 600000 = 10 min) — quiet period before export
//
// Environment overrides (take precedence over config):
//   OPENCODE_EXPORT_SCRIPT       — path to export_opencode_session.py
//   OPENCODE_EXPORT_CONFIG       — path to conversation-export-config.json
//   OPENCODE_EXPORT_FORMAT       — md|html|both
//   OPENCODE_EXPORT_DEBOUNCE_MS  — debounce in ms
//   OPENCODE_EXPORT_DISABLED     — "1" disables auto-export entirely

const DEFAULT_SCRIPT = `${process.env.HOME}/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py`
const DEFAULT_CONFIG = `${process.env.HOME}/.config/opencode/conversation-export-config.json`
const DEFAULT_DEBOUNCE_MS = 600000
const DEFAULT_FORMAT = "html"

// OpenCode 2 ends a turn with one of the session.execution events. It still
// defines session.idle, the OpenCode 1 event, so that is accepted too.
const TURN_ENDED = new Set([
  "session.execution.succeeded",
  "session.execution.failed",
  "session.execution.interrupted",
  "session.idle",
])

export default {
  id: "opencode-export",
  async setup(ctx) {
    // Why: OpenCode may probe setup() with an incomplete context and the
    // context shape can drift between releases. Never throw from setup — a
    // throw surfaces as a "plugin failed" error, which is worse than
    // silently skipping auto-export.
    if (!ctx || typeof ctx.event?.subscribe !== "function") return

    const SCRIPT = process.env.OPENCODE_EXPORT_SCRIPT || DEFAULT_SCRIPT
    const CONFIG = process.env.OPENCODE_EXPORT_CONFIG || DEFAULT_CONFIG
    const directory = ctx.location?.directory || process.cwd()

    const timers = new Map() // sessionID -> Timeout
    const controller = new AbortController()

    const log = async (level, message) => {
      try {
        await ctx.app?.log?.({
          body: { service: "opencode-export", level, message },
        })
      } catch {
        // The app log domain may be unavailable on this host; console output
        // still reaches the server log.
        console.log(`[opencode-export] ${level}: ${message}`)
      }
    }

    const readConfig = async () => {
      try {
        const file = Bun.file(CONFIG)
        if (!(await file.exists())) return {}
        const text = await file.text()
        return JSON.parse(text) || {}
      } catch {
        return {}
      }
    }

    const scriptExists = async () => {
      try {
        return await Bun.file(SCRIPT).exists()
      } catch {
        return false
      }
    }

    const debounceMs = () => {
      const env = parseInt(process.env.OPENCODE_EXPORT_DEBOUNCE_MS || "", 10)
      if (Number.isFinite(env) && env >= 0) return env
      // Config is read async elsewhere; env wins for the sync debounce path.
      // The async fire() will re-read config for the format decision.
      return DEFAULT_DEBOUNCE_MS
    }

    const fire = async (sessionID) => {
      if (process.env.OPENCODE_EXPORT_DISABLED === "1") return
      const cfg = await readConfig()
      if (cfg.auto_export === false) return
      if (!(await scriptExists())) {
        await log("debug", `Export script not found at ${SCRIPT}; skipping auto-export`)
        return
      }
      const format =
        process.env.OPENCODE_EXPORT_FORMAT ||
        cfg.auto_export_format ||
        cfg.export_format ||
        DEFAULT_FORMAT
      const args = ["python3", SCRIPT, "--session", sessionID, "--format", format]

      try {
        const proc = Bun.spawn(args, {
          cwd: directory,
          stdout: "ignore",
          stderr: "pipe",
          stdin: "ignore",
        })
        // Capture stderr for diagnostics but don't block the event loop for long.
        const exitCode = await proc.exited
        if (exitCode === 0) {
          await log("info", `Auto-exported session ${sessionID} (${format})`)
        } else {
          let stderr = ""
          try {
            stderr = await new Response(proc.stderr).text()
          } catch {}
          await log(
            "warn",
            `Export script exited ${exitCode} for session ${sessionID}${stderr ? ": " + stderr.slice(0, 500) : ""}`,
          )
        }
      } catch (e) {
        await log("warn", `Export failed for session ${sessionID}: ${e?.message || String(e)}`)
      }
    }

    const consume = async () => {
      for await (const event of ctx.event.subscribe({ signal: controller.signal })) {
        if (controller.signal.aborted) break
        if (!TURN_ENDED.has(event.type)) continue
        // OpenCode 2 event payloads live on `data`; the OpenCode 1 shape used
        // `properties`. Accept both so the plugin survives host updates.
        const sessionID = event.data?.sessionID ?? event.properties?.sessionID
        if (!sessionID) continue

        // Quick env short-circuit without async work
        if (process.env.OPENCODE_EXPORT_DISABLED === "1") continue

        if (timers.has(sessionID)) clearTimeout(timers.get(sessionID))
        const t = setTimeout(() => {
          timers.delete(sessionID)
          // Fire and log; don't let a rejection crash the plugin host.
          fire(sessionID).catch(() => {})
        }, debounceMs())
        timers.set(sessionID, t)
      }
    }
    const consuming = consume().catch((e) => {
      if (!controller.signal.aborted) {
        console.warn(`[opencode-export] event subscription failed: ${e?.message || e}`)
      }
    })

    // Cleanup runs when the plugin unloads (config edits, hot reload, exit).
    return async () => {
      try {
        controller.abort()
      } finally {
        for (const t of timers.values()) clearTimeout(t)
        timers.clear()
        try {
          await consuming
        } catch {}
      }
    }
  },
}
