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


def _mask_inline_code(line: str) -> str:
    """Replace inline backtick code spans with spaces, preserving length."""
    chars = list(line)
    n = len(chars)
    i = 0
    while i < n:
        if chars[i] == "`":
            tick_len = 1
            while i + tick_len < n and chars[i + tick_len] == "`":
                tick_len += 1
            j = i + tick_len
            closed = False
            while j < n:
                if chars[j] == "`":
                    close_len = 1
                    while j + close_len < n and chars[j + close_len] == "`":
                        close_len += 1
                    if close_len == tick_len:
                        for k in range(i, j + close_len):
                            chars[k] = " "
                        i = j + close_len
                        closed = True
                        break
                    j += close_len
                else:
                    j += 1
            if not closed:
                i += tick_len
        else:
            i += 1
    return "".join(chars)


def _mask_urls(line: str) -> str:
    """Replace raw HTTP(S) URLs with spaces, preserving length."""
    return _URL_RE.sub(lambda m: " " * len(m.group(0)), line)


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
            continue

        if in_frontmatter:
            masked.append(" " * len(line))
            if line.strip() in ("---", "..."):
                in_frontmatter = False
            continue

        if fence_char is not None:
            masked.append(" " * len(line))
            stripped = line.lstrip(" \t")
            if stripped.startswith(fence_char * fence_len):
                rest = stripped.lstrip(fence_char)
                if not rest.strip():
                    fence_char = None
                    fence_len = 0
            continue

        fence_match = _FENCE_OPEN_RE.match(line)
        if fence_match:
            fence = fence_match.group(1)
            fence_char = fence[0]
            fence_len = len(fence)
            masked.append(" " * len(line))
            continue

        cleaned = _mask_urls(_mask_inline_code(line))
        masked.append(cleaned)

    return masked
