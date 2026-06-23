---
name: hermes-export
description: Export Hermes Agent conversations to beautiful HTML files with dark/light themes, syntax highlighting, reasoning blocks, and session statistics.
author: Jagannath S
version: 1.0.0
metadata:
  short-description: Export Hermes sessions to HTML
---

# Hermes Conversation Exporter

Export your Hermes Agent conversations to self-contained HTML files with dark/light theme support, collapsible tool calls, reasoning blocks, and session statistics.

## Quick Use

```bash
# Export all sessions
python3 <skill-dir>/scripts/export_hermes_sessions.py

# Export today's sessions only
python3 <skill-dir>/scripts/export_hermes_sessions.py --since today

# Export Telegram sessions only
python3 <skill-dir>/scripts/export_hermes_sessions.py --platform telegram

# Export a specific session
python3 <skill-dir>/scripts/export_hermes_sessions.py --session 20260516_191406_51a79d

# Export from a named profile
python3 <skill-dir>/scripts/export_hermes_sessions.py --profile work

# Generate sessions index alongside exports
python3 <skill-dir>/scripts/export_hermes_sessions.py --index
```

## Options

| Flag | Description | Default |
|------|-------------|---------|
| `--since` | Export sessions modified since date (`YYYY-MM-DD` or `today`) | All sessions |
| `--platform` | Filter by platform (`cli`, `telegram`, `discord`, `slack`) | All platforms |
| `--session` | Export a specific session by ID | All sessions |
| `--profile` | Hermes profile name | Default profile |
| `--output` | Output directory | `~/hermes-export` |
| `--index` | Generate a `sessions_index.md` file | Off |

## Output

- **Location**: `~/hermes-export/{platform}/{session-id}.html`
- **Format**: Self-contained HTML with embedded CSS
- **Theme**: Auto dark/light based on system preference (10 themes available)
- **Features**: Collapsible tool calls, reasoning blocks, message stats, token counts, cost

## Automation

Set up a daily cron job to export conversations automatically:

```bash
hermes cron create "0 23 * * *" "Run hermes-export --since today --index"
```

## Notes

- Parses Hermes native JSONL session format (`~/.hermes/sessions/*.jsonl`)
- Enriches exports with metadata from SQLite `state.db` (titles, tokens, costs)
- Each platform's sessions are organized in separate subdirectories
- Supports Hermes profiles (`--profile <name>`)
- No external dependencies — pure Python 3
