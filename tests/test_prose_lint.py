"""Tests for prose-lint."""

from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path
from unittest.mock import patch

from prose_lint.cli import main
from prose_lint.markdown_spans import mask_non_prose
from prose_lint.rules import check_text, fix_text


def test_mask_non_prose_preserves_lines_and_masks_regions() -> None:
    text = (
        "---\n"
        "title: Certainly!\n"
        "---\n"
        "Hello `Certainly!` and ``\u201cquoted\u201d`` world.\n"
        "See https://example.com/\u201ctest\u201d for details.\n"
        "```python\n"
        "x = \u201cCertainly!\u201d\n"
        "```\n"
        "~~~~\n"
        "```\n"
        "I hope this helps\n"
        "~~~~\n"
        "Final line.\n"
    )
    masked = mask_non_prose(text)
    assert len(masked) == len(text.splitlines())
    assert masked[1].strip() == ""
    assert "Certainly!" not in masked[3]
    assert "\u201c" not in masked[3]
    assert "https://" not in masked[4]
    assert "\u201c" not in masked[4]
    assert masked[6].strip() == ""
    assert masked[10].strip() == ""
    assert masked[12] == "Final line."


def test_prs001_chatbot_artifacts() -> None:
    text = "Certainly! Here is the updated guide.\n`Certainly!` in code.\n"
    findings = check_text("doc.md", text)
    rules = [f.rule for f in findings]
    assert rules == ["PRS001", "PRS001"]
    assert findings[0].line == 1
    assert findings[0].col == 1
    assert findings[1].line == 1


def test_prs002_curly_quotes() -> None:
    text = "Use \u201cstraight\u201d quotes, not \u2018curly\u2019.\n`keep \u201ccode\u201d`\n"
    findings = check_text("doc.md", text)
    assert len(findings) == 4
    assert all(f.rule == "PRS002" for f in findings)
    assert all(f.line == 1 for f in findings)


def test_prs003_heading_emojis() -> None:
    text = "## \U0001f680 Launch Plan\nBody with \U0001f680 emoji is ok.\n"
    findings = check_text("doc.md", text)
    assert len(findings) == 1
    assert findings[0].rule == "PRS003"
    assert findings[0].line == 1


def test_prs004_echo_bullets() -> None:
    text = (
        "- **Performance:** Performance improved by 20%.\n"
        "* **Security:** Encryption is enabled.\n"
    )
    findings = check_text("doc.md", text)
    assert len(findings) == 1
    assert findings[0].rule == "PRS004"
    assert findings[0].line == 1


def test_fix_text_preserves_code_blocks() -> None:
    text = (
        "Hello \u201cworld\u201d and \u2018test\u2019.\n"
        "```python\n"
        "s = \u201ckeep me\u201d\n"
        "```\n"
        "Inline `\u201calso keep\u201d`.\n"
    )
    fixed = fix_text(text)
    assert 'Hello "world" and \'test\'.' in fixed
    assert "s = \u201ckeep me\u201d" in fixed
    assert "`\u201calso keep\u201d`" in fixed


def test_cli_fix_dry_run_and_inplace(tmp_path: Path, capsys) -> None:
    doc = tmp_path / "note.md"
    doc.write_text("Say \u201chi\u201d.\n", encoding="utf-8")

    rc_dry = main(["fix", "--root", str(tmp_path), "--dry-run", str(doc)])
    assert rc_dry == 0
    out_dry = capsys.readouterr().out
    assert '-Say \u201chi\u201d.' in out_dry
    assert '+Say "hi".' in out_dry
    assert doc.read_text(encoding="utf-8") == "Say \u201chi\u201d.\n"

    rc_fix = main(["fix", "--root", str(tmp_path), str(doc)])
    assert rc_fix == 0
    out_fix = capsys.readouterr().out
    assert "fixed: note.md" in out_fix
    assert doc.read_text(encoding="utf-8") == 'Say "hi".\n'


def test_cli_check_formats(tmp_path: Path, capsys) -> None:
    doc = tmp_path / "bad.md"
    doc.write_text("Certainly!\n", encoding="utf-8")

    assert main(["check", "--root", str(tmp_path), "--format", "text", str(doc)]) == 1
    assert "PRS001" in capsys.readouterr().out

    assert main(["check", "--root", str(tmp_path), "--format", "json", str(doc)]) == 1
    data = json.loads(capsys.readouterr().out)
    assert len(data) == 1
    assert data[0]["rule"] == "PRS001"

    assert main(["check", "--root", str(tmp_path), "--format", "github", str(doc)]) == 1
    gh_out = capsys.readouterr().out
    assert "::error file=bad.md,line=1,col=1,title=PRS001::" in gh_out


def test_cli_check_diff(tmp_path: Path) -> None:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    clean = tmp_path / "clean.md"
    clean.write_text("Clean.\n", encoding="utf-8")
    subprocess.run(["git", "add", "clean.md"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )

    bad = tmp_path / "bad.md"
    bad.write_text("Certainly!\n", encoding="utf-8")
    subprocess.run(["git", "add", "bad.md"], cwd=tmp_path, check=True, capture_output=True)

    assert main(["check", "--root", str(tmp_path), "--diff", "HEAD"]) == 1


def test_hook_claude_and_agy(tmp_path: Path, capsys) -> None:
    bad = tmp_path / "doc.md"
    bad.write_text("Certainly!\n", encoding="utf-8")

    claude_payload = json.dumps({"tool_input": {"file_path": str(bad)}})
    with patch("sys.stdin", io.StringIO(claude_payload)):
        rc = main(["hook", "--target", "claude"])
    assert rc == 2
    assert "PRS001" in capsys.readouterr().err

    agy_payload = json.dumps({"toolCall": {"args": {"Path": str(bad)}}})
    with patch("sys.stdin", io.StringIO(agy_payload)):
        rc = main(["hook", "--target", "agy"])
    assert rc == 0
    agy_out = json.loads(capsys.readouterr().out)
    assert "PRS001" in agy_out["overwriteResult"]

    py_file = tmp_path / "script.py"
    py_file.write_text("print('Certainly!')\n", encoding="utf-8")
    non_prose = json.dumps({"toolCall": {"args": {"Path": str(py_file)}}})
    with patch("sys.stdin", io.StringIO(non_prose)):
        rc = main(["hook", "--target", "agy"])
    assert rc == 0
    assert json.loads(capsys.readouterr().out) == {}
