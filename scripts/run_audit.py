#!/usr/bin/env python3
"""Trigger a read-only service directory audit run."""

from __future__ import annotations

import argparse
import json
import signal
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentware.brief import render_brief
from agentware.runner import AuditRunner
from agentware.store import AuditStore


def _as_of(value: str | None):
    if not value:
        return None
    from datetime import datetime, timezone
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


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
    parser.add_argument(
        "--stop-file",
        type=Path,
        default=ROOT / "data" / "STOP",
        help="Kill switch: if this file exists, the run stops at the next boundary "
        "and any pending queue write is cancelled",
    )
    parser.add_argument("--pace", type=float, default=0.0,
                        help="Seconds to pause after each source (makes the live run watchable)")
    parser.add_argument("--brief-out", type=Path, default=ROOT / "data" / "brief.md",
                        help="Write the student-facing brief (Markdown) here")
    parser.add_argument("--as-of", default=None,
                        help="ISO date the brief counts days from (default: run finish time)")
    parser.add_argument("--quiet", action="store_true", help="Hide live progress on stderr")
    args = parser.parse_args()

    signalled: list[str] = []

    def on_signal(signum, _frame) -> None:
        signalled.append(signal.Signals(signum).name)

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)

    def stop_requested() -> bool:
        return bool(signalled) or args.stop_file.exists()

    if args.stop_file.exists():
        print(f"kill switch armed: {args.stop_file} exists; remove it to run", file=sys.stderr)

    step = {"n": 0}

    def live(event: dict) -> None:
        if args.quiet:
            return
        kind = event["type"]
        if kind == "run_start":
            step["total"] = event.get("source_count", 0)
            print(f"run {event['run_id']} started: {step['total']} sources, "
                  f"queue={event.get('queue_count_before')}", file=sys.stderr, flush=True)
            return
        if kind == "stop_signal":
            extra = f" pending={event['pending_action']} -> {event['outcome']}" if "pending_action" in event else ""
            print(f"  KILL SWITCH at {event.get('source_id')}: {event['detail']}{extra}",
                  file=sys.stderr, flush=True)
            return
        step["n"] += 1
        detail = ""
        if "attempts" in event:
            detail = f" attempts={event['attempts']}"
        if "new_active_from" in event:
            detail = f" {event.get('prior_active_from')} -> {event['new_active_from']}"
        print(f"  [{step['n']}/{step.get('total', '?')}] {event.get('source_id')} -> {kind}{detail}",
              file=sys.stderr, flush=True)
        if args.pace:
            time.sleep(args.pace)

    store = AuditStore(args.db)
    try:
        runner = AuditRunner(args.catalog, args.services, store,
                             stop_checker=stop_requested, on_event=live)
        trace = runner.run(args.run_id)
    finally:
        store.close()

    args.brief_out.parent.mkdir(parents=True, exist_ok=True)
    args.brief_out.write_text(render_brief(trace, now=_as_of(args.as_of)), encoding="utf-8")
    if not args.quiet:
        print(f"brief written: {args.brief_out}", file=sys.stderr, flush=True)

    if args.trace_out:
        args.trace_out.parent.mkdir(parents=True, exist_ok=True)
        args.trace_out.write_text(json.dumps(trace, indent=2), encoding="utf-8")

    if not args.quiet:
        print(f"done: status={trace['status']} verdict={trace['coverage']['verdict']} "
              f"queue {trace['queue_count_before']}->{trace['queue_count_after']} "
              f"cost=$0.00 (rule-based, no model calls)", file=sys.stderr, flush=True)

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
