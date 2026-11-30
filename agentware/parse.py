from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

_META_BLOCK = re.compile(
    r'<script[^>]+type=["\']application/json["\'][^>]*data-audit-meta[^>]*>(.*?)</script>',
    re.DOTALL | re.IGNORECASE,
)


def content_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def parse_fixture(path: Path, source_id: str, url: str) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError(f"{source_id}: expected a JSON object")
        if data.get("source_id") and data["source_id"] != source_id:
            raise ValueError(f"{source_id}: source_id mismatch in JSON")
        generation = str(data["generation"])
        active_from = str(data["active_from"])
        body = data.get("body", data.get("summary", ""))
        fields = {k: v for k, v in data.items() if k not in {"generation", "active_from"}}
    else:
        block = _META_BLOCK.search(text)
        if not block:
            raise ValueError(f"{source_id}: HTML missing data-audit-meta JSON block")
        meta = json.loads(block.group(1).strip())
        generation = str(meta["generation"])
        active_from = str(meta["active_from"])
        body = meta.get("body", "")
        fields = dict(meta.get("fields") or {})
    material = {
        "source_id": source_id,
        "generation": generation,
        "active_from": active_from,
        "body": body,
        "fields": fields,
    }
    return {
        **material,
        "content_hash": content_hash(material),
        "url": url,
        "raw_path": str(path),
        "raw_text": text,
    }
