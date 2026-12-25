"""Deterministic prose lint rules and safe auto-fixer."""

from __future__ import annotations

import re
from pathlib import Path

from prose_lint.markdown_spans import mask_non_prose
from prose_lint.models import Finding

_CHATBOT_PHRASES: tuple[str, ...] = (
    "certainly!",
    "of course!",
    "i hope this helps",
    "let me know if you",
    "here is the updated",
    "here's the updated",
    "found the smoking gun",
    "great question!",
    "you're absolutely right",
)
_CHATBOT_RE = re.compile(
    "|".join(re.escape(p) for p in _CHATBOT_PHRASES),
    re.IGNORECASE,
)

_CURLY_QUOTES: dict[str, str] = {
    "\u201c": '"',
    "\u201d": '"',
    "\u2018": "'",
    "\u2019": "'",
}
_CURLY_QUOTE_RE = re.compile("[\u201c\u201d\u2018\u2019]")

_HEADING_RE = re.compile(r"^#{1,6}\s+")
_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]")

_ECHO_BULLET_RE = re.compile(
    r"^\s*[-*+]\s+\*\*([A-Za-z][A-Za-z0-9 _-]{1,40}?):?\*\*:?\s+([A-Za-z][A-Za-z0-9_-]+)"
)


def check_text(file_path: str, text: str) -> list[Finding]:
    """Check *text* for prose lint violations and return sorted findings."""
    masked_lines = mask_non_prose(text)
    findings: list[Finding] = []

    for line_idx, line in enumerate(masked_lines):
        line_no = line_idx + 1

        findings.extend(
            Finding(
                file_path=file_path,
                line=line_no,
                col=m.start() + 1,
                rule="PRS001",
                severity="error",
                message=f"Chatbot artifact phrase: {m.group(0)!r}",
            )
            for m in _CHATBOT_RE.finditer(line)
        )

        findings.extend(
            Finding(
                file_path=file_path,
                line=line_no,
                col=m.start() + 1,
                rule="PRS002",
                severity="error",
                message="Curly/smart quote outside code span; use straight ASCII quotes",
            )
            for m in _CURLY_QUOTE_RE.finditer(line)
        )

        if _HEADING_RE.match(line):
            findings.extend(
                Finding(
                    file_path=file_path,
                    line=line_no,
                    col=m.start() + 1,
                    rule="PRS003",
                    severity="error",
                    message="Decorative emoji in Markdown heading",
                )
                for m in _EMOJI_RE.finditer(line)
            )

        echo_match = _ECHO_BULLET_RE.match(line)
        if echo_match:
            label = echo_match.group(1).strip()
            first_label_word = label.split()[0].lower()
            following_word = echo_match.group(2).lower()
            if first_label_word == following_word:
                findings.append(
                    Finding(
                        file_path=file_path,
                        line=line_no,
                        col=echo_match.start(2) + 1,
                        rule="PRS004",
                        severity="error",
                        message=(
                            f"Bold-label echo bullet repeats {echo_match.group(2)!r} "
                            "immediately after label"
                        ),
                    )
                )

    return findings


def check_file(path: Path) -> list[Finding]:
    """Read *path* as UTF-8 and return prose lint findings."""
    text = path.read_text(encoding="utf-8")
    return check_text(str(path), text)


def fix_text(text: str) -> str:
    """Replace curly/smart quotes with straight ASCII quotes outside non-prose spans."""
    if not text:
        return text
    masked_lines = mask_non_prose(text)
    orig_lines = text.splitlines(keepends=True)
    out_lines: list[str] = []

    for orig_line, masked_line in zip(orig_lines, masked_lines, strict=False):
        if not _CURLY_QUOTE_RE.search(masked_line):
            out_lines.append(orig_line)
            continue
        chars = list(orig_line)
        for col_idx, ch in enumerate(masked_line):
            replacement = _CURLY_QUOTES.get(ch)
            if replacement is not None:
                chars[col_idx] = replacement
        out_lines.append("".join(chars))

    return "".join(out_lines)
