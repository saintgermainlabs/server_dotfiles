"""Tests for scrub-exit-prompt (dot_local/bin/executable_scrub-exit-prompt).

Covers is_exit_e() classification and scrub() transcript rewriting: dropping
bare `e` user turns and re-parenting their children.
"""

import importlib.util
import json
import os
import tempfile
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

# Import the script as a module (no .py extension).
_SCRIPT = str(Path(__file__).resolve().parent.parent / "dot_local" / "bin" / "executable_scrub-exit-prompt")
_spec = importlib.util.spec_from_loader("scrub_exit_prompt", SourceFileLoader("scrub_exit_prompt", _SCRIPT))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
is_exit_e = mod.is_exit_e
scrub = mod.scrub


# ── is_exit_e ────────────────────────────────────────────────────────────────


class TestIsExitE:
    def test_valid_exit_e(self):
        obj = {"type": "user", "message": {"content": "e"}, "uuid": "abc-123"}
        assert is_exit_e(obj)

    def test_wrong_type(self):
        obj = {"type": "assistant", "message": {"content": "e"}, "uuid": "abc"}
        assert not is_exit_e(obj)

    def test_wrong_content(self):
        obj = {"type": "user", "message": {"content": "hello"}, "uuid": "abc"}
        assert not is_exit_e(obj)

    def test_missing_uuid(self):
        obj = {"type": "user", "message": {"content": "e"}}
        assert not is_exit_e(obj)

    def test_missing_message(self):
        obj = {"type": "user", "uuid": "abc"}
        assert not is_exit_e(obj)

    def test_message_not_dict(self):
        obj = {"type": "user", "message": "e", "uuid": "abc"}
        assert not is_exit_e(obj)

    def test_not_a_dict(self):
        assert not is_exit_e("string")
        assert not is_exit_e(42)
        assert not is_exit_e(None)
        assert not is_exit_e([])

    def test_empty_content_string(self):
        obj = {"type": "user", "message": {"content": ""}, "uuid": "abc"}
        assert not is_exit_e(obj)

    def test_content_e_with_whitespace(self):
        obj = {"type": "user", "message": {"content": " e "}, "uuid": "abc"}
        assert not is_exit_e(obj)


# ── scrub ────────────────────────────────────────────────────────────────────


def _write_jsonl(path, records):
    with open(path, "w") as f:
        for rec in records:
            f.write(json.dumps(rec, separators=(",", ":"), ensure_ascii=False) + "\n")


def _read_jsonl(path):
    out = []
    with open(path) as f:
        for line in f:
            s = line.strip()
            if s:
                out.append(json.loads(s))
    return out


class TestScrub:
    def test_noop_when_no_exit_e(self, tmp_path):
        p = tmp_path / "transcript.jsonl"
        records = [
            {"type": "user", "message": {"content": "hello"}, "uuid": "u1"},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "hi"}]}, "uuid": "a1", "parentUuid": "u1"},
        ]
        _write_jsonl(p, records)
        original = p.read_text()
        scrub(str(p))
        assert p.read_text() == original

    def test_removes_exit_e_line(self, tmp_path):
        p = tmp_path / "transcript.jsonl"
        records = [
            {"type": "user", "message": {"content": "hello"}, "uuid": "u1"},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "hi"}]}, "uuid": "a1", "parentUuid": "u1"},
            {"type": "user", "message": {"content": "e"}, "uuid": "u2", "parentUuid": "a1"},
        ]
        _write_jsonl(p, records)
        scrub(str(p))
        result = _read_jsonl(p)
        assert len(result) == 2
        assert all(r.get("message", {}).get("content") != "e" for r in result)

    def test_reparents_children_of_exit_e(self, tmp_path):
        p = tmp_path / "transcript.jsonl"
        records = [
            {"type": "user", "message": {"content": "hello"}, "uuid": "u1"},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "hi"}]}, "uuid": "a1", "parentUuid": "u1"},
            {"type": "user", "message": {"content": "e"}, "uuid": "u2", "parentUuid": "a1"},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "No response requested."}]}, "uuid": "a2", "parentUuid": "u2"},
        ]
        _write_jsonl(p, records)
        scrub(str(p))
        result = _read_jsonl(p)
        assert len(result) == 3
        # a2 should now point to a1 (u2's parent), not u2
        reparented = [r for r in result if r["uuid"] == "a2"][0]
        assert reparented["parentUuid"] == "a1"

    def test_multiple_exit_e_lines(self, tmp_path):
        p = tmp_path / "transcript.jsonl"
        records = [
            {"type": "user", "message": {"content": "hello"}, "uuid": "u1"},
            {"type": "user", "message": {"content": "e"}, "uuid": "e1", "parentUuid": "u1"},
            {"type": "user", "message": {"content": "world"}, "uuid": "u2", "parentUuid": "e1"},
            {"type": "user", "message": {"content": "e"}, "uuid": "e2", "parentUuid": "u2"},
        ]
        _write_jsonl(p, records)
        scrub(str(p))
        result = _read_jsonl(p)
        assert len(result) == 2
        uuids = {r["uuid"] for r in result}
        assert "e1" not in uuids
        assert "e2" not in uuids
        # u2 was child of e1 → reparented to u1
        u2_rec = [r for r in result if r["uuid"] == "u2"][0]
        assert u2_rec["parentUuid"] == "u1"

    def test_noop_on_missing_file(self, tmp_path):
        scrub(str(tmp_path / "nonexistent.jsonl"))  # should not raise

    def test_noop_on_empty_file(self, tmp_path):
        p = tmp_path / "empty.jsonl"
        p.write_text("")
        scrub(str(p))
        assert p.read_text() == ""

    def test_preserves_untouched_lines_verbatim(self, tmp_path):
        p = tmp_path / "transcript.jsonl"
        # Deliberately use non-compact JSON with spaces to verify verbatim pass-through.
        line1 = '{"type": "user", "message": {"content": "hello"}, "uuid": "u1"}\n'
        line2 = '{"type":"user","message":{"content":"e"},"uuid":"e1","parentUuid":"u1"}\n'
        p.write_text(line1 + line2)
        scrub(str(p))
        result = p.read_text()
        # line1 should be preserved exactly (verbatim)
        assert result.startswith(line1.rstrip("\n"))

    def test_atomic_write(self, tmp_path):
        p = tmp_path / "transcript.jsonl"
        records = [
            {"type": "user", "message": {"content": "e"}, "uuid": "e1"},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "ok"}]}, "uuid": "a1", "parentUuid": "e1"},
        ]
        _write_jsonl(p, records)
        scrub(str(p))
        # No temp files should linger
        files = list(tmp_path.iterdir())
        assert len(files) == 1
        assert files[0].name == "transcript.jsonl"
