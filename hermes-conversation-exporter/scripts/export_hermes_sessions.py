#!/usr/bin/env python3
"""
Hermes Conversation Exporter
Exports Hermes Agent JSONL sessions to self-contained HTML files with
dark/light theme support, collapsible tool calls, reasoning blocks,
and session statistics pulled from state.db.

Usage:
    hermes-export                          # Export all sessions
    hermes-export --since today            # Export today's sessions only
    hermes-export --since 2026-02-10       # Export since date
    hermes-export --platform telegram      # Export Telegram sessions only
    hermes-export --session 20260516_191406_51a79d  # Export specific session
    hermes-export --profile work           # Export from a named profile
"""

import argparse
import glob
import html as html_mod
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_HERMES_HOME = Path.home() / ".hermes"
DEFAULT_EXPORT_DIR = Path.home() / "hermes-export"
DEFAULT_CONFIG_PATH = Path.home() / ".hermes" / "conversation-export-config.json"

THEMES = {
    "auto": {
        "bg": "#1a1b26", "fg": "#c0caf5", "user_bg": "#24283b", "asst_bg": "#1a1b26",
        "accent": "#7aa2f7", "border": "#3b4261", "tool_bg": "#16161e",
        "reasoning_bg": "#1f2335", "code_bg": "#0d0d0d", "green": "#9ece6a",
    },
    "dark": {
        "bg": "#1a1b26", "fg": "#c0caf5", "user_bg": "#24283b", "asst_bg": "#1a1b26",
        "accent": "#7aa2f7", "border": "#3b4261", "tool_bg": "#16161e",
        "reasoning_bg": "#1f2335", "code_bg": "#0d0d0d", "green": "#9ece6a",
    },
    "light": {
        "bg": "#ffffff", "fg": "#24283b", "user_bg": "#f0f0f5", "asst_bg": "#ffffff",
        "accent": "#2e7de9", "border": "#ddd", "tool_bg": "#f6f8fa",
        "reasoning_bg": "#f0f0f5", "code_bg": "#f6f8fa", "green": "#2e7d32",
    },
    "github-dark": {
        "bg": "#0d1117", "fg": "#e6edf3", "user_bg": "#161b22", "asst_bg": "#0d1117",
        "accent": "#58a6ff", "border": "#30363d", "tool_bg": "#161b22",
        "reasoning_bg": "#1c2128", "code_bg": "#161b22", "green": "#3fb950",
    },
    "github-light": {
        "bg": "#ffffff", "fg": "#24292f", "user_bg": "#f6f8fa", "asst_bg": "#ffffff",
        "accent": "#0969da", "border": "#d0d7de", "tool_bg": "#f6f8fa",
        "reasoning_bg": "#f6f8fa", "code_bg": "#f6f8fa", "green": "#1a7f37",
    },
    "solarized-dark": {
        "bg": "#002b36", "fg": "#93a1a1", "user_bg": "#073642", "asst_bg": "#002b36",
        "accent": "#268bd2", "border": "#586e75", "tool_bg": "#073642",
        "reasoning_bg": "#073642", "code_bg": "#073642", "green": "#859900",
    },
    "solarized-light": {
        "bg": "#fdf6e3", "fg": "#657b83", "user_bg": "#eee8d5", "asst_bg": "#fdf6e3",
        "accent": "#268bd2", "border": "#93a1a1", "tool_bg": "#eee8d5",
        "reasoning_bg": "#eee8d5", "code_bg": "#eee8d5", "green": "#859900",
    },
    "monokai": {
        "bg": "#272822", "fg": "#f8f8f2", "user_bg": "#3e3d32", "asst_bg": "#272822",
        "accent": "#a6e22e", "border": "#75715e", "tool_bg": "#3e3d32",
        "reasoning_bg": "#3e3d32", "code_bg": "#1e1e18", "green": "#a6e22e",
    },
    "dracula": {
        "bg": "#282a36", "fg": "#f8f8f2", "user_bg": "#383a59", "asst_bg": "#282a36",
        "accent": "#bd93f9", "border": "#44475a", "tool_bg": "#383a59",
        "reasoning_bg": "#383a59", "code_bg": "#21222c", "green": "#50fa7b",
    },
    "nord": {
        "bg": "#2e3440", "fg": "#d8dee9", "user_bg": "#3b4252", "asst_bg": "#2e3440",
        "accent": "#88c0d0", "border": "#434c5e", "tool_bg": "#3b4252",
        "reasoning_bg": "#3b4252", "code_bg": "#292e39", "green": "#a3be8c",
    },
}


def load_config(config_path):
    """Load configuration with defaults."""
    defaults = {
        "user_name": "You",
        "assistant_name": "Hermes",
        "user_emoji": "👤",
        "assistant_emoji": "🤖",
        "theme": "auto",
        "generate_summary": True,
        "show_statistics": True,
        "include_reasoning": True,
        "include_tool_results": True,
        "max_tool_result_length": 2000,
        "max_tool_input_length": 1000,
        "central_export_location": str(DEFAULT_EXPORT_DIR),
    }
    if config_path and Path(config_path).exists():
        try:
            with open(config_path) as f:
                user_config = json.load(f)
            defaults.update(user_config)
        except (json.JSONDecodeError, IOError):
            pass
    return defaults


def get_hermes_home(profile=None):
    """Get the Hermes home directory, optionally for a named profile."""
    if profile:
        return Path.home() / ".hermes" / "profiles" / profile
    env_home = os.environ.get("HERMES_HOME")
    if env_home:
        return Path(env_home)
    return DEFAULT_HERMES_HOME


def get_sessions_dir(hermes_home):
    """Get the sessions directory for a Hermes home."""
    return hermes_home / "sessions"


def get_state_db(hermes_home):
    """Get the state.db path for a Hermes home."""
    return hermes_home / "state.db"


def load_session_metadata(hermes_home):
    """Load session metadata from the SQLite state database."""
    db_path = get_state_db(hermes_home)
    metadata = {}
    if not db_path.exists():
        return metadata
    try:
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute("""
            SELECT id, source, model, title, started_at, ended_at,
                   message_count, tool_call_count,
                   input_tokens, output_tokens, reasoning_tokens,
                   estimated_cost_usd
            FROM sessions
        """)
        for row in cur.fetchall():
            metadata[row["id"]] = dict(row)
        conn.close()
    except sqlite3.Error:
        pass
    return metadata


def ts_to_str(ts):
    """Convert a timestamp (ISO string or Unix float) to a readable string."""
    if not ts:
        return "unknown"
    try:
        if isinstance(ts, (int, float)):
            return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
        # ISO string
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return str(ts)


def ts_to_unix(ts):
    """Convert a timestamp (ISO string or Unix float) to Unix timestamp."""
    if not ts:
        return None
    try:
        if isinstance(ts, (int, float)):
            return float(ts)
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return dt.timestamp()
    except (ValueError, TypeError):
        return None


def parse_hermes_session(filepath):
    """Parse a Hermes JSONL session file into a structured message list."""
    messages = []
    session_id = Path(filepath).stem
    meta = {}
    first_ts = None
    last_ts = None

    with open(filepath) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue

            role = entry.get("role", "")
            ts = entry.get("timestamp", "")
            ts_unix = ts_to_unix(ts)

            if ts_unix:
                if first_ts is None:
                    first_ts = ts_unix
                last_ts = ts_unix

            if role == "session_meta":
                meta["model"] = entry.get("model", "")
                meta["platform"] = entry.get("platform", "")
                meta["tools"] = entry.get("tools", "")
                if ts:
                    meta["first_timestamp"] = ts
                continue

            if role not in ("user", "assistant", "tool"):
                continue

            msg = {"role": role, "timestamp": ts, "timestamp_unix": ts_unix}

            if role == "user":
                content = entry.get("content", "")
                if isinstance(content, list):
                    # Extract text from content parts
                    text_parts = []
                    for part in content:
                        if isinstance(part, dict) and part.get("type") == "text":
                            text_parts.append(part.get("text", ""))
                        elif isinstance(part, str):
                            text_parts.append(part)
                    content = "\n".join(text_parts)
                msg["content"] = str(content) if content else ""

            elif role == "assistant":
                msg["content"] = entry.get("content", "") or ""
                msg["tool_calls"] = entry.get("tool_calls", [])
                msg["finish_reason"] = entry.get("finish_reason", "")
                msg["model"] = entry.get("model", "")
                msg["reasoning"] = entry.get("reasoning", "") or entry.get("reasoning_content", "")

            elif role == "tool":
                msg["content"] = str(entry.get("content", ""))
                msg["tool_call_id"] = entry.get("tool_call_id", "")
                msg["tool_name"] = entry.get("tool_name", "")

            messages.append(msg)

    return {
        "session_id": session_id,
        "meta": meta,
        "messages": messages,
        "first_timestamp": first_ts,
        "last_timestamp": last_ts,
    }


def generate_summary(messages, max_words=30):
    """Generate a brief summary from the first user message and keywords."""
    user_msgs = [m for m in messages if m["role"] == "user"]
    if not user_msgs:
        return "No user messages"

    first = user_msgs[0].get("content", "")
    # Clean up and truncate
    first = re.sub(r"\s+", " ", first).strip()
    if len(first) > 200:
        first = first[:200] + "..."
    return first


def fmt_tokens(n):
    """Format a token count with k/M suffixes."""
    if n is None:
        return "—"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


def fmt_duration(seconds):
    """Format seconds into a human-readable duration."""
    if not seconds or seconds < 0:
        return "—"
    if seconds < 60:
        return f"{int(seconds)}s"
    if seconds < 3600:
        return f"{int(seconds // 60)}m {int(seconds % 60)}s"
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    return f"{h}h {m}m"


def render_tool_calls(tool_calls, max_input_len):
    """Render tool calls as collapsible HTML."""
    if not tool_calls:
        return ""
    parts = []
    for tc in tool_calls:
        func = tc.get("function", {})
        name = func.get("name", "unknown")
        args_raw = func.get("arguments", "{}")
        try:
            args = json.loads(args_raw) if isinstance(args_raw, str) else args_raw
            args_str = json.dumps(args, indent=2)
        except (json.JSONDecodeError, TypeError):
            args_str = str(args_raw)
        if len(args_str) > max_input_len:
            args_str = args_str[:max_input_len] + "\n...[truncated]"
        escaped = html_mod.escape(args_str)
        parts.append(
            f'<details class="tool-call"><summary>🔧 {html_mod.escape(name)}()</summary>'
            f'<pre class="tool-args">{escaped}</pre></details>'
        )
    return "\n".join(parts)


def render_tool_result(content, max_len):
    """Render a tool result as collapsible HTML."""
    if not content:
        return ""
    display = content[:max_len]
    if len(content) > max_len:
        display += "\n...[truncated]"
    escaped = html_mod.escape(display)
    return (
        f'<details class="tool-result"><summary>📤 Result</summary>'
        f'<pre class="tool-output">{escaped}</pre></details>'
    )


def render_reasoning(reasoning_text):
    """Render reasoning/thinking as a collapsible block."""
    if not reasoning_text:
        return ""
    escaped = html_mod.escape(reasoning_text).replace("\n", "<br>")
    return (
        f'<details class="reasoning"><summary>🧠 Reasoning</summary>'
        f'<div class="reasoning-content">{escaped}</div></details>'
    )


def render_markdown_basic(text):
    """Minimal markdown rendering: code blocks, inline code, bold, links."""
    # Escape HTML first
    text = html_mod.escape(text)

    # Code blocks
    text = re.sub(
        r"```(\w*)\n(.*?)```",
        lambda m: f'<pre class="code-block">{html_mod.escape(m.group(2))}</pre>',
        text,
        flags=re.DOTALL,
    )

    # Inline code
    text = re.sub(r"`([^`]+)`", r'<code class="inline-code">\1</code>', text)

    # Bold
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)

    # Italic
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)

    # Links [text](url)
    text = re.sub(
        r"\[([^\]]+)\]\((https?://[^\s)]+)\)",
        r'<a href="\2" target="_blank">\1</a>',
        text,
    )

    # Headers
    text = re.sub(r"^### (.+)$", r"<h4>\1</h4>", text, flags=re.MULTILINE)
    text = re.sub(r"^## (.+)$", r"<h3>\1</h3>", text, flags=re.MULTILINE)
    text = re.sub(r"^# (.+)$", r"<h2>\1</h2>", text, flags=re.MULTILINE)

    # Line breaks
    text = text.replace("\n", "<br>\n")

    return text


def write_html(session_data, output_path, config, db_meta=None):
    """Write a self-contained HTML export for a session."""
    theme_name = config.get("theme", "auto")
    theme = THEMES.get(theme_name, THEMES["auto"])

    sid = session_data["session_id"]
    meta = session_data["meta"]
    messages = session_data["messages"]

    if not messages:
        return False

    # Merge DB metadata if available
    if db_meta:
        if db_meta.get("title"):
            meta["title"] = db_meta["title"]
        if db_meta.get("source"):
            meta["platform"] = db_meta["source"]
        if db_meta.get("model") and not meta.get("model"):
            meta["model"] = db_meta["model"]

    title = meta.get("title", "")
    platform = meta.get("platform", "cli")
    model = meta.get("model", "")

    # Stats
    user_count = sum(1 for m in messages if m["role"] == "user")
    asst_count = sum(1 for m in messages if m["role"] == "assistant")
    tool_count = sum(1 for m in messages if m["role"] == "tool")

    # Token stats from DB
    input_tokens = db_meta.get("input_tokens") if db_meta else None
    output_tokens = db_meta.get("output_tokens") if db_meta else None
    reasoning_tokens = db_meta.get("reasoning_tokens") if db_meta else None
    cost = db_meta.get("estimated_cost_usd") if db_meta else None

    # Duration
    first_ts = session_data.get("first_timestamp")
    last_ts = session_data.get("last_timestamp")
    duration = (last_ts - first_ts) if (first_ts and last_ts) else None

    # Summary
    summary = generate_summary(messages) if config.get("generate_summary", True) else ""

    # Display names
    user_name = config.get("user_name", "You")
    asst_name = config.get("assistant_name", "Hermes")
    user_emoji = config.get("user_emoji", "👤")
    asst_emoji = config.get("assistant_emoji", "🤖")

    max_tool_result = config.get("max_tool_result_length", 2000)
    max_tool_input = config.get("max_tool_input_length", 1000)
    include_reasoning = config.get("include_reasoning", True)
    include_tool_results = config.get("include_tool_results", True)

    # Build tool_call_id → name mapping for linking results
    tc_name_map = {}
    for m in messages:
        if m["role"] == "assistant" and m.get("tool_calls"):
            for tc in m["tool_calls"]:
                tc_id = tc.get("id") or tc.get("call_id")
                func = tc.get("function", {})
                if tc_id:
                    tc_name_map[tc_id] = func.get("name", "tool")

    # Render messages
    msg_html = []
    for msg in messages:
        role = msg["role"]
        ts = msg.get("timestamp", "")

        ts_span = ""
        if ts:
            ts_str = ts_to_str(ts)
            ts_span = '<span class="timestamp">' + ts_str + '</span>'

        if role == "user":
            content = msg.get("content", "")
            rendered = render_markdown_basic(content)
            msg_html.append(
                f'<div class="message user">\n'
                f'  <div class="role">{user_emoji} {html_mod.escape(user_name)} {ts_span}</div>\n'
                f'  <div class="content">{rendered}</div>\n'
                f"</div>"
            )

        elif role == "assistant":
            content = msg.get("content", "")
            tool_calls = msg.get("tool_calls", [])
            reasoning = msg.get("reasoning", "")
            msg_model = msg.get("model", model)

            model_badge = ""
            if msg_model:
                model_badge = '<span class="model-badge">' + html_mod.escape(msg_model) + '</span>'

            parts = []
            if content:
                parts.append(render_markdown_basic(content))
            if include_reasoning and reasoning:
                parts.append(render_reasoning(reasoning))
            if tool_calls:
                parts.append(render_tool_calls(tool_calls, max_tool_input))

            content_html = "\n".join(parts)
            msg_html.append(
                f'<div class="message assistant">\n'
                f'  <div class="role">{asst_emoji} {html_mod.escape(asst_name)} {model_badge} {ts_span}</div>\n'
                f'  <div class="content">{content_html}</div>\n'
                f"</div>"
            )

        elif role == "tool" and include_tool_results:
            content = msg.get("content", "")
            tc_id = msg.get("tool_call_id", "")
            tool_name = tc_name_map.get(tc_id, msg.get("tool_name", "tool"))
            result_html = render_tool_result(content, max_tool_result)
            if result_html:
                msg_html.append(
                    f'<div class="message tool">\n'
                    f'  <div class="role">📤 {html_mod.escape(tool_name)} {ts_span}</div>\n'
                    f'  <div class="content">{result_html}</div>\n'
                    f"</div>"
                )

    # Stats bar
    stats_parts = [f"Session: <code>{sid}</code>"]
    if platform:
        platform_badge = f'<span class="badge platform-badge">{html_mod.escape(platform)}</span>'
        stats_parts.append(platform_badge)
    if first_ts:
        stats_parts.append(f"Started: {ts_to_str(first_ts)}")
    stats_parts.append(f"{user_count} user + {asst_count} assistant + {tool_count} tool messages")
    if duration:
        stats_parts.append(f"Duration: {fmt_duration(duration)}")
    stats_html = " | ".join(str(p) for p in stats_parts)

    # Token stats bar
    token_html = ""
    if config.get("show_statistics", True) and (input_tokens or output_tokens):
        token_parts = []
        if input_tokens:
            token_parts.append(f"Input: {fmt_tokens(input_tokens)}")
        if output_tokens:
            token_parts.append(f"Output: {fmt_tokens(output_tokens)}")
        if reasoning_tokens:
            token_parts.append(f"Reasoning: {fmt_tokens(reasoning_tokens)}")
        if cost is not None and cost > 0:
            token_parts.append(f"Cost: ${cost:.4f}")
        token_html = f'<div class="token-stats">{" | ".join(token_parts)}</div>'

    # Theme toggle CSS
    light_override = ""
    if theme_name == "auto":
        light_override = """
@media (prefers-color-scheme: light) {
  :root {
    --bg: #fff; --fg: #24283b; --user-bg: #f0f0f5; --asst-bg: #fff;
    --accent: #2e7de9; --border: #ddd; --tool-bg: #f6f8fa;
    --reasoning-bg: #f0f0f5; --code-bg: #f6f8fa; --green: #2e7d32;
  }
}"""

    display_title = title if title else (summary[:60] + "…" if len(summary) > 60 else summary)

    subtitle_html = ""
    if summary and summary != display_title:
        subtitle_html = '<div class="subtitle">' + html_mod.escape(summary) + '</div>'

    msg_html_joined = "\n".join(msg_html)

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Hermes — {html_mod.escape(display_title)}</title>
<style>
:root {{
  --bg: {theme["bg"]}; --fg: {theme["fg"]}; --user-bg: {theme["user_bg"]};
  --asst-bg: {theme["asst_bg"]}; --accent: {theme["accent"]};
  --border: {theme["border"]}; --tool-bg: {theme["tool_bg"]};
  --reasoning-bg: {theme["reasoning_bg"]}; --code-bg: {theme["code_bg"]};
  --green: {theme["green"]};
}}
{light_override}
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  background: var(--bg); color: var(--fg); line-height: 1.7;
  padding: 2rem; max-width: 960px; margin: 0 auto;
}}
.header {{ border-bottom: 2px solid var(--accent); padding-bottom: 1rem; margin-bottom: 1.5rem; }}
.header h1 {{ color: var(--accent); font-size: 1.5rem; margin-bottom: 0.3rem; }}
.header .subtitle {{ font-size: 0.95rem; color: var(--fg); opacity: 0.85; margin-bottom: 0.5rem; }}
.stats {{ color: var(--fg); opacity: 0.6; font-size: 0.85rem; }}
.badge {{ display: inline-block; padding: 0.1rem 0.5rem; border-radius: 4px; font-size: 0.75rem; font-weight: 600; }}
.platform-badge {{ background: var(--accent); color: var(--bg); }}
.token-stats {{
  background: var(--tool-bg); padding: 0.5rem 1rem; border-radius: 6px;
  font-size: 0.8rem; color: var(--fg); opacity: 0.7; margin-top: 0.5rem;
  border: 1px solid var(--border);
}}
.message {{
  padding: 1rem; margin: 0.5rem 0; border-radius: 8px;
  border-left: 3px solid transparent;
}}
.message.user {{ background: var(--user-bg); border-left-color: var(--accent); }}
.message.assistant {{ background: var(--asst-bg); border-left-color: var(--green); }}
.message.tool {{ background: var(--tool-bg); border-left-color: var(--border); margin-left: 2rem; }}
.role {{ font-weight: 600; font-size: 0.85rem; margin-bottom: 0.3rem; color: var(--accent); }}
.assistant .role {{ color: var(--green); }}
.tool .role {{ color: var(--fg); opacity: 0.6; font-size: 0.8rem; }}
.timestamp {{ float: right; font-weight: normal; font-size: 0.75rem; opacity: 0.5; }}
.model-badge {{
  display: inline-block; margin-left: 0.5rem; padding: 0.05rem 0.4rem;
  border-radius: 3px; font-size: 0.7rem; font-weight: 500;
  background: var(--tool-bg); border: 1px solid var(--border);
}}
.content {{ font-size: 0.95rem; white-space: normal; word-wrap: break-word; }}
.content br {{ line-height: 0; }}
code.inline-code {{
  background: var(--code-bg); padding: 0.1rem 0.3rem; border-radius: 3px;
  font-family: 'SF Mono', 'Fira Code', 'Cascadia Code', monospace; font-size: 0.85em;
}}
pre.code-block {{
  background: var(--code-bg); padding: 0.8rem; border-radius: 6px;
  overflow-x: auto; font-size: 0.85rem; margin: 0.5rem 0;
  font-family: 'SF Mono', 'Fira Code', 'Cascadia Code', monospace;
}}
details {{ margin-top: 0.5rem; }}
summary {{ cursor: pointer; color: var(--accent); font-size: 0.85rem; user-select: none; }}
summary:hover {{ text-decoration: underline; }}
pre.tool-args, pre.tool-output {{
  background: var(--code-bg); padding: 0.5rem; border-radius: 4px;
  overflow-x: auto; font-size: 0.8rem; margin-top: 0.3rem;
  font-family: 'SF Mono', 'Fira Code', 'Cascadia Code', monospace;
  white-space: pre-wrap; word-wrap: break-word;
}}
.reasoning-content {{
  background: var(--reasoning-bg); padding: 0.8rem; border-radius: 6px;
  font-size: 0.85rem; opacity: 0.75; margin-top: 0.3rem;
}}
.reasoning summary {{ color: var(--fg); opacity: 0.5; }}
a {{ color: var(--accent); }}
h2, h3, h4 {{ margin: 0.5rem 0; color: var(--accent); }}
@media print {{
  details {{ display: block !important; }}
  summary {{ display: none; }}
  .message {{ break-inside: avoid; }}
}}
</style>
</head>
<body>
<div class="header">
  <h1>{asst_emoji} {html_mod.escape(asst_name)} — {html_mod.escape(display_title)}</h1>
  {subtitle_html}
  <div class="stats">{stats_html}</div>
  {token_html}
</div>
{msg_html_joined}
</body>
</html>"""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        f.write(html_content)
    return True


def write_session_index(export_dir, sessions_info):
    """Write an index file listing all exported sessions."""
    index_path = export_dir / "sessions_index.md"
    with open(index_path, "w") as f:
        f.write("# Hermes Exported Sessions Index\n\n")
        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write(f"Total sessions: {len(sessions_info)}\n\n")
        f.write("| Session ID | Title | Platform | Messages | Date |\n")
        f.write("|------------|-------|----------|----------|------|\n")
        for s in sorted(sessions_info, key=lambda x: x.get("date", ""), reverse=True):
            sid = s.get("id", "")
            title = s.get("title", "")[:50]
            platform = s.get("platform", "")
            count = s.get("message_count", "")
            date = s.get("date", "")
            f.write(f"| {sid} | {title} | {platform} | {count} | {date} |\n")
    return index_path


def main():
    parser = argparse.ArgumentParser(
        description="Export Hermes Agent conversations to HTML"
    )
    parser.add_argument(
        "--since", help="Export sessions modified since date (YYYY-MM-DD or 'today')"
    )
    parser.add_argument(
        "--platform", help="Filter by platform (cli, telegram, discord, slack, etc.)"
    )
    parser.add_argument(
        "--session", help="Export a specific session by ID"
    )
    parser.add_argument(
        "--profile", help="Hermes profile name (default: default profile)"
    )
    parser.add_argument(
        "--output", help="Output directory", default=str(DEFAULT_EXPORT_DIR)
    )
    parser.add_argument(
        "--config", help="Config file path", default=str(DEFAULT_CONFIG_PATH)
    )
    parser.add_argument(
        "--index", help="Generate a sessions index file", action="store_true"
    )
    args = parser.parse_args()

    export_dir = Path(args.output)
    export_dir.mkdir(parents=True, exist_ok=True)

    config = load_config(args.config)
    # Override output location from config if set
    if config.get("central_export_location") and args.output == str(DEFAULT_EXPORT_DIR):
        export_dir = Path(os.path.expanduser(config["central_export_location"]))
        export_dir.mkdir(parents=True, exist_ok=True)

    hermes_home = get_hermes_home(args.profile)
    sessions_dir = get_sessions_dir(hermes_home)

    if not sessions_dir.exists():
        print(f"❌ Sessions directory not found: {sessions_dir}", file=sys.stderr)
        sys.exit(1)

    # Load metadata from SQLite
    db_meta = load_session_metadata(hermes_home)
    if db_meta:
        print(f"📊 Loaded metadata for {len(db_meta)} sessions from state.db")

    # Date filter
    since_dt = None
    if args.since:
        if args.since == "today":
            since_dt = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        else:
            since_dt = datetime.fromisoformat(args.since)

    # Find session files
    session_files = sorted(sessions_dir.glob("*.jsonl"))

    # Filter by session ID
    if args.session:
        session_files = [f for f in session_files if args.session in f.stem]

    # Filter by date
    if since_dt:
        session_files = [
            f for f in session_files
            if datetime.fromtimestamp(os.path.getmtime(f)) >= since_dt
        ]

    # Filter by platform
    if args.platform:
        filtered = []
        for f in session_files:
            sid = f.stem
            meta = db_meta.get(sid, {})
            if meta.get("source", "").lower() == args.platform.lower():
                filtered.append(f)
        session_files = filtered

    print(f"📦 Exporting {len(session_files)} sessions to {export_dir}")

    exported = 0
    sessions_info = []

    for filepath in session_files:
        session_data = parse_hermes_session(filepath)
        if not session_data["messages"]:
            continue

        sid = session_data["session_id"]
        meta = db_meta.get(sid, {})
        platform = meta.get("source") or session_data["meta"].get("platform", "cli")

        # Organize by platform subdirectory
        out_subdir = export_dir / platform
        out_path = out_subdir / f"{sid}.html"

        if write_html(session_data, out_path, config, db_meta=meta):
            title = meta.get("title") or generate_summary(session_data["messages"])
            sessions_info.append({
                "id": sid,
                "title": title,
                "platform": platform,
                "message_count": meta.get("message_count", len(session_data["messages"])),
                "date": ts_to_str(session_data.get("first_timestamp")),
            })
            short_title = title[:40] + "…" if len(title) > 40 else title
            print(f"  ✅ {platform}/{sid} — {short_title}")
            exported += 1

    # Generate index
    if args.index and sessions_info:
        index_path = write_session_index(export_dir, sessions_info)
        print(f"\n📋 Index written to {index_path}")

    print(f"\n✅ Exported {exported} sessions to {export_dir}")


if __name__ == "__main__":
    main()
