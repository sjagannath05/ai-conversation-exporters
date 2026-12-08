#!/usr/bin/env python3
"""
OpenCode Conversation Exporter
Export OpenCode sessions (from the SQLite database) to HTML and Markdown
with collapsible tool details, reasoning blocks, patch summaries, and
session statistics.

Subagent sessions are written to <main page name>_subagents/ and linked from
the main page.

OpenCode stores conversations in a SQLite database at
~/.local/share/opencode/opencode.db.

OpenCode 2 tables:
  - session_v2:      same metadata columns as session
  - session_message: one row per message, ordered by seq (type column: user |
                     assistant | synthetic | compaction | system | idle)
  - session_part:    assistant text | reasoning | tool. Messages migrated from
                     OpenCode 1 hold these inline in data.content instead.

OpenCode 1 tables:
  - session: top-level conversation metadata (id, title, directory,
    tokens_*, cost, model, time_created, time_updated, ...)
  - message: per-turn row (data JSON holds role, agent, model, path.cwd, ...)
  - part:    individual pieces of a message (data JSON holds a typed payload:
             text | reasoning | tool | step-start | step-finish | patch)

Usage:
    export_opencode_session.py --latest
    export_opencode_session.py --session <session-id>
    export_opencode_session.py --all
    export_opencode_session.py --since today
    export_opencode_session.py --index
    export_opencode_session.py --format md|html|both --output <dir>
"""

import argparse
import glob
import html
import json
import os
import re
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


# --------------------------------------------------------------------------
# Defaults
# --------------------------------------------------------------------------

DEFAULT_DB_PATH = Path.home() / ".local" / "share" / "opencode" / "opencode.db"
DEFAULT_CONFIG_PATH = Path.home() / ".config" / "opencode" / "conversation-export-config.json"

DEFAULT_CONFIG = {
    "user_name": "You",
    "assistant_name": "OpenCode",
    "user_emoji": "👤",
    "assistant_emoji": "🤖",
    "theme": "auto",
    "custom_colors": None,
    "font_size": "16px",
    "line_height": "1.75",
    "letter_spacing": "0.01em",
    "max_width": "920px",
    "padding": "24px",
    "central_export_location": None,
    "output_dir": "artifacts/conversations/opencode",
    "title_format": "{project_name} Conversations",
    "include_reasoning": False,
    "generate_summary": True,
    "show_session_id": True,
    "show_project_path": True,
    "show_timestamp": True,
    "show_summary": True,
    "show_statistics": True,
    "show_model": True,
    "show_cost": True,
    "max_tool_result_length": 1000,
    "max_tool_input_length": 500,
    "max_reasoning_length": 4000,
    "date_format": "%Y-%m-%d %H:%M:%S",
    "time_format": "%H:%M:%S",
}

STOP_WORDS = {
    "i", "me", "my", "we", "our", "you", "your", "the", "a", "an", "is", "are",
    "was", "were", "be", "been", "being", "have", "has", "had", "do", "does",
    "did", "will", "would", "could", "should", "may", "might", "must", "shall",
    "can", "to", "of", "in", "for", "on", "with", "at", "by", "from", "as",
    "into", "through", "during", "before", "after", "above", "below", "between",
    "under", "again", "further", "then", "once", "here", "there", "when", "where",
    "why", "how", "all", "each", "few", "more", "most", "other", "some", "such",
    "no", "nor", "not", "only", "own", "same", "so", "than", "too", "very",
    "just", "and", "but", "if", "or", "because", "as", "until", "while", "of",
    "this", "that", "these", "those", "am", "it", "its", "also", "about", "like",
    "want", "need", "please", "help", "make", "get", "let", "see", "look", "thing",
    "something", "anything", "everything", "nothing", "use", "using", "used",
}

THEMES = {
    "dark": {
        "bg_color": "#1e1e2e",
        "card_bg": "#1a1a2e",
        "user_bg": "#1a365d",
        "assistant_bg": "#1e1e2e",
        "text_color": "#f0f0f0",
        "text_muted": "#b8b8c8",
        "accent": "#f06292",
        "accent_soft": "#7c6bba",
        "border_color": "#3a3a5a",
        "code_bg": "#141422",
        "tool_bg": "#1a2535",
        "reasoning_bg": "#1c1c30",
        "patch_bg": "#15203a",
    },
    "light": {
        "bg_color": "#fafafa",
        "card_bg": "#ffffff",
        "user_bg": "#e8f4fc",
        "assistant_bg": "#ffffff",
        "text_color": "#2d2d2d",
        "text_muted": "#5a5a6a",
        "accent": "#2563eb",
        "accent_soft": "#7c3aed",
        "border_color": "#e2e2e8",
        "code_bg": "#f4f4f8",
        "tool_bg": "#f8f8fc",
        "reasoning_bg": "#f3f0ff",
        "patch_bg": "#eef6ff",
    },
    "solarized-dark": {
        "bg_color": "#002b36",
        "card_bg": "#073642",
        "user_bg": "#094552",
        "assistant_bg": "#073642",
        "text_color": "#839496",
        "text_muted": "#657b83",
        "accent": "#cb4b16",
        "accent_soft": "#6c71c4",
        "border_color": "#586e75",
        "code_bg": "#002b36",
        "tool_bg": "#073642",
        "reasoning_bg": "#073642",
        "patch_bg": "#094552",
    },
    "solarized-light": {
        "bg_color": "#fdf6e3",
        "card_bg": "#eee8d5",
        "user_bg": "#e4ddc8",
        "assistant_bg": "#eee8d5",
        "text_color": "#657b83",
        "text_muted": "#93a1a1",
        "accent": "#cb4b16",
        "accent_soft": "#6c71c4",
        "border_color": "#93a1a1",
        "code_bg": "#fdf6e3",
        "tool_bg": "#eee8d5",
        "reasoning_bg": "#eee8d5",
        "patch_bg": "#e4ddc8",
    },
    "monokai": {
        "bg_color": "#272822",
        "card_bg": "#2d2e27",
        "user_bg": "#3e3d32",
        "assistant_bg": "#2d2e27",
        "text_color": "#f8f8f2",
        "text_muted": "#b9b9b0",
        "accent": "#a6e22e",
        "accent_soft": "#66d9ef",
        "border_color": "#49483e",
        "code_bg": "#1e1f1c",
        "tool_bg": "#2a2b24",
        "reasoning_bg": "#2f3030",
        "patch_bg": "#3e3d32",
    },
    "github-dark": {
        "bg_color": "#0d1117",
        "card_bg": "#161b22",
        "user_bg": "#1f2937",
        "assistant_bg": "#161b22",
        "text_color": "#c9d1d9",
        "text_muted": "#8b949e",
        "accent": "#58a6ff",
        "accent_soft": "#79c0ff",
        "border_color": "#30363d",
        "code_bg": "#0d1117",
        "tool_bg": "#0f1520",
        "reasoning_bg": "#1c2128",
        "patch_bg": "#161b22",
    },
    "github-light": {
        "bg_color": "#ffffff",
        "card_bg": "#f6f8fa",
        "user_bg": "#e7f3ff",
        "assistant_bg": "#f6f8fa",
        "text_color": "#24292f",
        "text_muted": "#57606a",
        "accent": "#0969da",
        "accent_soft": "#218bff",
        "border_color": "#d0d7de",
        "code_bg": "#f6f8fa",
        "tool_bg": "#f0f3f6",
        "reasoning_bg": "#f6f8fa",
        "patch_bg": "#e7f3ff",
    },
    "dracula": {
        "bg_color": "#282a36",
        "card_bg": "#2f313d",
        "user_bg": "#3b3d49",
        "assistant_bg": "#2f313d",
        "text_color": "#f8f8f2",
        "text_muted": "#bd93f9",
        "accent": "#ff79c6",
        "accent_soft": "#8be9fd",
        "border_color": "#44475a",
        "code_bg": "#21222c",
        "tool_bg": "#2b2d38",
        "reasoning_bg": "#2f313d",
        "patch_bg": "#3b3d49",
    },
    "nord": {
        "bg_color": "#2e3440",
        "card_bg": "#3b4252",
        "user_bg": "#434c5e",
        "assistant_bg": "#3b4252",
        "text_color": "#eceff4",
        "text_muted": "#d8dee9",
        "accent": "#88c0d0",
        "accent_soft": "#81a1c1",
        "border_color": "#4c566a",
        "code_bg": "#2e3440",
        "tool_bg": "#3b4252",
        "reasoning_bg": "#434c5e",
        "patch_bg": "#434c5e",
    },
}

AUTO_THEME_DARK = THEMES["dark"]
AUTO_THEME_LIGHT = THEMES["light"]


# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------

def load_config(config_path=None):
    if not config_path:
        config_path = DEFAULT_CONFIG_PATH
    config = DEFAULT_CONFIG.copy()
    if Path(config_path).exists():
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                user_config = json.load(f)
            user_config = {k: v for k, v in user_config.items() if not k.startswith("_")}
            config.update(user_config)
        except (json.JSONDecodeError, IOError) as e:
            print(f"Warning: could not load config: {e}", file=sys.stderr)

    custom_colors = config.get("custom_colors") or {}
    if "claude_bg" in custom_colors and "assistant_bg" not in custom_colors:
        custom_colors["assistant_bg"] = custom_colors["claude_bg"]
    config["custom_colors"] = custom_colors
    return config


# --------------------------------------------------------------------------
# Database access
# --------------------------------------------------------------------------

def resolve_db_path(cli_path=None):
    if cli_path:
        return Path(cli_path)
    env_path = os.environ.get("OPENCODE_DB_PATH")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


def open_db(db_path):
    path = Path(db_path)
    if not path.exists():
        raise FileNotFoundError(
            f"OpenCode database not found at {path}. "
            f"Set OPENCODE_DB_PATH or pass --db <path>."
        )
    uri = f"file:{path.resolve()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


class UnsupportedDatabase(Exception):
    """The database does not have the tables this exporter understands."""


# Newest format first: its session row wins when a session is in both.
TABLE_SETS = {
    "session_v2": ("session_message", "session_part"),
    "session": ("message", "part"),
}

SESSION_COLUMNS = """id, project_id, parent_id, slug, directory, title, version,
               share_url, cost, model, agent, metadata,
               tokens_input, tokens_output, tokens_reasoning,
               tokens_cache_read, tokens_cache_write,
               time_created, time_updated, time_archived"""


def session_tables(conn):
    """Return the session tables this database has, newest format first."""
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    found = [t for t, needed in TABLE_SETS.items() if t in names and names.issuperset(needed)]
    if not found:
        raise UnsupportedDatabase("no known session tables found")
    return found


def list_sessions(conn, since=None, project_filter=None):
    """Return session rows ordered by time_updated DESC. Each row is a dict."""
    merged = {}
    for table in session_tables(conn):
        for row in conn.execute(f"SELECT {SESSION_COLUMNS} FROM {table}"):
            merged.setdefault(row["id"], dict(row))
    rows = list(merged.values())
    if since is not None:
        rows = [r for r in rows if (r["time_updated"] or 0) >= since * 1000]
    if project_filter:
        needle = project_filter.lower()
        rows = [r for r in rows if needle in (r["directory"] or "").lower()]
    return sorted(rows, key=lambda r: r["time_updated"] or 0, reverse=True)


def find_session_row(conn, session_id):
    """Find a session by exact id or a substring match. Returns dict or None."""
    rows = list_sessions(conn)
    for row in rows:
        if row["id"] == session_id:
            return row
    needle = session_id.lower()
    return next((r for r in rows if needle in r["id"].lower()), None)


def root_sessions(conn, rows):
    """Replace each subagent row by its main session, without duplicates."""
    by_id = {r["id"]: r for r in list_sessions(conn)}
    roots = {}
    for row in rows:
        seen = {row["id"]}
        while row["parent_id"] in by_id and row["parent_id"] not in seen:
            row = by_id[row["parent_id"]]
            seen.add(row["id"])
        roots.setdefault(row["id"], row)
    return list(roots.values())


def find_subagents(conn, session_id):
    """Return all sessions started under session_id, nested ones included."""
    rows = sorted(list_sessions(conn), key=lambda r: (r["time_created"] or 0, r["id"]))
    found = []
    seen = {session_id}
    queue = [session_id]
    while queue:
        parent = queue.pop(0)
        for row in rows:
            if row["parent_id"] == parent and row["id"] not in seen:
                seen.add(row["id"])
                found.append(row)
                queue.append(row["id"])
    return found


def uses_v2_messages(conn, session_id):
    """True if the OpenCode 2 tables hold the most recent copy of a session.

    Sessions migrated from OpenCode 1 exist in both places. Until they are
    continued, the original is preferred: it also has the patch lists.
    """
    tables = session_tables(conn)
    if "session_v2" not in tables:
        return False
    if "session" not in tables:
        return True
    new = conn.execute(
        """SELECT max(time_created) FROM session_message
           WHERE session_id = ? AND type IN ('user', 'assistant')""", (session_id,)
    ).fetchone()[0]
    old = conn.execute(
        "SELECT max(time_created) FROM message WHERE session_id = ?", (session_id,)
    ).fetchone()[0]
    return old is None or (new is not None and new > old)


def fetch_messages(conn, session_id):
    """Return all message rows for a session ordered by creation time."""
    rows = conn.execute(
        """SELECT id, session_id, time_created, time_updated, data
           FROM message WHERE session_id = ?
           ORDER BY time_created ASC, time_updated ASC""",
        (session_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def fetch_parts(conn, message_id):
    """Return all parts for a message ordered by creation time."""
    rows = conn.execute(
        """SELECT id, message_id, session_id, time_created, time_updated, data
           FROM part WHERE message_id = ?
           ORDER BY time_created ASC, time_updated ASC""",
        (message_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def fetch_project(conn, project_id):
    if not project_id:
        return None
    row = conn.execute(
        """SELECT id, worktree, vcs, name, icon_url, icon_color
           FROM project WHERE id = ?""",
        (project_id,),
    ).fetchone()
    return dict(row) if row else None


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------

def safe_json(text, default=None):
    if not text:
        return default
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return default


def ms_to_iso(ms):
    if ms is None:
        return None
    try:
        return datetime.fromtimestamp(int(ms) / 1000.0, tz=timezone.utc).isoformat()
    except (ValueError, TypeError, OSError):
        return None


def parse_tool_state(state):
    if not isinstance(state, dict):
        return {}
    return {
        "status": state.get("status", "completed"),
        "input": state.get("input") or {},
        "output": state.get("output") or "",
        "title": state.get("title") or "",
        "metadata": state.get("metadata") or {},
        "start": (state.get("time") or {}).get("start"),
        "end": (state.get("time") or {}).get("end"),
    }


def format_tool_input(tool_name, tool_input, config):
    max_length = config.get("max_tool_input_length", 500)
    if isinstance(tool_input, (dict, list)):
        try:
            content = json.dumps(tool_input, indent=2, ensure_ascii=False)
        except (TypeError, ValueError):
            content = str(tool_input)
    else:
        content = str(tool_input or "")
    if len(content) > max_length:
        content = content[:max_length] + "..."
    return content


def format_tool_output(tool_output, config):
    max_length = config.get("max_tool_result_length", 1000)
    if isinstance(tool_output, (dict, list)):
        try:
            content = json.dumps(tool_output, indent=2, ensure_ascii=False)
        except (TypeError, ValueError):
            content = str(tool_output)
    else:
        content = str(tool_output or "")
    if len(content) > max_length:
        content = content[:max_length] + "..."
    return content


def parse_message(conn, message_row, config):
    """Convert one message row + its parts into a structured message dict."""
    data = safe_json(message_row.get("data"), {}) or {}
    role = data.get("role", "unknown")
    msg_type = "user" if role == "user" else "assistant"
    timestamp_ms = message_row.get("time_created")
    if not timestamp_ms:
        timestamp_ms = (data.get("time") or {}).get("created")

    parts = fetch_parts(conn, message_row["id"])

    text_chunks = []
    reasoning_chunks = []
    tools = []
    patches = []
    step_tokens = {"input": 0, "output": 0, "reasoning": 0, "cache_read": 0, "cache_write": 0}
    step_cost = 0.0

    for p in parts:
        pdata = safe_json(p.get("data"), {}) or {}
        ptype = pdata.get("type")
        if ptype == "text":
            txt = pdata.get("text") or ""
            if txt:
                text_chunks.append(txt)
        elif ptype == "reasoning":
            txt = pdata.get("text") or ""
            if txt:
                reasoning_chunks.append(txt)
        elif ptype == "tool":
            tool_name = pdata.get("tool") or "tool"
            state = parse_tool_state(pdata.get("state") or {})
            tools.append({
                "label": tool_name,
                "title": state.get("title", ""),
                "status": state.get("status", "completed"),
                "input": format_tool_input(tool_name, state.get("input"), config),
                "output": format_tool_output(state.get("output"), config),
            })
        elif ptype == "patch":
            patches.append({
                "hash": pdata.get("hash") or "",
                "files": pdata.get("files") or [],
            })
        elif ptype == "step-finish":
            tk = pdata.get("tokens") or {}
            step_tokens["input"] += int(tk.get("input") or 0)
            step_tokens["output"] += int(tk.get("output") or 0)
            step_tokens["reasoning"] += int(tk.get("reasoning") or 0)
            cache = tk.get("cache") or {}
            step_tokens["cache_read"] += int(cache.get("read") or 0)
            step_tokens["cache_write"] += int(cache.get("write") or 0)
            try:
                step_cost += float(pdata.get("cost") or 0.0)
            except (TypeError, ValueError):
                pass

    content = "\n".join(text_chunks).strip()
    reasoning = "\n".join(reasoning_chunks).strip()
    max_reasoning = config.get("max_reasoning_length", 4000)
    if reasoning and len(reasoning) > max_reasoning:
        reasoning = reasoning[:max_reasoning] + "..."

    return {
        "id": message_row["id"],
        "type": msg_type,
        "role": role,
        "timestamp_ms": timestamp_ms,
        "timestamp": ms_to_iso(timestamp_ms) or "",
        "content": content,
        "reasoning": reasoning,
        "tools": tools,
        "patches": patches,
        "model": data.get("modelID") or "",
        "agent": data.get("agent") or "",
        "mode": data.get("mode") or "",
        "cwd": (data.get("path") or {}).get("cwd") or "",
        "tokens": step_tokens,
        "cost": step_cost,
        "parent_id": data.get("parentID"),
    }


def describe_error(error):
    if isinstance(error, dict):
        return ": ".join(str(error[k]) for k in ("type", "message") if error.get(k))
    return str(error or "")


def parse_v2_tool(part, config):
    state = part.get("state") or {}
    output = "\n".join(
        c.get("text") or f"[{c.get('type', 'content')}]"
        for c in state.get("content") or [] if isinstance(c, dict)
    )
    if state.get("error"):
        output = "\n".join(x for x in (output, describe_error(state["error"])) if x)
    name = part.get("name") or "tool"
    return {
        "label": name,
        "title": "",
        "status": state.get("status", "completed"),
        "input": format_tool_input(name, state.get("input"), config),
        "output": format_tool_output(output, config),
    }


def parse_v2_message(conn, row, config):
    """Convert one OpenCode 2 message to the same dict as parse_message.

    Returns None for internal rows (system notices, idle markers).
    """
    kind = row["type"]
    if kind not in ("user", "assistant", "synthetic", "compaction"):
        return None
    data = safe_json(row["data"], {}) or {}
    texts, reasoning, tools = [], [], []

    if kind == "user":
        texts.append(data.get("text") or "")
    elif kind == "assistant":
        parts = [
            safe_json(p["data"], {}) or {} for p in conn.execute(
                "SELECT data FROM session_part WHERE message_id = ? ORDER BY ordinal", (row["id"],))
        ] or data.get("content") or []
        for part in parts:
            if part.get("type") == "text":
                texts.append(part.get("text") or "")
            elif part.get("type") == "reasoning":
                reasoning.append(part.get("text") or "")
            elif part.get("type") == "tool":
                tools.append(parse_v2_tool(part, config))
        if data.get("error"):
            texts.append(f"⚠️ {describe_error(data['error'])}")
    else:
        # Text OpenCode inserted itself: shown collapsed, not counted as a tool.
        is_compaction = kind == "compaction"
        tools.append({
            "label": "context summary" if is_compaction else "background result",
            "title": data.get("description") or "",
            "status": data.get("status") or "completed",
            "input": "",
            "output": format_tool_output(data.get("summary" if is_compaction else "text"), config),
        })

    reasoning_text = "\n".join(reasoning).strip()
    max_reasoning = config.get("max_reasoning_length", 4000)
    if len(reasoning_text) > max_reasoning:
        reasoning_text = reasoning_text[:max_reasoning] + "..."

    model = data.get("model")
    return {
        "id": row["id"],
        "type": "user" if kind == "user" else "assistant",
        "role": kind,
        "timestamp_ms": row["time_created"],
        "timestamp": ms_to_iso(row["time_created"]) or "",
        "content": "\n".join(t for t in texts if t).strip(),
        "reasoning": reasoning_text,
        "tools": tools,
        "patches": [],
        "model": model.get("id", "") if isinstance(model, dict) else "",
        "agent": data.get("agent") or "",
    }


def load_conversation(conn, session_id, config):
    if uses_v2_messages(conn, session_id):
        rows = conn.execute(
            """SELECT id, type, time_created, data FROM session_message
               WHERE session_id = ? ORDER BY seq""", (session_id,)).fetchall()
        messages = [parse_v2_message(conn, r, config) for r in rows]
    else:
        messages = [parse_message(conn, r, config) for r in fetch_messages(conn, session_id)]
    return [m for m in messages
            if m and (m["content"].strip() or m["tools"] or m["patches"] or m["reasoning"])]


def parse_session(conn, session_row, config):
    """Return (meta, conversation, stats) for a session row."""
    session_id = session_row["id"]
    directory = session_row.get("directory") or ""
    project_name = Path(directory).name if directory else "opencode"

    model_json = safe_json(session_row.get("model"), {}) or {}
    model_id = model_json.get("id") or ""
    provider_id = model_json.get("providerID") or ""

    conversation = load_conversation(conn, session_id, config)

    # Inserted rows (background results, context summaries) are not turns.
    turns = [m for m in conversation if m["role"] not in ("synthetic", "compaction")]
    user_messages = sum(1 for m in turns if m["type"] == "user")
    assistant_messages = sum(1 for m in turns if m["type"] == "assistant")
    tool_usage = Counter()
    for m in turns:
        for t in m["tools"]:
            tool_usage[t["label"]] += 1

    first_ms = session_row.get("time_created")
    last_ms = session_row.get("time_updated")
    if conversation:
        msg_ts = [m["timestamp_ms"] for m in conversation if m["timestamp_ms"]]
        if msg_ts:
            first_ms = first_ms or msg_ts[0]
            last_ms = max([last_ms or 0] + msg_ts)

    duration_seconds = None
    if first_ms and last_ms:
        try:
            duration_seconds = max(0, (int(last_ms) - int(first_ms)) / 1000.0)
        except (TypeError, ValueError):
            duration_seconds = None

    meta = {
        "id": session_id,
        "title": session_row.get("title") or "",
        "directory": directory,
        "project_name": project_name,
        "slug": session_row.get("slug") or "",
        "share_url": session_row.get("share_url") or "",
        "model": model_id,
        "provider": provider_id,
        "agent": session_row.get("agent") or "",
        "version": session_row.get("version") or "",
        "time_created": first_ms,
        "time_updated": last_ms,
        "cost": session_row.get("cost") or 0.0,
        "tokens_input": session_row.get("tokens_input") or 0,
        "tokens_output": session_row.get("tokens_output") or 0,
        "tokens_reasoning": session_row.get("tokens_reasoning") or 0,
        "tokens_cache_read": session_row.get("tokens_cache_read") or 0,
        "tokens_cache_write": session_row.get("tokens_cache_write") or 0,
        "parent_id": session_row.get("parent_id") or "",
    }

    stats = {
        "duration_seconds": duration_seconds,
        "user_messages": user_messages,
        "assistant_messages": assistant_messages,
        "tool_usage": tool_usage,
        "total_input_tokens": meta["tokens_input"],
        "total_output_tokens": meta["tokens_output"],
        "reasoning_tokens": meta["tokens_reasoning"],
        "cache_read_tokens": meta["tokens_cache_read"],
        "cache_write_tokens": meta["tokens_cache_write"],
        "cost": meta["cost"],
        "model": model_id,
    }
    return meta, conversation, stats


# --------------------------------------------------------------------------
# Summary
# --------------------------------------------------------------------------

def generate_summary(conversation, project_name, max_words=5):
    user_texts = []
    for msg in conversation[:10]:
        if msg["type"] == "user":
            user_texts.append(msg["content"])
            if len(user_texts) >= 5:
                break

    if not user_texts:
        return f"{project_name} session"

    combined_text = " ".join(user_texts).lower()
    combined_text = re.sub(r"```.*?```", "", combined_text, flags=re.DOTALL)
    combined_text = re.sub(r"https?://\S+", "", combined_text)
    combined_text = re.sub(r"/[\w/.-]+", "", combined_text)
    combined_text = re.sub(r"`[^`]+`", "", combined_text)

    words = re.findall(r"\b[a-z]{3,}\b", combined_text)
    meaningful_words = [w for w in words if w not in STOP_WORDS]
    word_counts = Counter(meaningful_words)
    top_words = [word for word, _ in word_counts.most_common(max_words)]

    if not top_words:
        return f"{project_name} session"

    first_msg = user_texts[0].lower()
    action_patterns = [
        (r"\b(create|build|make|develop|implement)\b.*?\b(\w+)", "building"),
        (r"\b(fix|debug|solve|resolve)\b.*?\b(\w+)", "fixing"),
        (r"\b(add|integrate|include)\b.*?\b(\w+)", "adding"),
        (r"\b(update|modify|change|edit)\b.*?\b(\w+)", "updating"),
        (r"\b(setup|configure|install)\b.*?\b(\w+)", "setting up"),
        (r"\b(export|convert|transform)\b.*?\b(\w+)", "exporting"),
        (r"\b(test|verify|check)\b.*?\b(\w+)", "testing"),
        (r"\b(refactor|optimize|improve)\b.*?\b(\w+)", "improving"),
    ]

    for pattern, action in action_patterns:
        match = re.search(pattern, first_msg)
        if match:
            keywords = " ".join(top_words[:3])
            return f"{action} {keywords}".title()

    summary = " ".join(top_words[:4])
    return summary.title() if summary else f"{project_name} session"


# --------------------------------------------------------------------------
# HTML rendering
# --------------------------------------------------------------------------

def escape_html(text):
    if text is None:
        return ""
    return html.escape(str(text))


def format_timestamp(ts, config):
    if not ts:
        return ""
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt.strftime(config.get("time_format", "%H:%M:%S"))
    except (ValueError, TypeError):
        return ts[:19] if len(ts) >= 19 else ts


def get_html_template(theme_name, config):
    custom_colors = config.get("custom_colors") or {}
    is_auto = theme_name == "auto"

    meta_items = []
    if config.get("show_summary", True):
        meta_items.append('<p><strong>Summary:</strong> {summary}</p>')
    if config.get("show_session_id", True):
        meta_items.append('<p><strong>Session ID:</strong> <code>{session_id}</code></p>')
    if config.get("show_project_path", True):
        meta_items.append('<p><strong>Project:</strong> <code>{project_dir}</code></p>')
    if config.get("show_model", True):
        meta_items.append('<p><strong>Model:</strong> <code>{model}</code></p>')
    if config.get("show_timestamp", True):
        meta_items.append('<p><strong>Created (UTC):</strong> {created}</p>')
        meta_items.append('<p><strong>Last Updated (UTC):</strong> {timestamp}</p>')
    meta_items.append('{stats_section}')
    meta_html = "\n            ".join(meta_items) if meta_items else ""

    def apply_custom(theme_dict):
        result = theme_dict.copy()
        result.update(custom_colors)
        return result

    def theme_to_css_vars(theme):
        return f"""
            --bg-color: {theme["bg_color"]};
            --card-bg: {theme["card_bg"]};
            --user-bg: {theme["user_bg"]};
            --assistant-bg: {theme["assistant_bg"]};
            --text-color: {theme["text_color"]};
            --text-muted: {theme["text_muted"]};
            --accent: {theme["accent"]};
            --accent-soft: {theme["accent_soft"]};
            --border-color: {theme["border_color"]};
            --code-bg: {theme["code_bg"]};
            --tool-bg: {theme["tool_bg"]};
            --reasoning-bg: {theme["reasoning_bg"]};
            --patch-bg: {theme["patch_bg"]};"""

    if is_auto:
        dark_theme = apply_custom(AUTO_THEME_DARK)
        light_theme = apply_custom(AUTO_THEME_LIGHT)
        css_vars = f"""
        :root {{
            {theme_to_css_vars(light_theme)}
        }}

        @media (prefers-color-scheme: dark) {{
            :root {{
                {theme_to_css_vars(dark_theme)}
            }}
        }}"""
    else:
        theme = apply_custom(THEMES.get(theme_name, THEMES["dark"]))
        css_vars = f"""
        :root {{
            {theme_to_css_vars(theme)}
        }}"""

    css = css_vars + f"""
        * {{
            box-sizing: border-box;
        }}

        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, sans-serif;
            background-color: var(--bg-color);
            color: var(--text-color);
            font-size: {config.get("font_size", "16px")};
            line-height: {config.get("line_height", "1.75")};
            letter-spacing: {config.get("letter_spacing", "0.01em")};
            margin: 0;
            padding: {config.get("padding", "24px")};
            max-width: {config.get("max_width", "920px")};
            margin: 0 auto;
        }}

        header {{
            background: var(--card-bg);
            padding: 20px;
            border-radius: 10px;
            margin-bottom: 30px;
            border: 1px solid var(--border-color);
        }}

        header h1 {{
            margin: 0 0 10px 0;
            color: var(--accent);
        }}

        header .meta {{
            color: var(--text-muted);
            font-size: 0.9em;
        }}

        header .meta code {{
            background: var(--code-bg);
            padding: 2px 6px;
            border-radius: 4px;
            color: var(--accent);
        }}

        .message {{
            background: var(--card-bg);
            padding: 16px 20px;
            border-radius: 12px;
            margin-bottom: 20px;
            border: 1px solid var(--border-color);
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.05);
        }}

        .message.user {{
            background: var(--user-bg);
        }}

        .message.assistant {{
            background: var(--assistant-bg);
        }}

        .message-header {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 12px;
            padding-bottom: 8px;
            border-bottom: 1px solid var(--border-color);
        }}

        .message-header .role {{
            font-weight: bold;
            font-size: 0.95em;
        }}

        .message-header .user-role {{
            color: var(--accent);
        }}

        .message-header .assistant-role {{
            color: var(--accent-soft);
        }}

        .message-header .header-right {{
            display: flex;
            align-items: center;
            gap: 10px;
        }}

        .timestamp {{
            font-size: 0.85em;
            color: var(--text-muted);
        }}

        .message-content {{
            line-height: 1.6;
        }}

        .message-content code {{
            background: var(--code-bg);
            padding: 2px 6px;
            border-radius: 4px;
            font-family: 'SF Mono', Consolas, Monaco, monospace;
            font-size: 0.9em;
        }}

        .message-content pre {{
            background: var(--code-bg);
            padding: 12px;
            border-radius: 8px;
            overflow-x: auto;
            font-size: 0.9em;
        }}

        .message-content pre code {{
            background: none;
            padding: 0;
        }}

        .reasoning-container {{
            margin-bottom: 10px;
            background: var(--reasoning-bg);
            border-radius: 8px;
            border: 1px solid var(--border-color);
        }}

        .reasoning-container summary {{
            padding: 10px 14px;
            cursor: pointer;
            font-weight: 500;
            color: var(--accent-soft);
        }}

        .reasoning-content {{
            padding: 6px 14px 12px 14px;
            color: var(--text-muted);
            font-style: italic;
            white-space: pre-wrap;
        }}

        .tools-container {{
            margin-bottom: 10px;
            background: var(--tool-bg);
            border-radius: 8px;
            border: 1px solid var(--border-color);
        }}

        .tools-container summary {{
            padding: 10px 14px;
            cursor: pointer;
            font-weight: 500;
            color: var(--accent);
        }}

        .tools-list {{
            padding: 0 14px 10px 14px;
        }}

        .tool-item {{
            margin: 8px 0;
            border-left: 3px solid var(--accent-soft);
            padding-left: 10px;
        }}

        .tool-item.error {{
            border-left-color: #ff6b6b;
        }}

        .tool-item h4 {{
            margin: 6px 0 4px 0;
            font-size: 0.9em;
            color: var(--text-muted);
        }}

        .tool-item pre {{
            background: var(--code-bg);
            padding: 8px;
            border-radius: 6px;
            font-size: 0.85em;
            overflow-x: auto;
            white-space: pre-wrap;
            word-wrap: break-word;
        }}

        .patch-container {{
            margin-bottom: 10px;
            background: var(--patch-bg);
            border-radius: 8px;
            border: 1px solid var(--border-color);
        }}

        .patch-container summary {{
            padding: 10px 14px;
            cursor: pointer;
            font-weight: 500;
            color: var(--accent);
        }}

        .patch-list {{
            padding: 0 14px 10px 14px;
        }}

        .patch-files code {{
            background: var(--code-bg);
            padding: 2px 6px;
            border-radius: 4px;
            font-size: 0.85em;
            color: var(--text-color);
        }}

        .stats-quick {{
            margin-top: 12px;
            padding: 10px;
            background: var(--tool-bg);
            border-radius: 8px;
            border: 1px solid var(--border-color);
        }}

        .stat-pill {{
            display: inline-block;
            background: var(--card-bg);
            border: 1px solid var(--border-color);
            padding: 4px 8px;
            border-radius: 999px;
            margin-right: 6px;
        }}

        .stats-container summary {{
            cursor: pointer;
            padding: 10px 14px;
            color: var(--accent);
        }}

        .stats-content {{
            padding: 10px 14px 14px 14px;
        }}

        .stats-row {{
            display: flex;
            flex-wrap: wrap;
            gap: 12px;
            margin-bottom: 8px;
            color: var(--text-muted);
        }}

        .stat-item {{
            background: var(--tool-bg);
            border-radius: 6px;
            padding: 6px 10px;
            border: 1px solid var(--border-color);
        }}

        .theme-toggle {{
            position: fixed;
            top: 20px;
            right: 20px;
            padding: 8px 14px;
            border: 1px solid var(--border-color);
            background: var(--card-bg);
            color: var(--text-color);
            border-radius: 20px;
            cursor: pointer;
            font-size: 0.9em;
        }}

        @media print {{
            .theme-toggle,
            .tools-container,
            details,
            .stats-quick,
            .stats-section,
            .tip {{
                display: none;
            }}
        }}
    """

    theme_toggle_js = """
    <script>
    (function() {
        const root = document.documentElement;
        const STORAGE_KEY = 'opencode-theme';

        const themes = {
            dark: {
                'bg-color': '#1e1e2e',
                'card-bg': '#1a1a2e',
                'user-bg': '#1a365d',
                'assistant-bg': '#1e1e2e',
                'text-color': '#f0f0f0',
                'text-muted': '#b8b8c8',
                'accent': '#f06292',
                'accent-soft': '#7c6bba',
                'border-color': '#3a3a5a',
                'code-bg': '#141422',
                'tool-bg': '#1a2535',
                'reasoning-bg': '#1c1c30',
                'patch-bg': '#15203a'
            },
            light: {
                'bg-color': '#fafafa',
                'card-bg': '#ffffff',
                'user-bg': '#e8f4fc',
                'assistant-bg': '#ffffff',
                'text-color': '#2d2d2d',
                'text-muted': '#5a5a6a',
                'accent': '#2563eb',
                'accent-soft': '#7c3aed',
                'border-color': '#e2e2e8',
                'code-bg': '#f4f4f8',
                'tool-bg': '#f8f8fc',
                'reasoning-bg': '#f3f0ff',
                'patch-bg': '#eef6ff'
            }
        };

        function getPreferredTheme() {
            const stored = localStorage.getItem(STORAGE_KEY);
            if (stored) return stored;
            return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
        }

        function applyTheme(theme) {
            const colors = themes[theme];
            for (const [prop, value] of Object.entries(colors)) {
                root.style.setProperty(`--${prop}`, value);
            }
            updateToggleButton(theme);
        }

        function updateToggleButton(theme) {
            const btn = document.getElementById('theme-toggle');
            if (btn) {
                btn.innerHTML = theme === 'dark' ? '☀️ Light' : '🌙 Dark';
            }
        }

        function toggleTheme() {
            const current = localStorage.getItem(STORAGE_KEY) || getPreferredTheme();
            const next = current === 'dark' ? 'light' : 'dark';
            localStorage.setItem(STORAGE_KEY, next);
            applyTheme(next);
        }

        document.addEventListener('DOMContentLoaded', function() {
            applyTheme(getPreferredTheme());
            const btn = document.getElementById('theme-toggle');
            if (btn) {
                btn.addEventListener('click', toggleTheme);
            }
        });

        window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function(e) {
            if (!localStorage.getItem(STORAGE_KEY)) {
                applyTheme(e.matches ? 'dark' : 'light');
            }
        });
    })();
    </script>
    """

    html_tpl = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>
    """ + css + """
    </style>
</head>
<body>
    <button id="theme-toggle" class="theme-toggle">🌙 Dark</button>

    <header>
        <h1>💬 {title}</h1>
        <div class="meta">
            """ + meta_html + """
        </div>
    </header>

    <main>
{content}
    </main>
""" + theme_toggle_js + """
</body>
</html>
"""
    return html_tpl


def render_reasoning_section(reasoning, config):
    if not reasoning or not config.get("include_reasoning", False):
        return ""
    return f"""
            <details class="reasoning-container">
                <summary>🧠 Reasoning</summary>
                <div class="reasoning-content">{escape_html(reasoning)}</div>
            </details>
"""


def render_tools_section(tools):
    if not tools:
        return ""

    tool_items_html = ""
    for tool in tools:
        status = tool.get("status", "completed")
        error_class = " error" if status == "error" else ""
        title_suffix = f" ({status})" if status != "completed" else ""
        label = tool.get("label", "tool")
        if tool.get("title"):
            label = f"{label}: {tool['title']}"
        input_html = f'<pre><code>{escape_html(tool.get("input", ""))}</code></pre>' if tool.get("input") else ""
        output_html = f'<pre><code>{escape_html(tool.get("output", ""))}</code></pre>' if tool.get("output") else ""
        tool_items_html += f"""
                <div class="tool-item{error_class}">
                    <h4>{escape_html(label)}{title_suffix}</h4>
                    {input_html}
                    {output_html}
                </div>
"""

    return f"""
            <details class="tools-container">
                <summary>🛠️ Tools</summary>
                <div class="tools-list">
{tool_items_html}
                </div>
            </details>
"""


def render_patches_section(patches):
    if not patches:
        return ""

    patch_items_html = ""
    for patch in patches:
        files = patch.get("files") or []
        hash_short = (patch.get("hash") or "")[:12]
        files_html = ""
        for f in files[:25]:
            files_html += f'<div><code>{escape_html(f)}</code></div>'
        if len(files) > 25:
            files_html += f'<div><code>+{len(files) - 25} more</code></div>'
        patch_items_html += f"""
                <div class="tool-item">
                    <h4>patch {hash_short} ({len(files)} files)</h4>
                    <div class="patch-files">{files_html}</div>
                </div>
"""

    return f"""
            <details class="patch-container">
                <summary>📝 Patches</summary>
                <div class="patch-list">
{patch_items_html}
                </div>
            </details>
"""


def render_message(msg, config):
    msg_type = msg["type"]
    timestamp = format_timestamp(msg["timestamp"], config)
    content = msg["content"]

    user_emoji = config.get("user_emoji", "👤")
    assistant_emoji = config.get("assistant_emoji", "🤖")

    if msg_type == "user":
        role_class = "user"
        role_label = f"{user_emoji} {config['user_name']}"
        header_class = "user-role"
    else:
        role_class = "assistant"
        role_label = f"{assistant_emoji} {config['assistant_name']}"
        header_class = "assistant-role"

    reasoning_html = render_reasoning_section(msg.get("reasoning", ""), config)
    tools_html = render_tools_section(msg.get("tools", []))
    patches_html = render_patches_section(msg.get("patches", []))

    content_html = escape_html(content)
    content_html = re.sub(r"```(\w*)\n(.*?)```", r"<pre><code>\2</code></pre>", content_html, flags=re.DOTALL)
    content_html = re.sub(r"`([^`]+)`", r"<code>\1</code>", content_html)
    content_html = re.sub(r"^### (.+)$", r"<h3>\1</h3>", content_html, flags=re.MULTILINE)
    content_html = re.sub(r"^## (.+)$", r"<h2>\1</h2>", content_html, flags=re.MULTILINE)
    content_html = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", content_html)
    content_html = content_html.replace("\n\n", "</p><p>")
    content_html = f"<p>{content_html}</p>" if content_html else ""

    return f"""
        <div class="message {role_class}">
            <div class="message-header">
                <span class="role {header_class}">{role_label}</span>
                <span class="header-right">
                    <span class="timestamp">{timestamp}</span>
                </span>
            </div>
            {reasoning_html}
            {tools_html}
            {patches_html}
            <div class="message-content content">
                {content_html}
            </div>
        </div>
"""


# --------------------------------------------------------------------------
# Stats
# --------------------------------------------------------------------------

def format_duration(seconds):
    if seconds is None:
        return "N/A"
    if seconds < 60:
        return f"{int(seconds)}s"
    if seconds < 3600:
        mins = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{mins}m {secs}s"
    hours = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    return f"{hours}h {mins}m"


def format_token_count(count):
    if count is None:
        return "0"
    count = int(count)
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M"
    if count >= 1_000:
        return f"{count / 1_000:.1f}K"
    return str(count)


def format_cost(cost):
    try:
        cost = float(cost or 0.0)
    except (TypeError, ValueError):
        cost = 0.0
    if cost <= 0:
        return "$0.00"
    if cost < 0.01:
        return f"${cost:.4f}"
    return f"${cost:.2f}"


def render_stats_section(stats, config):
    if not config.get("show_statistics", True):
        return ""

    duration_str = format_duration(stats.get("duration_seconds"))
    total_input = format_token_count(stats.get("total_input_tokens", 0))
    total_output = format_token_count(stats.get("total_output_tokens", 0))
    reasoning_tokens = format_token_count(stats.get("reasoning_tokens", 0))
    cache_read = format_token_count(stats.get("cache_read_tokens", 0))
    cache_write = format_token_count(stats.get("cache_write_tokens", 0))
    cost_str = format_cost(stats.get("cost", 0.0))

    total_tokens = (stats.get("total_input_tokens", 0) + stats.get("total_output_tokens", 0))
    total_messages = stats.get("user_messages", 0) + stats.get("assistant_messages", 0)

    tool_usage = stats.get("tool_usage", Counter())
    top_tools = tool_usage.most_common(5)
    total_tool_calls = sum(tool_usage.values())

    tools_html = ""
    if top_tools:
        tools_items = ", ".join([f"{name} ({count})" for name, count in top_tools])
        if len(tool_usage) > 5:
            tools_items += f" +{len(tool_usage) - 5} more"
        tools_html = f'<span class="stat-item"><span class="stat-label">Tools:</span> {tools_items}</span>'

    quick_summary = f"""
        <p class="stats-quick">
            <strong>📊 Stats:</strong>
            <span class="stat-pill">{duration_str}</span>
            <span class="stat-pill">{total_messages} msgs</span>
            <span class="stat-pill">{total_tool_calls} tools</span>
            <span class="stat-pill">{format_token_count(total_tokens)} tokens</span>
            <span class="stat-pill">{cost_str}</span>
        </p>
"""

    cost_row = ""
    if config.get("show_cost", True):
        cost_row = f"""
                    <span class="stat-item">
                        <span class="stat-label">Cost:</span> {cost_str}
                    </span>"""

    reasoning_row = ""
    if stats.get("reasoning_tokens", 0) > 0:
        reasoning_row = f"""
                    <span class="stat-item">
                        <span class="stat-label">Reasoning:</span> {reasoning_tokens}
                    </span>"""

    cache_write_item = ""
    if stats.get("cache_write_tokens", 0) > 0:
        cache_write_item = f"""
                        <span class="stat-item">
                            <span class="stat-label">Cache Write:</span> {cache_write}
                        </span>"""

    return quick_summary + f"""
        <div class="stats-section">
            <details class="stats-container">
                <summary>View detailed statistics</summary>
                <div class="stats-content">
                    <div class="stats-row">
                        <span class="stat-item">
                            <span class="stat-label">Duration:</span> {duration_str}
                        </span>
                        <span class="stat-item">
                            <span class="stat-label">Messages:</span> {stats.get('user_messages', 0)} user / {stats.get('assistant_messages', 0)} assistant
                        </span>
                        <span class="stat-item">
                            <span class="stat-label">Tool Calls:</span> {total_tool_calls}
                        </span>
                        {cost_row}
                    </div>
                    <div class="stats-row">
                        <span class="stat-item">
                            <span class="stat-label">Input Tokens:</span> {total_input}
                        </span>
                        <span class="stat-item">
                            <span class="stat-label">Output Tokens:</span> {total_output}
                        </span>
                        {reasoning_row}
                        <span class="stat-item">
                            <span class="stat-label">Cache Read:</span> {cache_read}
                        </span>
                        {cache_write_item}
                        <span class="stat-item">
                            <span class="stat-label">Total:</span> {format_token_count(total_tokens)}
                        </span>
                    </div>
                    <div class="stats-row">
                        {tools_html}
                    </div>
                </div>
            </details>
        </div>
"""


def render_subagents_html(subagents):
    if not subagents:
        return ""
    items = "".join(
        f'<li><a href="{escape_html(s["path"])}.html">{escape_html(s["title"])}</a></li>\n'
        for s in subagents
    )
    return (
        '<div class="message subagent-section">\n'
        f'<h2>🤝 Subagent transcripts ({len(subagents)})</h2>\n<ul>\n{items}</ul>\n</div>\n'
    )


def render_subagents_markdown(subagents):
    if not subagents:
        return []
    lines = [f"## Subagent transcripts ({len(subagents)})", ""]
    for s in subagents:
        title = " ".join(re.sub(r"([\[\]\\])", r"\\\1", s["title"]).split())
        lines.append(f"- [{title}]({s['path']}.md)")
    return lines + ["", "---", ""]


def convert_to_html(meta, conversation, stats, config, subagents=()):
    project_name = meta.get("project_name") or "opencode"
    summary = generate_summary(conversation, project_name) if config.get("generate_summary", True) else ""
    title_format = config.get("title_format", "{project_name} Conversations")
    # OpenCode sessions already carry a meaningful title; prefer it and only
    # fall back to the templated/summary form when one is missing.
    session_title = (meta.get("title") or "").strip()
    if session_title:
        title = session_title
    else:
        title = title_format.format(project_name=project_name, summary=summary) or summary or "OpenCode session"

    html_template = get_html_template(config.get("theme", "auto"), config)

    content_html = ""
    for msg in conversation:
        content_html += render_message(msg, config)

    content_html += render_subagents_html(subagents)

    date_format = config.get("date_format", "%Y-%m-%d %H:%M:%S")
    formatted_timestamp = datetime.now(timezone.utc).strftime(date_format)

    created = formatted_timestamp
    if meta.get("time_created"):
        try:
            dt = datetime.fromtimestamp(int(meta["time_created"]) / 1000.0, tz=timezone.utc)
            created = dt.strftime(date_format)
        except (ValueError, TypeError, OSError):
            pass

    stats_html = render_stats_section(stats, config)

    result = html_template
    result = result.replace("{title}", escape_html(title))
    result = result.replace("{summary}", escape_html(summary))
    result = result.replace("{session_id}", escape_html(meta.get("id", "")))
    result = result.replace("{short_id}", escape_html((meta.get("id") or "session")[:12]))
    result = result.replace("{project_dir}", escape_html(meta.get("directory", "")))
    result = result.replace("{model}", escape_html(meta.get("model", "")))
    result = result.replace("{created}", created)
    result = result.replace("{timestamp}", formatted_timestamp)
    result = result.replace("{stats_section}", stats_html)
    result = result.replace("{content}", content_html)

    return result


# --------------------------------------------------------------------------
# Markdown rendering
# --------------------------------------------------------------------------

def render_markdown(meta, conversation, stats, subagents=()):
    lines = ["# OpenCode Conversation Export", ""]

    title = meta.get("title") or "OpenCode session"
    lines.append(f"**Title:** {title}")
    if meta.get("id"):
        lines.append(f"**Session ID:** `{meta['id']}`")
    if meta.get("directory"):
        lines.append(f"**Project:** `{meta['directory']}`")
    if meta.get("model"):
        lines.append(f"**Model:** `{meta['model']}`")
    if meta.get("agent"):
        lines.append(f"**Agent:** `{meta['agent']}`")

    if meta.get("time_created"):
        try:
            dt = datetime.fromtimestamp(int(meta["time_created"]) / 1000.0, tz=timezone.utc)
            lines.append(f"**Created (UTC):** {dt.strftime('%Y-%m-%d %H:%M:%S')}")
        except (ValueError, TypeError, OSError):
            pass
    if meta.get("time_updated"):
        try:
            dt = datetime.fromtimestamp(int(meta["time_updated"]) / 1000.0, tz=timezone.utc)
            lines.append(f"**Updated (UTC):** {dt.strftime('%Y-%m-%d %H:%M:%S')}")
        except (ValueError, TypeError, OSError):
            pass

    lines.append("")
    lines.append("---")
    lines.append("")

    # Stats block
    duration_str = format_duration(stats.get("duration_seconds"))
    total_tokens = stats.get("total_input_tokens", 0) + stats.get("total_output_tokens", 0)
    tool_usage = stats.get("tool_usage", Counter())
    total_tool_calls = sum(tool_usage.values())
    lines.append("## Statistics")
    lines.append("")
    lines.append(f"- **Duration:** {duration_str}")
    lines.append(f"- **Messages:** {stats.get('user_messages', 0)} user / {stats.get('assistant_messages', 0)} assistant")
    lines.append(f"- **Tool Calls:** {total_tool_calls}")
    lines.append(f"- **Input Tokens:** {format_token_count(stats.get('total_input_tokens', 0))}")
    lines.append(f"- **Output Tokens:** {format_token_count(stats.get('total_output_tokens', 0))}")
    if stats.get("reasoning_tokens", 0):
        lines.append(f"- **Reasoning Tokens:** {format_token_count(stats.get('reasoning_tokens', 0))}")
    if stats.get("cache_read_tokens", 0):
        lines.append(f"- **Cache Read:** {format_token_count(stats.get('cache_read_tokens', 0))}")
    if stats.get("cache_write_tokens", 0):
        lines.append(f"- **Cache Write:** {format_token_count(stats.get('cache_write_tokens', 0))}")
    lines.append(f"- **Total Tokens:** {format_token_count(total_tokens)}")
    if stats.get("cost", 0):
        lines.append(f"- **Cost:** {format_cost(stats.get('cost', 0))}")
    if tool_usage:
        top = tool_usage.most_common(8)
        tool_summary = ", ".join(f"{name} ({count})" for name, count in top)
        lines.append(f"- **Top Tools:** {tool_summary}")
    lines.append("")
    lines.append("---")
    lines.append("")

    lines.extend(render_subagents_markdown(subagents))

    for msg in conversation:
        role = "User" if msg["type"] == "user" else "Assistant"
        ts = format_timestamp(msg.get("timestamp", ""), {"time_format": "%Y-%m-%d %H:%M:%S"})
        lines.append(f"## {role} {f'({ts})' if ts else ''}".strip())
        lines.append("")

        if msg.get("reasoning"):
            lines.append("<details><summary>Reasoning</summary>")
            lines.append("")
            lines.append(msg["reasoning"])
            lines.append("")
            lines.append("</details>")
            lines.append("")

        for tool in msg.get("tools", []):
            name = tool.get("label", "tool")
            status = tool.get("status", "completed")
            lines.append(f"<details><summary>Tool: {name} ({status})</summary>")
            lines.append("")
            if tool.get("input"):
                lines.append("**Input:**")
                lines.append("```json")
                lines.append(tool["input"])
                lines.append("```")
                lines.append("")
            if tool.get("output"):
                lines.append("**Output:**")
                lines.append("```")
                lines.append(tool["output"])
                lines.append("```")
                lines.append("")
            lines.append("</details>")
            lines.append("")

        for patch in msg.get("patches", []):
            files = patch.get("files", [])
            hash_short = (patch.get("hash") or "")[:12]
            lines.append(f"<details><summary>Patch {hash_short} ({len(files)} files)</summary>")
            lines.append("")
            for f in files[:25]:
                lines.append(f"- `{f}`")
            if len(files) > 25:
                lines.append(f"- ... +{len(files) - 25} more")
            lines.append("")
            lines.append("</details>")
            lines.append("")

        if msg.get("content"):
            lines.append(msg["content"])
            lines.append("")

    return "\n".join(lines).strip() + "\n"


# --------------------------------------------------------------------------
# Output paths and index
# --------------------------------------------------------------------------

def get_output_directory(meta, config, override=None):
    if override:
        return Path(os.path.expanduser(override))
    central_location = config.get("central_export_location")
    if central_location:
        central_path = Path(os.path.expanduser(str(central_location)))
        project_name = meta.get("project_name") or "opencode"
        return central_path / project_name
    directory = meta.get("directory") or os.getcwd()
    output_subdir = config.get("output_dir", "artifacts/conversations/opencode")
    return Path(directory) / output_subdir


def build_output_path(output_dir, session_id, started_ms, ext):
    output_dir.mkdir(parents=True, exist_ok=True)
    if started_ms:
        try:
            ts = datetime.fromtimestamp(int(started_ms) / 1000.0, tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        except (ValueError, TypeError, OSError):
            ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    else:
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    sid = session_id or "session"
    short = sid[:12] if len(sid) > 12 else sid
    filename = f"{ts}_{short}.{ext}"
    return output_dir / filename


def write_session_export(base_path, meta, conversation, stats, config, output_format, subagents=()):
    """Write <base_path>.md and/or <base_path>.html. Returns the paths written."""
    written = []
    base_path.parent.mkdir(parents=True, exist_ok=True)
    if output_format in ("md", "both"):
        path = base_path.with_suffix(".md")
        path.write_text(render_markdown(meta, conversation, stats, subagents), encoding="utf-8")
        written.append(str(path))
    if output_format in ("html", "both"):
        path = base_path.with_suffix(".html")
        path.write_text(convert_to_html(meta, conversation, stats, config, subagents), encoding="utf-8")
        written.append(str(path))
    return written


def write_session_index(all_sessions, output_dir, config):
    """Write a sessions_index.md summarizing all exported sessions."""
    output_dir.mkdir(parents=True, exist_ok=True)
    index_path = output_dir / "sessions_index.md"

    lines = ["# OpenCode Sessions Index", ""]
    lines.append(f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    lines.append(f"Total sessions: {len(all_sessions)}")
    lines.append("")
    lines.append("| Updated (UTC) | Title | Model | Messages | Tokens | Cost | Session ID |")
    lines.append("|---------------|-------|-------|---------|--------|------|------------|")

    for entry in all_sessions:
        meta = entry["meta"]
        stats = entry["stats"]
        updated = ""
        if meta.get("time_updated"):
            try:
                dt = datetime.fromtimestamp(int(meta["time_updated"]) / 1000.0, tz=timezone.utc)
                updated = dt.strftime("%Y-%m-%d %H:%M")
            except (ValueError, TypeError, OSError):
                pass
        title = (meta.get("title") or "").replace("|", "\\|")
        if not title:
            title = meta.get("project_name") or "—"
        total_tokens = stats.get("total_input_tokens", 0) + stats.get("total_output_tokens", 0)
        msgs = stats.get("user_messages", 0) + stats.get("assistant_messages", 0)
        lines.append(
            f"| {updated} | {title} | `{meta.get('model','')}` | "
            f"{msgs} | {format_token_count(total_tokens)} | "
            f"{format_cost(stats.get('cost', 0))} | `{meta.get('id','')}` |"
        )

    lines.append("")
    with open(index_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return str(index_path)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def parse_since(value):
    if not value:
        return None
    value = value.strip().lower()
    if value == "today":
        dt = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        return dt.timestamp()
    try:
        dt = datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        pass
    try:
        dt = datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        print(f"Could not parse --since value: {value}", file=sys.stderr)
        sys.exit(2)


def export_one(conn, session_row, config, output_override, output_format):
    """Export a main session and, beside it, every subagent session under it."""
    meta, conversation, stats = parse_session(conn, session_row, config)
    children = [parse_session(conn, r, config) for r in find_subagents(conn, session_row["id"])]
    children = [c for c in children if c[1]]
    if not conversation and not children:
        return None

    output_dir = get_output_directory(meta, config, output_override)
    main_path = build_output_path(output_dir, meta["id"], meta["time_created"], "md").with_suffix("")
    sub_dir = f"{main_path.name}_subagents"

    # Full ids: subagents started together share a timestamp and an id prefix.
    subagents = [{"path": f"{sub_dir}/{m['id']}", "title": m["title"] or m["id"]} for m, _, _ in children]
    written = write_session_export(main_path, meta, conversation, stats, config, output_format, subagents)
    for child_meta, child_conversation, child_stats in children:
        written += write_session_export(
            output_dir / sub_dir / child_meta["id"],
            child_meta, child_conversation, child_stats, config, output_format)
    return {"meta": meta, "stats": stats, "output_dir": output_dir, "written": written}


def main():
    parser = argparse.ArgumentParser(
        description="Export OpenCode sessions to Markdown/HTML from the SQLite database."
    )
    parser.add_argument("--latest", action="store_true", help="Export the latest session")
    parser.add_argument("--session", help="Session ID (exact or substring) to export")
    parser.add_argument("--all", action="store_true", help="Export all sessions")
    parser.add_argument("--since", help="Export sessions updated since (YYYY-MM-DD or 'today')")
    parser.add_argument("--project", help="Filter sessions by project directory substring")
    parser.add_argument("--limit", type=int, help="Limit number of sessions (with --all)")
    parser.add_argument("--index", action="store_true", help="Generate a sessions_index.md")
    parser.add_argument("--output", help="Output directory (overrides config/output_dir)")
    parser.add_argument("--format", choices=["md", "html", "both"], help="Export format")
    parser.add_argument("--db", help="Path to the OpenCode SQLite database")
    parser.add_argument("--list", action="store_true", help="List available sessions and exit")
    parser.add_argument("--config", help="Path to config file")
    args = parser.parse_args()

    config = load_config(args.config)
    db_path = resolve_db_path(args.db)

    try:
        conn = open_db(db_path)
    except FileNotFoundError as e:
        print(str(e), file=sys.stderr)
        return 1

    since_ts = parse_since(args.since)

    if args.list:
        rows = list_sessions(conn, since=since_ts, project_filter=args.project)
        print(f"Found {len(rows)} session(s) in {db_path}")
        print(f"{'Updated':<20} {'Title':<40} {'Model':<20} {'Session ID'}")
        print("-" * 100)
        for r in rows[:50]:
            try:
                dt = datetime.fromtimestamp(int(r["time_updated"]) / 1000.0, tz=timezone.utc)
                updated = dt.strftime("%Y-%m-%d %H:%M")
            except (ValueError, TypeError, OSError):
                updated = "?"
            model_json = safe_json(r.get("model"), {}) or {}
            title = (r.get("title") or "")[:38]
            print(f"{updated:<20} {title:<40} {model_json.get('id',''):<20} {r['id']}")
        if len(rows) > 50:
            print(f"... and {len(rows) - 50} more")
        return 0

    output_format = args.format or os.getenv("OPENCODE_EXPORT_FORMAT") or "html"
    if output_format not in ("md", "html", "both"):
        print(f"Invalid format: {output_format}", file=sys.stderr)
        return 2

    exported = []
    index_dir = None

    if args.session:
        row = find_session_row(conn, args.session)
        if not row:
            print(f"Session not found: {args.session}", file=sys.stderr)
            return 1
        row = root_sessions(conn, [row])[0]
        result = export_one(conn, row, config, args.output, output_format)
        if not result:
            print(f"Session has no content: {args.session}", file=sys.stderr)
            return 1
        exported.append(result)
        index_dir = result["output_dir"]
    elif args.all or args.index or since_ts is not None or args.project:
        rows = list_sessions(conn, since=since_ts, project_filter=args.project)
        index_only = args.index and not args.all and since_ts is None and not args.project
        if not index_only:
            rows = root_sessions(conn, rows)
        if args.limit:
            rows = rows[: args.limit]
        if not rows:
            print("No sessions found matching the criteria.", file=sys.stderr)
            return 1
        if index_only:
            # Just list sessions for the index without re-exporting
            for row in rows:
                meta, conversation, stats = parse_session(conn, row, config)
                if not conversation:
                    continue
                exported.append({"meta": meta, "stats": stats, "output_dir": None, "written": []})
        else:
            for row in rows:
                result = export_one(conn, row, config, args.output, output_format)
                if result:
                    exported.append(result)
        if exported:
            index_dir = get_output_directory(exported[0]["meta"], config, args.output)
    elif args.latest:
        rows = list_sessions(conn)
        if not rows:
            print("No sessions found in the database.", file=sys.stderr)
            return 1
        result = export_one(conn, root_sessions(conn, rows[:1])[0], config, args.output, output_format)
        if not result:
            print("Latest session has no content.", file=sys.stderr)
            return 1
        exported.append(result)
        index_dir = result["output_dir"]
    else:
        # Default: export latest session (matches codex --latest default behaviour)
        rows = list_sessions(conn)
        if not rows:
            print("No sessions found in the database.", file=sys.stderr)
            return 1
        result = export_one(conn, root_sessions(conn, rows[:1])[0], config, args.output, output_format)
        if result:
            exported.append(result)
            index_dir = result["output_dir"]

    for entry in exported:
        for path in entry.get("written", []):
            print(path)

    if args.index and index_dir:
        index_path = write_session_index(exported, Path(index_dir), config)
        print(index_path)

    conn.close()
    return 0


def run():
    try:
        return main()
    except (UnsupportedDatabase, sqlite3.OperationalError) as e:
        if isinstance(e, UnsupportedDatabase) or "no such" in str(e):
            print(f"Unrecognised OpenCode database format ({e}). "
                  "OpenCode may have changed it; this exporter needs updating.", file=sys.stderr)
        else:
            print(f"Could not read the OpenCode database: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
