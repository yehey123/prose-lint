"""CLI, diff filter, reporters, fixer, and Claude/agy PostToolUse hook for prose-lint."""

from __future__ import annotations

import argparse
import difflib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from prose_lint.markdown_spans import is_supported_file
from prose_lint.models import Finding
from prose_lint.rules import check_file, fix_text

_EXCLUDE = frozenset(
    {
        ".git",
        ".claude",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".next",
        "out",
        "dist",
        "build",
        "vendor",
        ".dart_tool",
        "public",
    }
)


def _collect_dir_files(directory: Path, found: set[Path]) -> None:
    for p in directory.rglob("*"):
        if p.is_file() and not (set(p.parts) & _EXCLUDE) and is_supported_file(p):
            found.add(p.resolve())


def collect_files(targets: list[Path]) -> list[Path]:
    """Recursively gather supported prose files under *targets*."""
    found: set[Path] = set()
    for t in targets:
        resolved = t.resolve()
        if not resolved.exists():
            continue
        if resolved.is_file() and is_supported_file(resolved):
            found.add(resolved)
        elif resolved.is_dir():
            _collect_dir_files(resolved, found)
    return sorted(found)


def _changed_files_from_git(repo_root: Path, ref: str) -> set[Path]:
    proc = subprocess.run(
        ["git", "diff", "--name-only", ref, "--diff-filter=ACMR"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"git diff failed for {ref}")
    changed: set[Path] = set()
    for line in proc.stdout.splitlines():
        rel = line.strip()
        if rel:
            p = (repo_root / rel).resolve()
            if is_supported_file(p):
                changed.add(p)
    return changed


def _rel(path_str: str, root: Path) -> str:
    p = Path(path_str)
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def _format_findings(findings: list[Finding], root: Path, fmt: str) -> str:
    if fmt == "json":
        payload = [
            {
                "file": _rel(f.file_path, root),
                "line": f.line,
                "col": f.col,
                "rule": f.rule,
                "severity": f.severity,
                "message": f.message,
            }
            for f in findings
        ]
        return json.dumps(payload, indent=2)

    if fmt == "github":
        rows: list[str] = []
        for f in findings:
            msg = f.message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
            rows.append(
                f"::{f.severity} file={_rel(f.file_path, root)},"
                f"line={f.line},col={f.col},title={f.rule}::{msg}"
            )
        return "\n".join(rows)

    lines = [
        f"{_rel(f.file_path, root)}:{f.line}:{f.col} "
        f"[{'ERROR' if f.severity == 'error' else 'WARN'}] {f.rule} {f.message}"
        for f in findings
    ]
    n_err = sum(1 for f in findings if f.severity == "error")
    n_warn = sum(1 for f in findings if f.severity == "warning")
    lines.append(f"prose-lint: {n_err} errors, {n_warn} warnings")
    return "\n".join(lines)


def _run_check(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    raw_paths = [Path(p) for p in args.paths] if args.paths else [root]
    targets = [p if p.is_absolute() else (root / p) for p in raw_paths]
    files = collect_files(targets)

    if args.diff_ref:
        try:
            changed = _changed_files_from_git(root, args.diff_ref)
        except RuntimeError as exc:
            print(f"prose-lint git diff error: {exc}", file=sys.stderr)
            return 2
        files = [f for f in files if f in changed]

    findings: list[Finding] = []
    for f in files:
        findings.extend(check_file(f))

    findings.sort(key=lambda x: (x.file_path, x.line, x.col, x.rule))
    if findings or args.fmt == "json":
        out = _format_findings(findings, root, args.fmt)
        if out:
            print(out)
    return 1 if findings else 0


def _run_fix(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    raw_paths = [Path(p) for p in args.paths] if args.paths else [root]
    targets = [p if p.is_absolute() else (root / p) for p in raw_paths]
    files = collect_files(targets)
    modified = 0

    for f in files:
        original = f.read_text(encoding="utf-8")
        cleaned = fix_text(original)
        if cleaned == original:
            continue
        modified += 1
        rel_path = _rel(str(f), root)
        if args.dry_run:
            diff = difflib.unified_diff(
                original.splitlines(keepends=True),
                cleaned.splitlines(keepends=True),
                fromfile=rel_path,
                tofile=rel_path,
            )
            sys.stdout.writelines(diff)
        else:
            f.write_text(cleaned, encoding="utf-8")
            print(f"fixed: {rel_path}")

    action = "would modify" if args.dry_run else "fixed"
    print(f"prose-lint: {action} {modified} file(s)")
    return 0


def _extract_hook_path(payload: dict[str, Any], target: str) -> Path | None:
    if target == "agy":
        tool_args = payload.get("toolCall", {}).get("args", {})
        raw_path = (
            str(tool_args.get("Path") or tool_args.get("path") or tool_args.get("file_path") or "")
            if isinstance(tool_args, dict)
            else ""
        )
    else:
        tool_input = payload.get("tool_input", {})
        raw_path = str(tool_input.get("file_path", "")) if isinstance(tool_input, dict) else ""
    return Path(raw_path) if raw_path else None


def _run_hook(args: argparse.Namespace) -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        return 0
    try:
        payload: dict[str, Any] = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"prose-lint hook invalid JSON: {exc}", file=sys.stderr)
        return 2

    target = (
        ("agy" if "toolCall" in payload else "claude") if args.target == "auto" else args.target
    )
    if target == "agy" and payload.get("error"):
        print("{}")
        return 0

    file_path = _extract_hook_path(payload, target)
    findings = (
        check_file(file_path.resolve())
        if file_path is not None and file_path.is_file() and is_supported_file(file_path)
        else []
    )
    if not findings:
        if target == "agy":
            print("{}")
        return 0

    lines = [f"{file_path.name}:{f.line}:{f.col} [ERROR] {f.rule} {f.message}" for f in findings]
    if len(lines) > 30:
        lines = [*lines[:30], f"... ({len(lines) - 30} more findings truncated)"]
    msg = "prose-lint violations:\n" + "\n".join(lines)
    if target == "agy":
        print(json.dumps({"overwriteResult": msg}))
        return 0
    print(msg, file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for prose-lint."""
    parser = argparse.ArgumentParser(prog="prose-lint", description="Zero-dependency prose linter")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_check = sub.add_parser("check", help="Check prose files for lint violations")
    p_check.add_argument("paths", nargs="*", help="Files or directories to check")
    p_check.add_argument("--root", type=Path, default=Path.cwd(), help="Repository root")
    p_check.add_argument("--diff", dest="diff_ref", default=None, help="Check git diff against REF")
    p_check.add_argument(
        "--format",
        dest="fmt",
        choices=("text", "json", "github"),
        default="text",
        help="Output format",
    )

    p_fix = sub.add_parser("fix", help="Auto-fix safe prose violations (curly quotes)")
    p_fix.add_argument("paths", nargs="*", help="Files or directories to fix")
    p_fix.add_argument("--root", type=Path, default=Path.cwd(), help="Repository root")
    p_fix.add_argument("--dry-run", action="store_true", help="Print unified diff without writing")

    p_hook = sub.add_parser("hook", help="Run as Claude Code or Antigravity PostToolUse hook")
    p_hook.add_argument(
        "--target",
        choices=("auto", "claude", "agy"),
        default="auto",
        help="Hook target protocol",
    )

    args = parser.parse_args(argv)
    if args.cmd == "check":
        return _run_check(args)
    if args.cmd == "fix":
        return _run_fix(args)
    if args.cmd == "hook":
        return _run_hook(args)
    return 2
