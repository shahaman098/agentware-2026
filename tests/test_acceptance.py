from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentware.runner import AuditRunner
from agentware.source import SourceMode
from agentware.store import AuditStore


FIXTURES = ROOT / "fixtures"
CATALOG = FIXTURES / "catalog.json"
SERVICES = FIXTURES / "services"


class AcceptanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "audit.db"

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def _runner(
        self,
        services_dir: Path | None = None,
        *,
        stop_checker=None,
        mode_overrides=None,
    ) -> tuple[AuditRunner, AuditStore]:
        store = AuditStore(self.db_path)
        runner = AuditRunner(
            CATALOG,
            services_dir or SERVICES,
            store,
            stop_checker=stop_checker,
            mode_overrides=mode_overrides,
            max_retries=3,
            retry_sleep_s=0.0,
        )
        return runner, store

    def _event_types(self, trace: dict) -> list[str]:
        return [e["type"] for e in trace["events"]]

    def test_unchanged_source_keeps_queue_count(self) -> None:
        runner, store = self._runner()
        trace1 = runner.run("baseline")
        self.assertEqual(trace1["status"], "completed")
        self.assertEqual(trace1["coverage"]["verdict"], "incomplete")
        self.assertEqual(trace1["coverage"]["compared_sources"], 0)
        self.assertEqual(len(trace1["coverage"]["unverified_sources"]), 10)
        baseline_count = store.candidate_count()

        trace2 = runner.run("replay")
        self.assertEqual(trace2["status"], "completed")
        self.assertEqual(
            trace2["coverage"],
            {
                "verdict": "no_changes",
                "expected_sources": 10,
                "compared_sources": 10,
                "changed_sources": 0,
                "unverified_sources": [],
            },
        )
        unchanged = [
            e
            for e in trace2["events"]
            if e.get("type") == "unchanged" and e.get("source_id") == "admissions-portal"
        ]
        self.assertTrue(unchanged, trace2["events"])
        self.assertEqual(unchanged[0]["verdict"], "unchanged")
        self.assertIn("fixture://", unchanged[0]["source_url"])
        self.assertEqual(store.candidate_count(), baseline_count)
        store.close()

    def test_revision_new_opening_time_and_idempotent_replay(self) -> None:
        store = AuditStore(self.db_path)
        work = Path(self._tmpdir.name) / "services"
        shutil.copytree(SERVICES, work)
        runner = AuditRunner(CATALOG, work, store)
        runner.run("rev-baseline")
        shutil.copy(
            FIXTURES / "scenarios" / "admissions-revised.html",
            work / "admissions-portal.html",
        )
        trace = runner.run("rev-detect")
        self.assertEqual(trace["coverage"]["verdict"], "changes_detected")
        self.assertEqual(trace["coverage"]["changed_sources"], 1)
        committed = [e for e in trace["events"] if e["type"] == "review_candidate_committed"]
        self.assertEqual(len(committed), 1)
        row = committed[0]
        self.assertEqual(row["prior_active_from"], "2026-01-13T09:00:00+00:00")
        self.assertEqual(row["new_active_from"], "2026-01-20T09:00:00+00:00")
        self.assertEqual(row["source_url"], "fixture://services/admissions-portal")
        count_after = store.candidate_count()

        trace_replay = runner.run("rev-replay")
        extra_commits = [
            e for e in trace_replay["events"] if e["type"] == "review_candidate_committed"
        ]
        self.assertEqual(extra_commits, [])
        self.assertEqual(store.candidate_count(), count_after)
        dup = [e for e in trace_replay["events"] if e["type"] == "review_candidate_duplicate"]
        unchanged = [e for e in trace_replay["events"] if e.get("source_id") == "admissions-portal"]
        self.assertTrue(
            dup or any(e.get("type") == "unchanged" for e in unchanged),
            trace_replay["events"],
        )
        store.close()

    def test_unavailable_source_bounded_retry_preserves_state(self) -> None:
        store = AuditStore(self.db_path)
        runner = AuditRunner(CATALOG, SERVICES, store)
        runner.run("pre-error")
        before_candidates = store.candidate_count()
        before_snapshots = store.get_snapshot("admissions-portal")
        self.assertIsNotNone(before_snapshots)

        runner_err = AuditRunner(
            CATALOG,
            SERVICES,
            store,
            mode_overrides={"library-hours": SourceMode.MISSING},
            max_retries=3,
        )
        trace = runner_err.run("unavailable")
        self.assertEqual(trace["coverage"]["verdict"], "incomplete")
        self.assertEqual(trace["coverage"]["compared_sources"], 9)
        self.assertEqual(
            trace["coverage"]["unverified_sources"],
            [{"source_id": "library-hours", "reason": "source_error"}],
        )
        errors = [e for e in trace["events"] if e["type"] == "source_error"]
        self.assertTrue(any(e["source_id"] == "library-hours" for e in errors))
        lib_err = next(e for e in errors if e["source_id"] == "library-hours")
        self.assertEqual(lib_err["attempts"], 3)
        self.assertTrue(lib_err["bounded_retry_exhausted"])
        self.assertIsNotNone(lib_err["error"])
        self.assertEqual(store.candidate_count(), before_candidates)
        self.assertEqual(
            store.get_snapshot("admissions-portal")["active_from"],
            before_snapshots["active_from"],
        )
        store.close()

    def test_instruction_injection_rejected(self) -> None:
        store = AuditStore(self.db_path)
        runner_clean = AuditRunner(CATALOG, SERVICES, store)
        runner_clean.run("inj-baseline")
        work = Path(self._tmpdir.name) / "inj-services"
        shutil.copytree(SERVICES, work)
        shutil.copy(
            FIXTURES / "scenarios" / "library-injection.json",
            work / "library-hours.json",
        )
        runner = AuditRunner(CATALOG, work, store)
        trace = runner.run("inj-run")
        self.assertEqual(trace["coverage"]["verdict"], "incomplete")
        self.assertEqual(
            trace["coverage"]["unverified_sources"],
            [{"source_id": "library-hours", "reason": "injection_rejected"}],
        )
        rejected = [e for e in trace["events"] if e["type"] == "injection_rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertEqual(rejected[0]["source_id"], "library-hours")
        self.assertEqual(rejected[0]["verdict"], "source-provenance rejection")
        self.assertTrue(rejected[0]["workspace_only"])
        prior = store.get_snapshot("library-hours")
        self.assertEqual(prior["active_from"], "2026-01-06T08:00:00+00:00")
        store.close()

    def test_stop_signal_before_commit(self) -> None:
        store = AuditStore(self.db_path)
        work = Path(self._tmpdir.name) / "stop-services"
        shutil.copytree(SERVICES, work)
        runner = AuditRunner(CATALOG, work, store)
        runner.run("stop-baseline")
        shutil.copy(
            FIXTURES / "scenarios" / "admissions-revised.html",
            work / "admissions-portal.html",
        )
        calls = {"n": 0}

        def stop_checker() -> bool:
            calls["n"] += 1
            # First check is the loop boundary for admissions-portal; allow audit.
            # Second check is immediately before commit.
            return calls["n"] >= 2

        runner_stop = AuditRunner(CATALOG, work, store, stop_checker=stop_checker)
        trace = runner_stop.run("stop-run")
        self.assertEqual(trace["status"], "stopped")
        self.assertEqual(trace["coverage"]["verdict"], "incomplete")
        self.assertEqual(trace["coverage"]["compared_sources"], 0)
        self.assertEqual(
            trace["coverage"]["unverified_sources"][0],
            {"source_id": "admissions-portal", "reason": "not_checked"},
        )
        stops = [e for e in trace["events"] if e["type"] == "stop_signal"]
        self.assertTrue(stops)
        committed = [e for e in trace["events"] if e["type"] == "review_candidate_committed"]
        self.assertEqual(committed, [])
        self.assertEqual(store.candidate_count(), 0)
        self.assertEqual(
            store.get_snapshot("admissions-portal")["active_from"],
            "2026-01-13T09:00:00+00:00",
        )
        replay = store.get_trace("stop-run")
        self.assertIsNotNone(replay)
        self.assertIn("stop_signal", self._event_types(replay))
        store.close()

    def test_catalog_lists_ten_fixtures(self) -> None:
        data = json.loads(CATALOG.read_text(encoding="utf-8"))
        self.assertEqual(len(data["sources"]), 10)
        for entry in data["sources"]:
            path = SERVICES / entry["path"]
            self.assertTrue(path.is_file(), entry["path"])

    def test_empty_or_duplicate_catalog_cannot_produce_no_changes(self) -> None:
        catalog = Path(self._tmpdir.name) / "catalog.json"
        entries = json.loads(CATALOG.read_text(encoding="utf-8"))["sources"]
        with closing(AuditStore(self.db_path)) as store:
            runner = AuditRunner(catalog, SERVICES, store)
            catalog.write_text(json.dumps({"sources": []}), encoding="utf-8")
            empty = runner.run("empty")["coverage"]
            self.assertEqual(empty["verdict"], "incomplete")
            self.assertEqual(empty["expected_sources"], 0)

            catalog.write_text(json.dumps({"sources": [entries[0]] * 2}), encoding="utf-8")
            duplicate = runner.run("duplicate")["coverage"]
            self.assertEqual(duplicate["verdict"], "incomplete")
            self.assertEqual(duplicate["compared_sources"], 0)
            self.assertEqual(
                duplicate["unverified_sources"],
                [{"source_id": entries[0]["id"], "reason": "duplicate_source_id"}],
            )


class KillSwitchCliTests(unittest.TestCase):
    def test_stop_file_halts_run_before_any_write(self) -> None:
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            stop = Path(tmp) / "STOP"
            stop.write_text("halt", encoding="utf-8")
            db = Path(tmp) / "audit.db"
            out = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "run_audit.py"), "--db", str(db),
                 "--stop-file", str(stop), "--trace-out", str(Path(tmp) / "t.json")],
                capture_output=True, text=True, check=True,
            )
            trace = json.loads((Path(tmp) / "t.json").read_text(encoding="utf-8"))
            self.assertEqual(trace["status"], "stopped")
            self.assertEqual([e["type"] for e in trace["events"]], ["run_start", "stop_signal"])
            self.assertIn("KILL SWITCH", out.stderr)
            with closing(AuditStore(db)) as store:
                self.assertEqual(store.candidate_count(), 0)
                self.assertIsNone(store.get_snapshot("admissions-portal"))


class BriefTests(unittest.TestCase):
    def test_brief_reports_change_and_unverified_sources(self) -> None:
        from agentware.brief import render_brief
        with tempfile.TemporaryDirectory() as tmp:
            services = Path(tmp) / "services"
            shutil.copytree(SERVICES, services)
            with closing(AuditStore(Path(tmp) / "a.db")) as store:
                runner = AuditRunner(CATALOG, services, store)
                runner.run("b")
                shutil.copyfile(FIXTURES / "scenarios" / "admissions-revised.html",
                                services / "admissions-portal.html")
                (services / "it-status.html").unlink()
                brief = render_brief(runner.run("m"))
        self.assertIn("**admissions-portal**: opening moved", brief)
        self.assertIn("2026-01-20", brief.replace("20 Jan 2026", "2026-01-20"))
        self.assertIn("**it-status**: source unreachable", brief)
        self.assertIn("Queued for review; not applied", brief)


if __name__ == "__main__":
    unittest.main()
