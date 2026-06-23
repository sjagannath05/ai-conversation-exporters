# Hermes Conversation Exporter

Export your [Hermes Agent](https://github.com/NousResearch/hermes-agent) conversations to beautiful, self-contained HTML files with dark/light theme support, collapsible tool calls, reasoning blocks, and session statistics.

![Hermes](https://img.shields.io/badge/Hermes-Agent-blue)

## Features

- **Self-contained HTML** — no external dependencies, open anywhere
- **Auto dark/light theme** — adapts to system preference with one-click toggle
- **10 built-in themes** — Auto, Dark, Light, GitHub Dark/Light, Solarized, Monokai, Dracula, Nord
- **Collapsible tool calls** — see tool usage with arguments and results without clutter
- **Reasoning blocks** — collapsible thinking/reasoning sections for models that support it
- **Session statistics** — message counts, token usage (input/output/reasoning), duration, cost
- **SQLite metadata enrichment** — pulls session titles, token counts, and costs from `state.db`
- **Platform filtering** — export all sessions or filter by platform (Telegram, Discord, Slack, CLI)
- **Profile support** — export from the default profile or any named Hermes profile
- **Session index** — generates a markdown index of all exported sessions
- **No dependencies** — pure Python 3, nothing to install

## Installation

```bash
cd hermes-conversation-exporter
./install.sh
```

This installs `hermes-export` to `~/.local/bin/`.

## Usage

```bash
# Export all sessions
hermes-export

# Export today's sessions only
hermes-export --since today

# Export since a specific date
hermes-export --since 2026-06-01

# Export sessions from a specific platform
hermes-export --platform telegram
hermes-export --platform discord
hermes-export --platform slack
hermes-export --platform cli

# Export a specific session by ID
hermes-export --session 20260516_191406_51a79d

# Export from a named Hermes profile
hermes-export --profile work

# Generate a sessions index file alongside exports
hermes-export --index

# Custom output directory
hermes-export --output ~/Documents/conversations

# Combine filters
hermes-export --since today --platform telegram --index
```

## Output

Sessions are exported to `~/hermes-export/{platform}/{session-id}.html`:

```
~/hermes-export/
├── cli/
│   └── 20260511_120435_83be70.html
├── telegram/
│   ├── 20260515_194018_e8c3be42.html
│   └── 20260516_191406_51a79d.html
├── slack/
│   └── 20260529_093353_d8023244.html
└── sessions_index.md
```

Each HTML file includes:
- Session metadata (title, session ID, platform, model, timestamps)
- Auto-generated summary from the first user message
- Token statistics (input, output, reasoning) and estimated cost
- Duration of the session
- Full conversation with user/assistant messages
- Collapsible reasoning/thinking blocks
- Collapsible tool call details with arguments and linked results
- Responsive dark/light theme

## How It Works

1. Reads Hermes JSONL session transcripts from `~/.hermes/sessions/*.jsonl`
2. Enriches with metadata from the SQLite index at `~/.hermes/state.db` (titles, token counts, costs, platform)
3. Parses the Hermes message format:
   - `session_meta` entries → session metadata (model, platform, tools)
   - `user` → user messages
   - `assistant` → assistant responses with optional `tool_calls` and `reasoning`
   - `tool` → tool results linked back to their calling assistant message
4. Generates self-contained HTML with embedded CSS and theme support
5. Organizes exports by platform subdirectory

## Configuration

Edit `~/.hermes/conversation-export-config.json`:

```json
{
  "user_name": "Your Name",
  "assistant_name": "Hermes",
  "user_emoji": "👤",
  "assistant_emoji": "🤖",
  "theme": "auto",
  "generate_summary": true,
  "show_statistics": true,
  "include_reasoning": true,
  "include_tool_results": true,
  "central_export_location": "~/hermes-export",
  "max_tool_result_length": 2000,
  "max_tool_input_length": 1000
}
```

### Available Themes

- `auto` — Adapts to system dark/light preference
- `dark` / `light` — Standard themes
- `github-dark` / `github-light` — GitHub-style
- `solarized-dark` / `solarized-light` — Solarized palette
- `monokai` — Monokai editor theme
- `dracula` — Dracula dark theme
- `nord` — Nord arctic palette

## Automation

### Hermes Cron (recommended)

Add a daily export job via Hermes:

```bash
hermes cron create "0 23 * * *" "Run hermes-export --since today --index"
```

### macOS launchd

```bash
# Create a launchd plist for daily exports at 11 PM
cat > ~/Library/LaunchAgents/com.hermes.export.plist << 'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>com.hermes.export</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/bin/python3</string>
        <string>~/.local/bin/hermes-export</string>
        <string>--since</string>
        <string>today</string>
    </array>
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key><integer>23</integer>
        <key>Minute</key><integer>0</integer>
    </dict>
</dict>
</plist>
EOF
launchctl load ~/Library/LaunchAgents/com.hermes.export.plist
```

## Hermes Skill

This exporter also works as a Hermes skill. See [SKILL.md](SKILL.md) for integration details.

## Requirements

- Python 3.7+
- Hermes Agent installed (sessions at `~/.hermes/sessions/`)

## License

MIT
