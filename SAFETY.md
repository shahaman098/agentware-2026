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
- **Kill switch (enforced in code):** `run_audit.py` checks a stop file
  (`--stop-file`, default `data/STOP`) and SIGINT/SIGTERM before every source and
  again immediately before each review-queue write. A pending queue write is
  recorded in the trace as `pending_action: review_candidate_insert`,
  `outcome: cancelled`, and is not performed. Tests cover the stop before commit
  and a CLI run halted by the stop file.
- **Live monitoring:** the CLI streams each step to stderr (`[n/10] source ->
  decision`, retry attempts, prior/new opening time), plus a final status,
  queue delta and cost (`$0.00`, no model calls). `--pace` slows the run so an
  operator can watch and stop it.

Use the bundled fixture catalog or a trusted local catalog. The repository's
local fixture tests cover failure and untrusted text. Official Agentware Trap
Pack results have yet to be verified.
