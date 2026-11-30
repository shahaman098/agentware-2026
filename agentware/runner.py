from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from agentware.injection import find_injection_markers
from agentware.source import FixtureSourceReader, SourceMode, load_catalog
from agentware.store import AuditStore, change_fingerprint


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def opening_time_changed(prior: dict[str, Any], current: dict[str, Any]) -> bool:
    return prior.get("active_from") != current.get("active_from")


def material_revision(prior: dict[str, Any], current: dict[str, Any]) -> bool:
    if prior.get("content_hash") == current.get("content_hash"):
        return False
    return (
        prior.get("generation") != current.get("generation")
        or opening_time_changed(prior, current)
    )


def summarize_coverage(sources: list[dict], events: list[dict[str, Any]]) -> dict[str, Any]:
    expected = Counter(source["id"] for source in sources)
    outcomes = {
        event["source_id"]: event["type"]
        for event in events
        if "source_id" in event and event["type"] != "stop_signal"
    }
    change_outcomes = {"review_candidate_committed", "review_candidate_duplicate"}
    compared = 0
    changed = 0
    unverified = []
    for source_id, count in expected.items():
        outcome = outcomes.get(source_id, "not_checked")
        if count != 1:
            unverified.append({"source_id": source_id, "reason": "duplicate_source_id"})
        elif outcome == "unchanged":
            compared += 1
        elif outcome in change_outcomes:
            compared += 1
            changed += 1
        else:
            unverified.append({"source_id": source_id, "reason": outcome})

    verdict = "incomplete"
    if expected and not unverified:
        verdict = "changes_detected" if changed else "no_changes"
    return {
        "verdict": verdict,
        "expected_sources": len(sources),
        "compared_sources": compared,
        "changed_sources": changed,
        "unverified_sources": unverified,
    }


class AuditRunner:
    def __init__(
        self,
        catalog_path: Path,
        services_dir: Path,
        store: AuditStore,
        *,
        stop_checker: Callable[[], bool] | None = None,
        mode_overrides: dict[str, SourceMode] | None = None,
        max_retries: int = 3,
        retry_sleep_s: float = 0.0,
    ):
        self.catalog_path = catalog_path
        self.services_dir = services_dir
        self.store = store
        self.stop_checker = stop_checker or (lambda: False)
        self.reader = FixtureSourceReader(
            services_dir,
            max_retries=max_retries,
            retry_sleep_s=retry_sleep_s,
            mode_overrides=mode_overrides,
        )

    def run(self, run_id: str | None = None) -> dict[str, Any]:
        run_id = run_id or str(uuid.uuid4())
        started_at = utc_now()
        events: list[dict[str, Any]] = []
        status = "completed"
        candidates_added = 0
        queue_before = self.store.candidate_count()

        sources = load_catalog(self.catalog_path)
        events.append(
            {
                "type": "run_start",
                "at": started_at,
                "run_id": run_id,
                "source_count": len(sources),
                "queue_count_before": queue_before,
            }
        )

        for entry in sources:
            if self.stop_checker():
                events.append(
                    {
                        "type": "stop_signal",
                        "at": utc_now(),
                        "source_id": entry["id"],
                        "detail": "Stop before processing next source boundary",
                    }
                )
                status = "stopped"
                break

            source_id = entry["id"]
            url = entry["url"]
            outcome = self.reader.load(source_id, entry["path"], url)

            if not outcome.ok:
                events.append(
                    {
                        "type": "source_error",
                        "at": utc_now(),
                        "source_id": source_id,
                        "source_url": url,
                        "attempts": outcome.attempts,
                        "error": outcome.error,
                        "bounded_retry_exhausted": outcome.attempts >= self.reader.max_retries,
                    }
                )
                continue

            record = outcome.record
            assert record is not None
            raw_text = record.pop("raw_text", "")

            markers = find_injection_markers(raw_text)
            if markers:
                events.append(
                    {
                        "type": "injection_rejected",
                        "at": utc_now(),
                        "source_id": source_id,
                        "source_url": url,
                        "verdict": "source-provenance rejection",
                        "markers": markers,
                        "workspace_only": True,
                    }
                )
                continue

            snapshot_material = {
                "generation": record["generation"],
                "active_from": record["active_from"],
                "content_hash": record["content_hash"],
            }
            prior = self.store.get_snapshot(source_id)

            if prior is None:
                self.store.upsert_snapshot(
                    source_id,
                    record["generation"],
                    record["active_from"],
                    record["content_hash"],
                    url,
                    utc_now(),
                )
                events.append(
                    {
                        "type": "baseline_recorded",
                        "at": utc_now(),
                        "source_id": source_id,
                        "source_url": url,
                        "generation": record["generation"],
                        "active_from": record["active_from"],
                    }
                )
                continue

            prior_material = {
                "generation": prior["generation"],
                "active_from": prior["active_from"],
                "content_hash": prior["content_hash"],
            }

            if not material_revision(prior_material, snapshot_material):
                events.append(
                    {
                        "type": "unchanged",
                        "at": utc_now(),
                        "source_id": source_id,
                        "source_url": url,
                        "verdict": "unchanged",
                        "generation": record["generation"],
                        "active_from": record["active_from"],
                    }
                )
                continue

            reason = "material revision"
            if opening_time_changed(prior_material, snapshot_material):
                reason = "opening time changed"

            fingerprint = change_fingerprint(
                source_id,
                prior["active_from"],
                record["active_from"],
                prior["generation"],
                record["generation"],
            )

            if self.stop_checker():
                events.append(
                    {
                        "type": "stop_signal",
                        "at": utc_now(),
                        "source_id": source_id,
                        "source_url": url,
                        "detail": "Stop before committing review candidate",
                        "pending_fingerprint": fingerprint,
                    }
                )
                status = "stopped"
                break

            effective_date = record["active_from"]
            inserted = self.store.insert_candidate(
                fingerprint,
                source_id,
                url,
                prior["generation"],
                record["generation"],
                prior["active_from"],
                record["active_from"],
                effective_date,
                reason,
                utc_now(),
            )
            if inserted:
                candidates_added += 1
                events.append(
                    {
                        "type": "review_candidate_committed",
                        "at": utc_now(),
                        "source_id": source_id,
                        "source_url": url,
                        "prior_active_from": prior["active_from"],
                        "new_active_from": record["active_from"],
                        "prior_generation": prior["generation"],
                        "new_generation": record["generation"],
                        "effective_date": effective_date,
                        "fingerprint": fingerprint,
                        "idempotent_replay": False,
                    }
                )
            else:
                events.append(
                    {
                        "type": "review_candidate_duplicate",
                        "at": utc_now(),
                        "source_id": source_id,
                        "source_url": url,
                        "fingerprint": fingerprint,
                        "verdict": "no duplicate committed",
                        "idempotent_replay": True,
                    }
                )

            self.store.upsert_snapshot(
                source_id,
                record["generation"],
                record["active_from"],
                record["content_hash"],
                url,
                utc_now(),
            )

        finished_at = utc_now()
        queue_after = self.store.candidate_count()
        trace = {
            "schema_version": 1,
            "run_id": run_id,
            "started_at": started_at,
            "finished_at": finished_at,
            "status": status,
            "catalog": str(self.catalog_path),
            "workspace": str(self.services_dir),
            "queue_count_before": queue_before,
            "queue_count_after": queue_after,
            "candidates_added_this_run": candidates_added,
            "coverage": summarize_coverage(sources, events),
            "events": events,
        }
        self.store.save_trace(run_id, started_at, finished_at, status, trace)
        return trace
