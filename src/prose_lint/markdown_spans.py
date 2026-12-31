"""Mask non-prose regions in Markdown/text while preserving exact line and column indices."""

from __future__ import annotations

import re
from pathlib import Path

SUPPORTED_SUFFIXES: frozenset[str] = frozenset({".md", ".mdx", ".rst", ".adoc", ".txt"})

_FENCE_OPEN_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")
_URL_RE = re.compile(r"https?://[^\s)>]+")


def is_supported_file(path: Path) -> bool:
    """Return True if *path* has a supported prose file suffix."""
    return path.suffix.lower() in SUPPORTED_SUFFIXES


def _find_closing_backticks(chars: list[str], start: int, tick_len: int) -> int | None:
    n = len(chars)
    j = start
    while j < n:
        if chars[j] != "`":
            j += 1
            continue
        close_len = 1
        while j + close_len < n and chars[j + close_len] == "`":
            close_len += 1
        if close_len == tick_len:
            return j + close_len
        j += close_len
    return None


def _mask_inline_code(line: str) -> str:
    """Replace inline backtick code spans with spaces, preserving length."""
    chars = list(line)
    n = len(chars)
    i = 0
    while i < n:
        if chars[i] != "`":
            i += 1
            continue
        tick_len = 1
        while i + tick_len < n and chars[i + tick_len] == "`":
            tick_len += 1
        end = _find_closing_backticks(chars, i + tick_len, tick_len)
        if end is None:
            i += tick_len
            continue
        for k in range(i, end):
            chars[k] = " "
        i = end
    return "".join(chars)


def _mask_urls(line: str) -> str:
    """Replace raw HTTP(S) URLs with spaces, preserving length."""
    return _URL_RE.sub(lambda m: " " * len(m.group(0)), line)


def _is_fence_close(line: str, fence_char: str, fence_len: int) -> bool:
    stripped = line.lstrip(" \t")
    if not stripped.startswith(fence_char * fence_len):
        return False
    return not stripped.lstrip(fence_char).strip()


def mask_non_prose(text: str) -> list[str]:
    """Return lines of *text* with non-prose regions replaced by spaces.

    Preserves exact 1-indexed line and column numbers. Masks:
    - YAML frontmatter (``---`` on line 1 through closing ``---`` or ``...``)
    - Fenced code blocks (`` ``` `` or ``~~~``, respecting fence char and length)
    - Inline code spans (`` `...` ``, `` ``...`` ``, etc.)
    - Raw URLs (``https?://...``)
    """
    lines = text.splitlines()
    if not lines:
        return []

    masked: list[str] = []
    in_frontmatter = False
    fence_char: str | None = None
    fence_len = 0

    for idx, line in enumerate(lines):
        if idx == 0 and line.strip() == "---":
            in_frontmatter = True
            masked.append(" " * len(line))
        elif in_frontmatter:
            masked.append(" " * len(line))
            in_frontmatter = line.strip() not in ("---", "...")
        elif fence_char is not None:
            masked.append(" " * len(line))
            if _is_fence_close(line, fence_char, fence_len):
                fence_char = None
                fence_len = 0
        elif fence_match := _FENCE_OPEN_RE.match(line):
            fence = fence_match.group(1)
            fence_char = fence[0]
            fence_len = len(fence)
            masked.append(" " * len(line))
        else:
            masked.append(_mask_urls(_mask_inline_code(line)))

    return masked
