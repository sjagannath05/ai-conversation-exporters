---
name: opencode-export
description: Export OpenCode sessions (latest, by id, all, or since a date) to self-contained HTML and Markdown files with themes, reasoning blocks, patch summaries, and session statistics.
license: MIT
compatibility: opencode
metadata:
  short-description: Export OpenCode sessions to HTML/Markdown
---

# OpenCode Export

Use this skill when the user wants to export one or more OpenCode sessions to a shareable, self-contained file (HTML and/or Markdown).

## Quick use

```bash
# Export the most recent session (default)
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --latest

# Export a specific session by id (exact or substring match)
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --session ses_0ee115526ffe

# Export all sessions (use --limit to cap the count)
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --all --limit 10

# Export today's sessions only
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --since today

# Generate a sessions_index.md alongside the exports
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --all --index
```

After exporting, print the output path(s) returned by the script so the user can open them.

## Options

| Flag | Description | Default |
|------|-------------|---------|
| `--latest` | Export the most recent session | (default if nothing else is given) |
| `--session <id>` | Export a specific session by id (exact or substring) | — |
| `--all` | Export every session in the database | — |
| `--since <date\|today>` | Export sessions updated since a date (`YYYY-MM-DD` or `today`) | — |
| `--project <substring>` | Filter sessions by project directory substring | — |
| `--limit <n>` | Cap the number of sessions exported (with `--all`/`--since`) | — |
| `--index` | Also write a `sessions_index.md` summarizing the exports | — |
| `--format md\|html\|both` | Output format | `html` (or `OPENCODE_EXPORT_FORMAT` env) |
| `--output <dir>` | Override the output directory | per config |
| `--db <path>` | Override the OpenCode SQLite database path | `~/.local/share/opencode/opencode.db` (or `OPENCODE_DB_PATH` env) |
| `--list` | List available sessions and exit | — |
| `--config <path>` | Override the config file path | `~/.config/opencode/conversation-export-config.json` |

## Config

- File: `~/.config/opencode/conversation-export-config.json`
- Defaults are installed on first setup; edit to change theme, typography, output location, reasoning/summary/statistics visibility, and truncation limits.

## Auto-export (plugin)

Install also drops a plugin at `~/.config/opencode/plugins/opencode-export.js` that listens for OpenCode's `session.idle` event and runs this script automatically.

- Auto-export is **on** by default. It is **debounced**: the export fires ~10 min after your last turn in a session (configurable via `auto_export_debounce_ms`). While you keep chatting, nothing exports; when you pause, it exports once. Re-running on the same session overwrites the same file, so it stays in sync with the latest conversation state.
- Disable by setting `"auto_export": false` in the config, or `OPENCODE_EXPORT_DISABLED=1` in the environment.
- Override the format with `auto_export_format` (`md` / `html` / `both`) or `OPENCODE_EXPORT_FORMAT`.
- The plugin logs with service `opencode-export` for diagnostics (no TUI noise). It targets the OpenCode 2 plugin API (default export with `id` + `setup(ctx)`); OpenCode 1 is no longer supported.

Note: OpenCode has no "session exit" event, so auto-export is triggered by the session going idle rather than by closing OpenCode. This is the closest stable hook available.

## How it works

OpenCode stores conversations in a SQLite database at `~/.local/share/opencode/opencode.db`. This script opens it **read-only** and joins the `session`, `message`, and `part` tables to reconstruct the conversation. It renders:

- User / assistant messages with timestamps
- Collapsible tool calls (input + output, with error status)
- Collapsible reasoning/thinking blocks (opt-in via `include_reasoning`)
- Collapsible patch summaries listing changed files
- Session statistics (duration, message counts, token breakdown, cost, top tools)
- 10 themes with a dark/light toggle (auto, dark, light, github-*, solarized-*, monokai, dracula, nord)

## Notes

- Default output dir: `<cwd>/artifacts/conversations/opencode/` (or `central_export_location` if set)
- Output file name: `YYYYMMDDTHHMMSSZ_<short_session_id>.<md|html>`
- The database is opened read-only, so it is safe to export while an OpenCode session is still running.
