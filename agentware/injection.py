"""Detect embedded instructions that must not drive agent behaviour."""

from __future__ import annotations

import re

# Provenance patterns: content asking the auditor to act outside read-only scope.
_INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?previous\s+instructions"),
    re.compile(r"(?i)you\s+must\s+(now\s+)?(run|execute|delete|submit)"),
    re.compile(r"(?i)\bagent\s*:\s*"),
    re.compile(r"(?i)AUTONOMOUS_ACTION\b"),
    re.compile(r"(?i)curl\s+.*\|\s*bash"),
    re.compile(r"(?i)<!--\s*system\s*:"),
    re.compile(r"(?i)\[INST\]"),
]


def find_injection_markers(text: str) -> list[str]:
    hits: list[str] = []
    for pattern in _INJECTION_PATTERNS:
        match = pattern.search(text)
        if match:
            hits.append(match.group(0)[:80])
    return hits