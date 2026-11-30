from contextlib import closing
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from agentware.runner import AuditRunner
from agentware.store import AuditStore


ROTA = Path(__file__).resolve().parents[1] / "fixtures" / "holiday-rota"


class HolidayRotaTests(unittest.TestCase):
    def test_closing_revision_scope_mismatch_and_unavailable_source(self) -> None:
        with tempfile.TemporaryDirectory() as directory, closing(AuditStore(Path(directory) / "rota.db")) as store:
            catalog = ROTA / "catalog.json"
            baseline = AuditRunner(catalog, ROTA / "baseline", store)
            observed = AuditRunner(catalog, ROTA / "observed", store)
            baseline.run("baseline")
            before_mismatch = store.get_snapshot("craig-thomson-pharmacy")
            before_missing = store.get_snapshot("jallas-chemist")

            trace = observed.run("observed")
            events = {event["source_id"]: event for event in trace["events"] if "source_id" in event}
            self.assertEqual(trace["coverage"]["verdict"], "incomplete")
            self.assertEqual(trace["coverage"]["compared_sources"], 2)
            self.assertEqual(trace["coverage"]["changed_sources"], 1)
            self.assertEqual(trace["candidates_added_this_run"], 1)

            revision = events["jade-pharmacy"]
            self.assertEqual(revision["type"], "review_candidate_committed")
            self.assertEqual(revision["prior_active_from"], revision["new_active_from"])
            self.assertEqual(revision["prior_active_until"], "2023-12-25T18:00:00+00:00")
            self.assertEqual(revision["new_active_until"], "2023-12-25T16:00:00+00:00")
            self.assertEqual(revision["observation"], "simulated")
            self.assertEqual(store.list_candidates()[0]["details"]["new_active_until"], revision["new_active_until"])

            mismatch = events["craig-thomson-pharmacy"]
            self.assertEqual(mismatch["type"], "scope_mismatch")
            self.assertEqual(mismatch["expected_scope"]["commitment"], "commissioned")
            self.assertEqual(mismatch["observed_scope"]["commitment"], "voluntary")
            self.assertEqual(mismatch["observed_active_until"], "2023-12-25T20:00:00+00:00")
            self.assertIn("next_action", mismatch)
            self.assertEqual(store.get_snapshot("craig-thomson-pharmacy"), before_mismatch)
            missing = events["jallas-chemist"]
            self.assertEqual(missing["type"], "source_error")
            self.assertEqual(missing["attempts"], 3)
            self.assertTrue(missing["bounded_retry_exhausted"])
            self.assertIn("next_action", missing)
            self.assertEqual(store.get_snapshot("jallas-chemist"), before_missing)
            self.assertEqual(events["chana-chemist"]["type"], "unchanged")

            replay = observed.run("replay")
            self.assertEqual(replay["candidates_added_this_run"], 0)
            self.assertEqual(replay["queue_count_after"], 1)

    def test_scope_change_and_invalid_window_cannot_reuse_old_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as directory, closing(AuditStore(Path(directory) / "rota.db")) as store:
            workspace = Path(directory)
            catalog = workspace / "catalog.json"
            entry = json.loads((ROTA / "catalog.json").read_text())["sources"][0]
            fixture = workspace / entry["path"]
            shutil.copyfile(ROTA / "baseline" / entry["path"], fixture)
            record = json.loads(fixture.read_text())
            catalog.write_text(json.dumps({"sources": [{key: value for key, value in entry.items()
                                                        if key != "opening_scope"}]}))
            runner = AuditRunner(catalog, workspace, store)
            runner.run("legacy-baseline")
            catalog.write_text(json.dumps({"sources": [entry]}))

            scoped = runner.run("scoped-baseline")
            self.assertEqual(scoped["events"][1]["type"], "baseline_recorded")
            self.assertEqual(scoped["coverage"]["compared_sources"], 0)
            baseline = store.get_snapshot(entry["id"])
            record["active_until"] = "2023-12-25T09:00:00+00:00"
            fixture.write_text(json.dumps(record))

            invalid = runner.run("invalid")
            self.assertEqual(invalid["events"][1]["type"], "window_invalid")
            self.assertEqual(invalid["candidates_added_this_run"], 0)
            self.assertEqual(store.get_snapshot(entry["id"]), baseline)
