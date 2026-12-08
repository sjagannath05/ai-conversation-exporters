"""Tests for export_opencode_session.py against small synthetic databases.

Run:  python -B -m pytest -p no:cacheprovider opencode-conversation-exporter/tests

Each test gets its own new folder under <repo>/artifacts/tmp/ (gitignored).
Nothing is ever deleted and the real OpenCode database is never opened.
"""

import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "export_opencode_session.py"
WORK = ROOT.parent / "artifacts" / "tmp" / "opencode-export-tests"

T0 = 1796400000000

SESSION_COLS = """id text primary key, project_id text, parent_id text, slug text,
    directory text, title text, version text, share_url text, cost real default 0,
    model text, agent text, metadata text,
    tokens_input integer default 0, tokens_output integer default 0,
    tokens_reasoning integer default 0, tokens_cache_read integer default 0,
    tokens_cache_write integer default 0,
    time_created integer, time_updated integer, time_archived integer"""

LEGACY = f"""
create table session ({SESSION_COLS});
create table message (id text primary key, session_id text, time_created integer,
    time_updated integer, data text);
create table part (id text primary key, message_id text, session_id text,
    time_created integer, time_updated integer, data text);
"""
V2 = f"""
create table session_v2 ({SESSION_COLS}, fork_session_id text);
create table session_message (id text primary key, session_id text, type text,
    seq integer, time_created integer, time_updated integer, data text);
create table session_part (message_id text, session_id text, ordinal integer,
    type text, call_id text, time_created integer, time_updated integer, data text,
    primary key (message_id, ordinal));
"""


class Env:
    def __init__(self, schema):
        WORK.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(dir=WORK))
        self.out = self.dir / "out"
        self.db = self.dir / "opencode.db"
        self.conn = sqlite3.connect(self.db)
        self.conn.executescript(schema)
        self.seq = 0

    def session(self, sid, parent=None, table="session_v2", title="A title", t=T0, updated=None):
        self.conn.execute(
            f"insert into {table} (id, parent_id, directory, title, time_created, time_updated)"
            " values (?,?,?,?,?,?)",
            (sid, parent, str(self.dir / "project"), title, t, updated or t),
        )
        self.conn.commit()

    def msg(self, sid, type_, t=T0, parts=(), **data):
        self.seq += 1
        mid = f"msg_{self.seq}"
        self.conn.execute("insert into session_message values (?,?,?,?,?,?,?)",
                          (mid, sid, type_, self.seq, t, t, json.dumps(data)))
        for i, p in enumerate(parts):
            self.conn.execute("insert into session_part values (?,?,?,?,?,?,?,?)",
                              (mid, sid, i, p["type"], None, t, t, json.dumps(p)))
        self.conn.commit()

    def legacy_msg(self, sid, role, text, t=T0):
        self.seq += 1
        mid = f"old_{self.seq}"
        self.conn.execute("insert into message values (?,?,?,?,?)",
                          (mid, sid, t, t, json.dumps({"role": role})))
        self.conn.execute("insert into part values (?,?,?,?,?,?)",
                          ("p" + mid, mid, sid, t, t, json.dumps({"type": "text", "text": text})))
        self.conn.commit()

    def run(self, *args, fmt="both"):
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--db", str(self.db),
             "--config", str(self.dir / "none.json"), "--output", str(self.out),
             "--format", fmt, *args],
            capture_output=True, text=True, timeout=60)

    def export(self, *args):
        r = self.run(*args)
        assert r.returncode == 0, r.stderr
        return r

    def top(self, ext="md"):
        return sorted(self.out.glob(f"*.{ext}"))

    def subs(self, ext="md"):
        return sorted(self.out.glob(f"*_subagents/*.{ext}"))

    def text(self):
        (only,) = self.top()
        return only.read_text()


def tool(name="shell", status="completed", **state):
    return {"type": "tool", "id": "c1", "name": name, "state": {"status": status, **state}}


@pytest.fixture
def v2():
    return Env(LEGACY + V2)


@pytest.fixture
def family(v2):
    """One main session with two subagents that share a creation second and id prefix."""
    v2.session("ses_main0001aaa", title="Main work")
    v2.msg("ses_main0001aaa", "user", text="do it")
    for s in ("ses_child001aaa", "ses_child001bbb"):
        v2.session(s, parent="ses_main0001aaa", title=f"Helper <{s[-3:]}>", updated=T0 + 9000)
        v2.msg(s, "user", text=f"task for {s}")
    return v2


# ---- OpenCode 2 messages --------------------------------------------------

def test_session_only_in_new_tables_is_exported(v2):
    v2.session("ses_new00001")
    v2.msg("ses_new00001", "user", text="hello from the user")
    v2.export("--session", "ses_new00001")
    assert "hello from the user" in v2.text()


def test_assistant_text_and_tool_from_session_part(v2):
    v2.session("s")
    v2.msg("s", "assistant", content=[], parts=[
        {"type": "text", "text": "the reply"},
        tool(input={"command": "ls -la"}, content=[{"type": "text", "text": "file-listing"}])])
    v2.export("--session", "s")
    for want in ("the reply", "Tool: shell (completed)", "ls -la", "file-listing"):
        assert want in v2.text()


def test_assistant_content_stored_inline_in_message(v2):
    v2.session("s")
    v2.msg("s", "assistant", content=[
        {"type": "text", "text": "inline reply"},
        tool("bash", input={"command": "pwd"}, content=[{"type": "text", "text": "inline-output"}])])
    v2.export("--session", "s")
    for want in ("inline reply", "Tool: bash", "inline-output"):
        assert want in v2.text()


def test_failed_tool_shows_its_error(v2):
    v2.session("s")
    v2.msg("s", "assistant", content=[tool(status="error", input={}, error={"type": "x", "message": "No such file"})])
    v2.export("--session", "s")
    assert "(error)" in v2.text() and "No such file" in v2.text()


def test_failed_turn_shows_its_error(v2):
    v2.session("s")
    v2.msg("s", "assistant", content=[], error={"type": "provider.error", "message": "rate limited"})
    v2.export("--session", "s")
    assert "provider.error: rate limited" in v2.text()


def test_messages_follow_seq_order(v2):
    v2.session("s")
    v2.msg("s", "user", text="FIRST", t=T0 + 500)
    v2.msg("s", "user", text="SECOND", t=T0)
    v2.export("--session", "s")
    assert v2.text().index("FIRST") < v2.text().index("SECOND")


def test_background_result_is_shown_but_not_counted(v2):
    v2.session("s")
    v2.msg("s", "user", text="go")
    v2.msg("s", "synthetic", text="job-output", description="make test")
    v2.export("--session", "s")
    assert "job-output" in v2.text()
    assert "1 user / 0 assistant" in v2.text()
    assert "**Tool Calls:** 0" in v2.text()


def test_compaction_summary_is_shown(v2):
    v2.session("s")
    v2.msg("s", "compaction", status="completed", summary="what-happened-so-far")
    v2.export("--session", "s")
    assert "what-happened-so-far" in v2.text()


def test_internal_rows_are_hidden(v2):
    v2.session("s")
    v2.msg("s", "user", text="go")
    v2.msg("s", "system", text="SYSTEM-NOISE")
    v2.msg("s", "idle", outcome="succeeded")
    v2.export("--session", "s")
    assert "SYSTEM-NOISE" not in v2.text()


# ---- old and new tables together ------------------------------------------

def test_list_merges_both_tables_without_duplicates(v2):
    v2.session("ses_both", table="session")
    v2.session("ses_both")
    v2.session("ses_old", table="session")
    v2.session("ses_new")
    r = v2.export("--list")
    assert "Found 3 session(s)" in r.stdout


def test_migrated_session_keeps_old_rendering(v2):
    v2.session("s", table="session")
    v2.session("s")
    v2.legacy_msg("s", "user", "old copy")
    v2.msg("s", "user", text="new copy")
    v2.export("--session", "s")
    assert "old copy" in v2.text() and "new copy" not in v2.text()


def test_session_continued_after_migration_uses_new_tables(v2):
    v2.session("s", table="session")
    v2.session("s")
    v2.legacy_msg("s", "user", "old copy")
    v2.msg("s", "user", text="migrated copy")
    v2.msg("s", "user", text="later message", t=T0 + 60000)
    v2.export("--session", "s")
    assert "later message" in v2.text() and "migrated copy" in v2.text()
    assert "old copy" not in v2.text()


def test_database_with_only_old_tables_still_works():
    env = Env(LEGACY)
    env.session("s", table="session")
    env.legacy_msg("s", "user", "legacy hello")
    env.export("--session", "s")
    assert "legacy hello" in env.text()


def test_database_with_only_new_tables_works():
    env = Env(V2)
    env.session("s")
    env.msg("s", "user", text="hi")
    env.export("--session", "s")


@pytest.mark.parametrize("schema", [
    "create table something_else (id text);",
    "create table session_v2 (id text); create table session_message (id text);"
    " create table session_part (message_id text);",
])
def test_unknown_database_format_is_a_clear_error(schema):
    r = Env(schema).run("--latest")
    assert r.returncode == 1
    assert "database format" in r.stderr and "Traceback" not in r.stderr


# ---- subagents ------------------------------------------------------------

@pytest.mark.parametrize("ext", ["md", "html"])
def test_subagents_are_exported_beside_the_main_page(family, ext):
    family.export("--session", "ses_main0001aaa")
    assert len(family.top(ext)) == 1
    subs = family.subs(ext)
    assert len(subs) == 2  # same second + same prefix must not overwrite each other
    for p in subs:
        assert f"task for {p.stem}" in p.read_text()


@pytest.mark.parametrize("ext", ["md", "html"])
def test_main_page_links_resolve(family, ext):
    family.export("--session", "ses_main0001aaa")
    page = family.top(ext)[0].read_text()
    for p in family.subs(ext):
        rel = f"{p.parent.name}/{p.name}"
        assert (f'href="{rel}"' if ext == "html" else f"]({rel})") in page


def test_subagent_titles_are_escaped_in_html(family):
    family.export("--session", "ses_main0001aaa")
    page = family.top("html")[0].read_text()
    assert "Helper &lt;aaa&gt;" in page and "Helper <aaa>" not in page


def test_exporting_a_subagent_exports_its_main_session(family):
    family.export("--session", "ses_child001aaa")
    assert "Main work" in family.text()
    assert len(family.subs()) == 2


@pytest.mark.parametrize("args", [["--all"], ["--latest"], [], ["--since", "2020-01-01"]])
def test_bulk_exports_write_each_session_once(family, args):
    family.export(*args)
    assert len(family.top()) == 1 and len(family.subs()) == 2


def test_nested_subagents_are_included(family):
    family.session("ses_grandchild", parent="ses_child001aaa")
    family.msg("ses_grandchild", "user", text="deep")
    family.export("--session", "ses_grandchild")
    assert len(family.top()) == 1 and len(family.subs()) == 3


def test_subagent_with_missing_parent_is_exported_alone(v2):
    v2.session("ses_orphan", parent="ses_gone")
    v2.msg("ses_orphan", "user", text="alone")
    v2.export("--all")
    assert "alone" in v2.text()


def test_empty_subagent_is_skipped(family):
    family.session("ses_empty", parent="ses_main0001aaa")
    family.export("--session", "ses_main0001aaa")
    assert len(family.subs()) == 2


def test_main_page_keeps_existing_filename(v2):
    v2.session("ses_abcdefghijkl")
    v2.msg("ses_abcdefghijkl", "user", text="x")
    v2.export("--all")
    assert v2.top()[0].name.endswith("Z_ses_abcdefgh.md")
