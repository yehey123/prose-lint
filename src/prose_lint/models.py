"""Data models for prose-lint."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class Finding:
    """A single lint finding in a prose file."""

    file_path: str
    line: int
    col: int
    rule: str
    severity: Literal["error", "warning"]
    message: str
