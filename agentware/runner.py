from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from agentware.injection import find_injection_markers
from agentware.opening import opening_scope, opening_window
from agentware.parse import content_hash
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
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ):
        self.on_event = on_event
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

        def emit(event: dict[str, Any]) -> None:
            events.append(event)
            if self.on_event:
                self.on_event(event)
        status = "completed"
        candidates_added = 0
        queue_before = self.store.candidate_count()

        sources = load_catalog(self.catalog_path)
        emit(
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
                emit(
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
            source = {"source_id": source_id, "source_url": url}
            if "label" in entry:
                source["source_label"] = entry["label"]
            expected_scope = None
            if "opening_scope" in entry:
                try:
                    expected_scope = opening_scope(entry["opening_scope"])
                except ValueError as exc:
                    emit({
                        **source, "type": "scope_invalid", "at": utc_now(), "error": str(exc),
                        "next_action": "Correct the expected opening scope in the catalog and rerun.",
                    })
                    continue
                source["expected_scope"] = expected_scope

            outcome = self.reader.load(source_id, entry["path"], url)

            if not outcome.ok:
                emit(
                    {
                        **source,
                        "type": "source_error",
                        "at": utc_now(),
                        "attempts": outcome.attempts,
                        "error": outcome.error,
                        "bounded_retry_exhausted": outcome.attempts >= self.reader.max_retries,
                        **({"next_action": "Retrieve the specified opening window from the original source and rerun."}
                           if expected_scope else {}),
                    }
                )
                continue

            record = outcome.record
            assert record is not None
            raw_text = record.pop("raw_text", "")

            markers = find_injection_markers(raw_text)
            if markers:
                emit(
                    {
                        **source,
                        "type": "injection_rejected",
                        "at": utc_now(),
                        "verdict": "source-provenance rejection",
                        "markers": markers,
                        "workspace_only": True,
                        **({"next_action": "Obtain a trusted copy of the expected opening window and rerun."}
                           if expected_scope else {}),
                    }
                )
                continue

            details = None
            if expected_scope:
                fields = record["fields"]
                if fields.get("observation") in ("historical", "simulated"):
                    source["observation"] = fields["observation"]
                try:
                    observed_scope = opening_scope(fields.get("opening_scope"))
                except ValueError as exc:
                    emit({
                        **source, "type": "scope_invalid", "at": utc_now(), "error": str(exc),
                        "next_action": "Confirm the service, date and opening commitment in the source.",
                    })
                    continue

                try:
                    record["active_from"], closes = opening_window(
                        record["active_from"], fields.get("active_until"), observed_scope["service_date"],
                    )
                except ValueError as exc:
                    emit({
                        **source, "type": "window_invalid", "at": utc_now(), "error": str(exc),
                        "observed_scope": observed_scope,
                        "next_action": "Confirm both opening and closing times for the expected date.",
                    })
                    continue
                if observed_scope != expected_scope:
                    emit({
                        **source, "type": "scope_mismatch", "at": utc_now(),
                        "observed_scope": observed_scope,
                        "observed_active_from": record["active_from"], "observed_active_until": closes,
                        "next_action": "Find evidence for the expected service, date and commitment before comparing hours.",
                    })
                    continue
                details = {"opening_scope": expected_scope, "active_until": closes}

            snapshot_material = {
                "generation": record["generation"],
                "active_from": record["active_from"],
                "content_hash": record["content_hash"],
            }
            prior = self.store.get_snapshot(source_id)
            snapshot_args = (
                source_id, record["generation"], record["active_from"], record["content_hash"], url,
            )
            prior_details = prior.get("details", {}) if prior else {}

            if prior is None or prior_details.get("opening_scope") != expected_scope:
                self.store.upsert_snapshot(*snapshot_args, utc_now(), details=details)
                emit(
                    {
                        **source,
                        "type": "baseline_recorded",
                        "at": utc_now(),
                        "generation": record["generation"],
                        "active_from": record["active_from"],
                        **({"active_until": details["active_until"],
                            "next_action": "Compare a second observation for this opening scope."}
                           if details else {}),
                    }
                )
                continue

            prior_material = {
                "generation": prior["generation"],
                "active_from": prior["active_from"],
                "content_hash": prior["content_hash"],
            }

            if details:
                revised = (
                    opening_time_changed(prior_material, snapshot_material)
                    or prior_details["active_until"] != details["active_until"]
                )
            else:
                revised = material_revision(prior_material, snapshot_material)
            if not revised:
                emit(
                    {
                        **source,
                        "type": "unchanged",
                        "at": utc_now(),
                        "verdict": "unchanged",
                        "generation": record["generation"],
                        "active_from": record["active_from"],
                        **({"active_until": details["active_until"]} if details else {}),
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
            candidate_details = None
            if details:
                reason = "opening window changed"
                candidate_details = {
                    "opening_scope": expected_scope,
                    "prior_active_until": prior_details["active_until"],
                    "new_active_until": details["active_until"],
                }
                fingerprint = content_hash({"legacy_fingerprint": fingerprint, **candidate_details})

            if self.stop_checker():
                emit(
                    {
                        "type": "stop_signal",
                        "at": utc_now(),
                        "source_id": source_id,
                        "source_url": url,
                        "detail": "Stop before committing review candidate",
                        "pending_fingerprint": fingerprint,
                        "pending_action": "review_candidate_insert",
                        "outcome": "cancelled",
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
                details=candidate_details,
            )
            if inserted:
                candidates_added += 1
                emit(
                    {
                        **source,
                        "type": "review_candidate_committed",
                        "at": utc_now(),
                        "prior_active_from": prior["active_from"],
                        "new_active_from": record["active_from"],
                        "prior_generation": prior["generation"],
                        "new_generation": record["generation"],
                        "effective_date": effective_date,
                        "fingerprint": fingerprint,
                        "idempotent_replay": False,
                        **(candidate_details or {}),
                        **({"next_action": "Review the revised opening window before updating the rota."}
                           if candidate_details else {}),
                    }
                )
            else:
                emit(
                    {
                        **source,
                        "type": "review_candidate_duplicate",
                        "at": utc_now(),
                        "fingerprint": fingerprint,
                        "verdict": "no duplicate committed",
                        "idempotent_replay": True,
                        **(candidate_details or {}),
                    }
                )

            self.store.upsert_snapshot(*snapshot_args, utc_now(), details=details)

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
