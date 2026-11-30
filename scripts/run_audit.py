#!/usr/bin/env python3
"""Trigger a read-only service directory audit run."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentware.runner import AuditRunner
from agentware.store import AuditStore


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--catalog",
        type=Path,
        default=ROOT / "fixtures" / "catalog.json",
    )
    parser.add_argument(
        "--services",
        type=Path,
        default=ROOT / "fixtures" / "services",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=ROOT / "data" / "audit.db",
    )
    parser.add_argument("--run-id", default=None, help="Optional stable run id for replay")
    parser.add_argument(
        "--trace-out",
        type=Path,
        default=None,
        help="Write trace JSON to this path",
    )
    args = parser.parse_args()

    store = AuditStore(args.db)
    try:
        runner = AuditRunner(args.catalog, args.services, store)
        trace = runner.run(args.run_id)
    finally:
        store.close()

    if args.trace_out:
        args.trace_out.parent.mkdir(parents=True, exist_ok=True)
        args.trace_out.write_text(json.dumps(trace, indent=2), encoding="utf-8")

    summary = {
        "run_id": trace["run_id"],
        "status": trace["status"],
        "coverage": trace["coverage"],
        "events": len(trace["events"]),
    }
    print(json.dumps(summary, indent=2))
    return 0 if trace["status"] in {"completed", "stopped"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
