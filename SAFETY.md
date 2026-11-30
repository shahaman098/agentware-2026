# Safety controls

- The built-in workflow reads local fixtures and records candidates in a local
  SQLite queue. Source text has no instruction execution path.
- Input markers used in the local fixture test cause an explicit rejection before
  snapshot or candidate writes for that source. Bounded attempts are recorded
  when a source fails.
- The coverage verdict requires one successful comparison for every expected
  source before reporting `no_changes`. Unverified sources are listed with a
  reason, and verified changes remain available to the reviewer.
- The run trace records per-source outcomes and queue changes. The CLI can export
  a JSON trace for inspection after the run.
- Tests exercise an injected stop callback before a candidate is committed.
  The shipped CLI has no operator-facing kill switch or live status stream.

Use the bundled fixture catalog or a trusted local catalog. The repository's
local fixture tests cover failure and untrusted text. Official Agentware Trap
Pack results have yet to be verified.
