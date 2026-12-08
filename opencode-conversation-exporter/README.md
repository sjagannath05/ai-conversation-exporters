# OpenCode Conversation Exporter

Exports [OpenCode](https://opencode.ai) sessions to self-contained HTML and Markdown files with Claude-style formatting. OpenCode stores conversations in a SQLite database (`~/.local/share/opencode/opencode.db`); this exporter reads it **read-only** and joins the `session`, `message`, and `part` tables to reconstruct the conversation.

## Features

- **Beautiful HTML exports** with syntax highlighting and responsive design
- **10 built-in themes** - Auto, Dark, Light, Solarized, Monokai, Dracula, Nord, GitHub
- **Dark/Light toggle** - Switch themes with one click (preference saved in browser)
- **Session statistics** - Duration, message counts, token breakdown, cost, top tools
- **Per-session token stats** - Input / output / reasoning / cache read / cache write tokens
- **Subagent transcripts** - Exported to `<main page name>_subagents/` and linked from the main page
- **Cost tracking** - Per-session cost from the OpenCode database
- **Collapsible tool calls** - See tool inputs and outputs without clutter (error status highlighted)
- **Collapsible reasoning blocks** - Opt-in via `include_reasoning` for thinking models
- **Collapsible patch summaries** - Lists files changed in each patch part
- **Native session titles** - OpenCode sessions already have meaningful titles; they're used as the page title
- **Sessions index** - Generate a `sessions_index.md` summary of exported sessions
- **Multiple export modes** - Latest, by id, all, since a date, by project
- **Auto-export plugin** - Listens for OpenCode's `session.idle` event and exports automatically (debounced)

## Installation

```bash
cd opencode-conversation-exporter
./install.sh
```

- Installs the `opencode-export` skill under `~/.config/opencode/skills/opencode-export/`
- Installs the auto-export plugin at `~/.config/opencode/plugins/opencode-export.js`
- Creates `~/.config/opencode/conversation-export-config.json` if it does not exist
- Backs up any existing skill/config to `~/.config/opencode/backups/`

Restart OpenCode after install so the skill and plugin are loaded.

## Auto-export

The plugin listens for OpenCode's `session.idle` event and runs the export script automatically. Because OpenCode has no "session exit" event, auto-export is **debounced**: it fires ~10 min after your last turn in a session. While you're actively chatting, nothing exports; when you pause, the export runs once. Re-running on the same session overwrites the same file (the filename is keyed to the session's creation time), so the export stays in sync with the latest conversation state.

| Config key | Default | Description |
|------------|---------|-------------|
| `auto_export` | `true` | Enable/disable auto-export |
| `auto_export_format` | `"html"` | Output format (`md`, `html`, or `both`) |
| `auto_export_debounce_ms` | `600000` | Quiet period before export fires (10 min) |

Environment overrides (take precedence over config):

| Env var | Description |
|---------|-------------|
| `OPENCODE_EXPORT_DISABLED` | `1` disables auto-export entirely |
| `OPENCODE_EXPORT_FORMAT` | Override output format |
| `OPENCODE_EXPORT_SCRIPT` | Override path to the export script |
| `OPENCODE_EXPORT_CONFIG` | Override path to the config file |
| `OPENCODE_EXPORT_DEBOUNCE_MS` | Override debounce in ms |

The plugin logs with service `opencode-export` (via the plugin log API, falling back to the server log), so it doesn't clutter the TUI. If you don't want auto-export, set `"auto_export": false` in the config or remove `~/.config/opencode/plugins/opencode-export.js`.

> The plugin targets the OpenCode 2 plugin API (default export with an `id` and `setup(ctx)`). OpenCode 1 is no longer supported by this file.

## Usage

### From the skill (inside OpenCode)

Ask OpenCode to export the current/latest session, or invoke the skill explicitly — OpenCode will load `opencode-export` and run the script:

```
Export my latest session
```

### Manual CLI

```bash
# Export the most recent session (default)
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --latest

# Export a specific session by id (exact or substring)
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --session ses_0ee115526ffe

# Export all sessions (cap with --limit)
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --all --limit 10

# Export today's sessions only
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --since today

# Filter by project directory substring
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --project wireless

# Generate a sessions_index.md alongside the exports
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --all --index

# Just list available sessions
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --list
```

### Options

| Flag | Description | Default |
|------|-------------|---------|
| `--latest` | Export the most recent session | default if nothing else is given |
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

### Output location

Default: `<cwd>/artifacts/conversations/opencode/`
File name: `YYYYMMDDTHHMMSSZ_<short_session_id>.<md|html>`

Set `central_export_location` in the config to write to a shared folder instead.

## Configuration

Edit `~/.config/opencode/conversation-export-config.json` to customize:

```json
{
  "user_name": "You",
  "assistant_name": "OpenCode",
  "theme": "auto",
  "include_reasoning": false,
  "generate_summary": true,
  "show_statistics": true,
  "show_model": true,
  "show_cost": true
}
```

### Available themes

`auto`, `dark`, `light`, `github-dark`, `github-light`, `solarized-dark`, `solarized-light`, `monokai`, `dracula`, `nord`

### Custom colors

Override any theme color:

```json
{
  "theme": "dark",
  "custom_colors": {
    "bg_color": "#000000",
    "accent": "#ff6b6b",
    "user_bg": "#1a365d"
  }
}
```

See the [main README](../README.md) for full configuration options.

## How it works

OpenCode stores data in a SQLite database at `~/.local/share/opencode/opencode.db` in one of two formats. The script reads both and lists each session once.

OpenCode 2: `session_v2` (metadata), `session_message` (one row per message) and `session_part` (assistant text, reasoning and tool calls).

OpenCode 1:

- `session` — top-level conversation metadata (id, title, directory, `tokens_*`, `cost`, `model` JSON, timestamps)
- `message` — per-turn row; `data` JSON holds `role`, `agent`, `modelID`, `path.cwd`, `tokens`, etc.
- `part` — individual pieces of a message; `data` JSON holds a typed payload:
  - `text` — message text
  - `reasoning` — thinking/reasoning text (shown when `include_reasoning: true`)
  - `tool` — tool call with `state.status`, `state.input`, `state.output`, `state.title`
  - `patch` — file-change summary with `hash` and `files`
  - `step-start` / `step-finish` — step boundaries with per-step tokens and cost

The script opens the database read-only (`mode=ro` URI), so it is safe to export while an OpenCode session is still running.

## Uninstall

```bash
./uninstall.sh
```

Config is preserved at `~/.config/opencode/conversation-export-config.json` — remove it manually if you no longer need it.

## Requirements

- Python 3.7+ (with SQLite JSON1 support — standard on modern Python builds)
- OpenCode (for the database to export from)
