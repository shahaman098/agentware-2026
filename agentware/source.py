from __future__ import annotations

import json
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable

from agentware.parse import parse_fixture


class SourceMode(str, Enum):
    OK = "ok"
    MISSING = "missing"
    INVALID = "invalid"


@dataclass
class SourceOutcome:
    ok: bool
    record: dict | None
    error: str | None
    attempts: int


class FixtureSourceReader:
    """Read-only loader for published fixture pages."""

    def __init__(
        self,
        services_dir: Path,
        *,
        max_retries: int = 3,
        retry_sleep_s: float = 0.0,
        mode_overrides: dict[str, SourceMode] | None = None,
    ):
        self.services_dir = services_dir
        self.max_retries = max_retries
        self.retry_sleep_s = retry_sleep_s
        self.mode_overrides = mode_overrides or {}

    def load(self, source_id: str, rel_path: str, url: str) -> SourceOutcome:
        mode = self.mode_overrides.get(source_id, SourceMode.OK)
        attempts = 0
        last_error = "unknown"

        for attempt in range(1, self.max_retries + 1):
            attempts = attempt
            if mode == SourceMode.MISSING:
                last_error = f"{source_id}: source unavailable (simulated)"
                if attempt < self.max_retries:
                    if self.retry_sleep_s:
                        time.sleep(self.retry_sleep_s)
                    continue
                return SourceOutcome(False, None, last_error, attempts)

            path = self.services_dir / rel_path
            if not path.is_file():
                last_error = f"{source_id}: file not found in workspace"
                if attempt < self.max_retries:
                    if self.retry_sleep_s:
                        time.sleep(self.retry_sleep_s)
                    continue
                return SourceOutcome(False, None, last_error, attempts)

            try:
                if mode == SourceMode.INVALID:
                    raise ValueError(f"{source_id}: invalid payload (simulated)")
                record = parse_fixture(path, source_id, url)
                return SourceOutcome(True, record, None, attempts)
            except (json.JSONDecodeError, ValueError, OSError) as exc:
                last_error = str(exc)
                if attempt < self.max_retries:
                    if self.retry_sleep_s:
                        time.sleep(self.retry_sleep_s)
                    continue
                return SourceOutcome(False, None, last_error, attempts)

        return SourceOutcome(False, None, last_error, attempts)


def load_catalog(catalog_path: Path) -> list[dict]:
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    return list(data["sources"])