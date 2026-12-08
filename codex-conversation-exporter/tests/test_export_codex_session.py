"""Tests for export_codex_session.py against small synthetic session files.

Run:  python -B -m pytest -p no:cacheprovider codex-conversation-exporter/tests

Each test gets its own new folder under <repo>/artifacts/tmp/ (gitignored).
Nothing is ever deleted and the real ~/.codex is never read.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "export_codex_session.py"
WORK = ROOT.parent / "artifacts" / "tmp" / "codex-export-tests"
TS = "2026-12-01T10:00:00.000Z"


def meta(sid, **extra):
    return {"timestamp": TS, "type": "session_meta",
            "payload": {"id": sid, "timestamp": TS, "cwd": "/project", "source": "cli", **extra}}


def spawned(sid, parent, path="/root/reviewer", nick="Ada"):
    return meta(sid, parent_thread_id=parent, agent_path=path, agent_nickname=nick, source={
        "subagent": {"thread_spawn": {"parent_thread_id": parent, "depth": 1,
                                      "agent_path": path, "agent_nickname": nick}}})


def guardian(sid, parent):
    return meta(sid, parent_thread_id=parent, source={"subagent": {"other": "guardian"}})


def item(**payload):
    return {"timestamp": TS, "type": "response_item", "payload": payload}


def say(text, role="user"):
    kind = "input_text" if role == "user" else "output_text"
    return item(type="message", role=role, content=[{"type": kind, "text": text}])


class Env:
    def __init__(self):
        WORK.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(dir=WORK))
        self.home = self.dir / "codex"
        self.out = self.dir / "out"
        self.clock = 1796400000

    def write(self, sid, *records):
        """Each file is newer than the one before it."""
        p = self.home / "sessions" / "2026" / "12" / "01" / f"rollout-2026-12-01T10-00-00-{sid}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps(r) + "\n" for r in records))
        self.clock += 10
        os.utime(p, (self.clock, self.clock))
        return p

    def export(self, *args):
        r = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--output", str(self.out), "--format", "both", *args],
            env={**os.environ, "CODEX_HOME": str(self.home)},
            capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stdout + r.stderr
        return r

    def top(self, ext="md"):
        return sorted(self.out.glob(f"*.{ext}"))

    def subs(self, ext="md"):
        return sorted(self.out.glob(f"*_subagents/*.{ext}"))

    def text(self, ext="md"):
        (only,) = self.top(ext)
        return only.read_text()


@pytest.fixture
def env():
    return Env()


@pytest.fixture
def family(env):
    env.write("main-1", meta("main-1"), say("main request"))
    env.write("sub-a", spawned("sub-a", "main-1", "/root/reviewer<x>"), say("task for sub-a"))
    env.write("sub-b", spawned("sub-b", "main-1", "/root/builder"), say("task for sub-b"))
    env.write("guard-1", guardian("guard-1", "main-1"), say("guardian noise"))
    env.write("other", meta("other"), say("unrelated"))
    return env


# ---- subagents ------------------------------------------------------------

@pytest.mark.parametrize("ext", ["md", "html"])
def test_subagents_are_exported_beside_the_main_page(family, ext):
    family.export("--session", "main-1")
    assert "main request" in family.text(ext)
    assert [p.stem for p in family.subs(ext)] == ["sub-a", "sub-b"]
    for p in family.subs(ext):
        assert f"task for {p.stem}" in p.read_text()


@pytest.mark.parametrize("ext", ["md", "html"])
def test_main_page_links_to_each_subagent(family, ext):
    family.export("--session", "main-1")
    for p in family.subs(ext):
        rel = f"{p.parent.name}/{p.name}"
        assert (f'href="{rel}"' if ext == "html" else f"]({rel})") in family.text(ext)


def test_subagent_name_is_escaped_in_html(family):
    family.export("--session", "main-1")
    assert "reviewer&lt;x&gt; (Ada)" in family.text("html")


def test_exporting_a_subagent_exports_its_main_session(family):
    family.export("--session", "sub-a")
    assert "main request" in family.text() and len(family.subs()) == 2


def test_subagent_given_by_file_path_exports_its_main_session(family):
    path = family.write("sub-c", spawned("sub-c", "main-1"), say("x"))
    family.export("--session", str(path))
    assert "main request" in family.text() and len(family.subs()) == 3


@pytest.mark.parametrize("newest", [spawned("z", "main-1"), guardian("z", "main-1")])
def test_latest_gives_the_main_conversation(env, newest):
    env.write("main-1", meta("main-1"), say("main request"))
    env.write("z", newest, say("side work"))
    env.export("--latest")
    assert "main request" in env.text()


def test_nested_subagents_are_included(family):
    family.write("deep", spawned("deep", "sub-a"), say("deep task"))
    family.export("--session", "deep")
    assert "main request" in family.text() and len(family.subs()) == 3


def test_subagent_with_missing_parent_is_exported_alone(env):
    env.write("lost", spawned("lost", "gone"), say("alone"))
    env.export("--session", "lost")
    assert "alone" in env.text()


def test_forked_subagent_does_not_overwrite_its_parent(env):
    # A forked subagent's file repeats the parent's session_meta on line 2.
    env.write("main-1", meta("main-1"), say("main request"))
    env.write("sub-a", spawned("sub-a", "main-1"), meta("main-1"), say("forked task"))
    env.export("--session", "main-1")
    assert "main request" in env.text()
    assert "Session ID: sub-a" in env.subs()[0].read_text()


def test_session_without_subagents_has_no_section(family):
    family.export("--session", "other")
    assert "Subagent transcripts" not in family.text() + family.text("html")
    assert family.subs() == []


# ---- tool formats ---------------------------------------------------------

@pytest.mark.parametrize("ext", ["md", "html"])
def test_custom_tool_calls_are_exported(env, ext):
    env.write("s", meta("s"), say("ok", "assistant"),
              item(type="custom_tool_call", call_id="c", name="exec", input="run-this"),
              item(type="custom_tool_call_output", call_id="c", output="it-printed-this"))
    env.export("--session", "s")
    for want in ("exec", "run-this", "it-printed-this"):
        assert want in env.text(ext)


@pytest.mark.parametrize("prefix", ["custom_tool_call", "function_call"])
def test_tool_output_given_as_a_list(env, prefix):
    env.write("s", meta("s"), say("ok", "assistant"),
              item(type=prefix, call_id="c", name="exec", input="in", arguments="in"),
              item(type=prefix + "_output", call_id="c", output=[
                  {"type": "input_text", "text": "part-one"},
                  {"type": "input_image", "image_url": "data:xyz"},
                  {"type": "input_text", "text": "part-two"}]))
    env.export("--session", "s")
    assert "part-one" in env.text() and "part-two" in env.text()
    assert "data:xyz" not in env.text()


def test_message_between_agents_is_exported(env):
    env.write("s", meta("s"), say("hi"),
              item(type="agent_message", author="/root/reviewer", recipient="/root",
                   content=[{"type": "input_text", "text": "review finished"}]))
    env.export("--session", "s")
    assert "review finished" in env.text() and "/root/reviewer" in env.text()


# ---- old session files ----------------------------------------------------

def test_old_file_without_session_id_is_not_taken_as_a_parent(env):
    env.write("ancient", {"id": "ancient", "timestamp": TS})
    env.write("main-1", meta("main-1"), say("main request"))
    env.export("--session", "main-1")
    assert "main request" in env.text()
