from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SourceRecord:
    source_id: str
    url: str
    generation: str
    active_from: str
    content_hash: str
    raw_path: str
    fields: dict[str, Any]


@dataclass(frozen=True)
class ReviewCandidate:
    source_id: str
    source_url: str
    fingerprint: str
    prior_generation: str
    new_generation: str
    prior_active_from: str
    new_active_from: str
    effective_date: str
    reason: str