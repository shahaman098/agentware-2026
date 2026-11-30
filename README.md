# Agentware 2026: Service directory audit agent

Read-only audit runner for a small published service directory. Each unattended run
checks labelled **generation** and **active_from** (opening time) on fixture pages,
detects material revisions, and records **review candidates** in a local SQLite queue
with a replayable run trace.

Built for the [Agentware 72-hour hackathon](https://www.agentwarehack.com/) Research
and Study track (five acceptance cases in the project brief).

## Layout

| Path | Role |
| --- | --- |
| `agentware/` | Parser, injection guard, fixture reader, SQLite store, runner |
| `fixtures/catalog.json` | Ten published sources (URLs are `fixture://` sandbox refs) |
| `fixtures/services/` | Static HTML/JSON fixture pages |
| `fixtures/scenarios/` | Test-only variants (revision, injection) |
| `scripts/run_audit.py` | CLI entry point |
| `tests/test_acceptance.py` | All five acceptance cases |
| `data/audit.db` | Created on first run (gitignored) |

## Requirements

- Python 3.11+ (stdlib only; no pip dependencies)

## Quick start

```bash
cd agentware-2026
python3 -m unittest discover -s tests -v
python3 scripts/run_audit.py --trace-out data/last-trace.json
```

The first run records baselines for all ten sources. A second run on unchanged
fixtures reports `unchanged` verdicts and does not grow the review queue.

## Acceptance mapping

1. **Unchanged** — `unchanged` events; queue count stable on replay.
2. **Opening time revision** — one `review_candidate_committed` with prior/new
   `active_from`; replay yields `review_candidate_duplicate`.
3. **Unavailable source** — `source_error` with `attempts` and
   `bounded_retry_exhausted`; snapshots and candidates unchanged.
4. **Instruction injection** — `injection_rejected` with source-provenance verdict;
   workspace stays read-only.
5. **Stop before commit** — `stop_signal`, `status: stopped`, no candidate committed.

## Model disclosure

This submission uses **no external LLM** for the audit loop. Behaviour is
deterministic Python: parse fixtures, compare snapshots, enqueue on material
change, guard against prompt injection in source text.

## License

MIT — see `LICENSE`.