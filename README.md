# AI Conversation Exporters

A collection of tools to export conversations from AI coding assistants to beautiful, readable HTML files with syntax highlighting, collapsible tool details, and session statistics.

## Supported Platforms

| Tool | AI Assistant | Export Method |
|------|--------------|---------------|
| [Claude Conversation Exporter](./claude-conversation-exporter/) | Claude Code CLI | **Automatic** (SessionEnd hook) + Manual |
| [Codex Conversation Exporter](./codex-conversation-exporter/) | OpenAI Codex CLI | **Manual** (skill/CLI) |
| [OpenCode Conversation Exporter](./opencode-conversation-exporter/) | OpenCode | **Automatic** (session.idle plugin, debounced) + Manual |
| [OpenClaw Conversation Exporter](./openclaw-conversation-exporter/) | OpenClaw Agents | **Manual** + Cron automation |
| [Hermes Conversation Exporter](./hermes-conversation-exporter/) | Hermes Agent | **Manual** + Cron automation |

### Feature Comparison

| Feature | Claude | Codex | OpenCode | OpenClaw | Hermes |
|---------|:------:|:-----:|:--------:|:--------:|:------:|
| Auto-export on session end | Yes | - | Debounced | Cron | Cron |
| Manual export command | `/export-conversation` | `$codex-export` | `opencode-export` | `openclaw-export` | `hermes-export` |
| Batch export all sessions | Yes | - | Yes | Yes | Yes |
| Output formats | HTML | MD, HTML, or both | MD, HTML, or both | HTML | HTML |
| Multi-agent support | - | - | - | Yes | Yes (profiles) |
| Session resumption tracking | Yes | - | - | - | - |
| Session index file | Yes | - | Yes | - | Yes |
| Token usage statistics | Yes | Yes | Yes | Yes | Yes |
| Reasoning/thinking blocks | - | - | Yes | - | Yes |
| Cost tracking | - | - | Yes | - | Yes |
| 10 built-in themes | Yes | Yes | Yes | Auto dark/light | Yes |

## Features

Both exporters share a consistent feature set:

- **Beautiful HTML exports** with syntax highlighting and responsive design
- **10 built-in themes** - Auto, Dark, Light, Solarized, Monokai, Dracula, Nord, GitHub
- **Dark/Light toggle** - Switch themes with one click (preference saved in browser)
- **Auto-generated summaries** - Intelligent conversation summarization from keywords
- **Session statistics** - Duration, message counts, token usage, tool breakdown
- **Per-message token stats** - See input/output tokens on each assistant response
- **Collapsible tool sections** - See what tools were used without clutter
- **Print-friendly** - Clean output when printing (hides interactive elements)
- **25+ configuration options** - Names, labels, emojis, colors, typography, and more
- **Central or per-project exports** - Choose where to store conversations

### Claude-Specific Features

- **Session deduplication** - Updates existing exports instead of creating duplicates
- **Session continuity** - Preserves original creation date when resuming sessions
- **Batch export** - Export all historical sessions with filtering options
- **Session index** - Maintains `sessions_index.md` for easy browsing

## Quick Start

### Claude Code CLI

```bash
cd claude-conversation-exporter
./install.sh
```

Conversations **auto-export** when you exit Claude Code (`Ctrl+C`, `/exit`). You can also manually export anytime with `/export-conversation`.

**Batch export** all historical sessions:

```bash
python claude-conversation-exporter/export-all-sessions.py --list        # List sessions
python claude-conversation-exporter/export-all-sessions.py --skip-existing  # Export new only
```

### OpenAI Codex CLI

```bash
cd codex-conversation-exporter
./install.sh
```

**Manual export only** - use the skill in Codex:

```
$codex-export
```

Or run directly from CLI:

```bash
python3 ~/.codex/skills/codex-export/scripts/export_codex_session.py --latest
```

Options: `--format md|html|both`, `--output <dir>`, `--session <id|path>`

### OpenCode

```bash
cd opencode-conversation-exporter
./install.sh
```

**Manual export only** - ask OpenCode to export the current session, or run directly from CLI:

```bash
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --latest
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --session <id>
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --all --limit 10
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --since today
python3 ~/.config/opencode/skills/opencode-export/scripts/export_opencode_session.py --index
```

Options: `--latest`, `--session <id>`, `--all`, `--since <date|today>`, `--project <substring>`, `--limit <n>`, `--index`, `--format md|html|both`, `--output <dir>`, `--db <path>`

### Hermes Agent

```bash
cd hermes-conversation-exporter
./install.sh
```

**Manual export** - run from CLI:

```bash
hermes-export                          # Export all sessions
hermes-export --since today            # Export today's sessions
hermes-export --platform telegram      # Export Telegram sessions only
hermes-export --session <session-id>   # Export a specific session
hermes-export --index                  # Generate sessions index
```

Options: `--since <date|today>`, `--platform <name>`, `--session <id>`, `--profile <name>`, `--output <dir>`, `--index`

## Configuration

Both tools use JSON configuration files for customization:

| Tool | Config Location |
|------|-----------------|
| Claude | `~/.claude/conversation-export-config.json` |
| Codex | `~/.codex/conversation-export-config.json` |
| OpenCode | `~/.config/opencode/conversation-export-config.json` |
| Hermes | `~/.hermes/conversation-export-config.json` |

### Example Configuration

```json
{
  "user_name": "You",
  "assistant_name": "Claude",
  "user_emoji": "👤",
  "assistant_emoji": "🤖",
  "theme": "auto",
  "generate_summary": true,
  "show_statistics": true,
  "central_export_location": null
}
```

### Available Themes

- `auto` - Adapts to system dark/light preference
- `dark` / `light` - Standard themes
- `github-dark` / `github-light` - GitHub-style
- `solarized-dark` / `solarized-light` - Solarized palette
- `monokai` - Monokai editor theme
- `dracula` - Dracula dark theme
- `nord` - Nord arctic palette

### Custom Colors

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

## Export Output

### Directory Structure

```
your-project/
└── artifacts/
    └── conversations/
        ├── sessions_index.md           # Index of all sessions (Claude only)
        └── b8d52f27_auth-feature.html  # Session export
```

### HTML Export Contents

Each export includes:
- Session metadata (ID, project, timestamps)
- Auto-generated summary
- Statistics (duration, messages, tokens, tools)
- Full conversation with collapsible tool details
- Theme toggle button

## Architecture

```
┌─────────────────┐     ┌──────────────┐     ┌─────────────────┐
│   AI CLI Tool   │────▶│  Hook/Skill  │────▶│  Export Script  │
│ (Claude/Codex)  │     │   Trigger    │     │    (Python)     │
└─────────────────┘     └──────────────┘     └─────────────────┘
                                                       │
                                                       ▼
                                              ┌─────────────────┐
                                              │   HTML Output   │
                                              │  with Themes    │
                                              └─────────────────┘
```

### Claude Exporter
- **Automatic**: SessionEnd hook triggers export on session close
- **Manual**: `/export-conversation` slash command
- Reads JSONL transcripts from `~/.claude/projects/`
- Maintains session index for easy browsing

### Codex Exporter
- **Manual only**: `$codex-export` skill or CLI script
- Reads JSONL transcripts from `~/.codex/sessions/`
- Supports multiple output formats (HTML, Markdown, or both)

### OpenCode Exporter
- **Manual only**: `opencode-export` skill or CLI script
- Reads the SQLite database at `~/.local/share/opencode/opencode.db` (read-only)
- Joins `session` / `message` / `part` tables; renders reasoning, tool, and patch parts
- Supports multiple output formats (HTML, Markdown, or both) and a sessions index

## Requirements

- Python 3.7+
- Bash shell
- Claude Code CLI, OpenAI Codex CLI, OpenCode, or Hermes Agent

## Uninstalling

### Claude

```bash
~/.claude/hooks/uninstall-conversation-exporter.sh
```

### Codex

```bash
cd codex-conversation-exporter
./uninstall.sh
```

### OpenCode

```bash
cd opencode-conversation-exporter
./uninstall.sh
```

## Contributing

Issues and PRs welcome! When contributing:

1. Test changes with both dark and light themes
2. Ensure print styles remain clean
3. Keep configuration options backward-compatible
4. Update documentation for new features

## License

MIT License - see [LICENSE](./claude-conversation-exporter/LICENSE)
