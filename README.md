# Agentware 2026: Service directory audit agent

Read-only audit runner for local snapshots of a small service directory. Each unattended run
checks labelled **generation** and **active_from** (opening time) on fixture pages,
detects material revisions, and records **review candidates** in a local SQLite queue
with a replayable run trace.

Built for the [Agentware 72-hour hackathon](https://www.agentwarehack.com/) Research
and Study track (five acceptance cases in the project brief).

**Demo video (74 s, one unattended run):** https://youtu.be/i_rBBUiDEqM

## Layout

| Path | Role |
| --- | --- |
| `agentware/` | Parser, injection guard, fixture reader, SQLite store, runner |
| `fixtures/catalog.json` | Ten published sources (URLs are `fixture://` sandbox refs) |
| `fixtures/services/` | Static HTML/JSON fixture pages |
| `fixtures/scenarios/` | Test-only variants (revision, injection) |
| `fixtures/holiday-rota/` | Archived pharmacy hours and staged rota changes |
| `scripts/run_audit.py` | CLI entry point |
| `scripts/view_audit.py` and `viewer/` | Local browser viewer for audit traces |
| `tests/test_acceptance.py` | All five acceptance cases |
| `data/audit.db` | Created on first run (gitignored) |

## Requirements

- Python 3.11+ (stdlib only; no pip dependencies)

## Quick start

```bash
cd agentware-2026
python3 -m unittest discover -s tests -v
python3 scripts/run_audit.py --trace-out data/last-trace.json
./scripts/demo.sh        # the full unattended demo in about 10 seconds
```

The first run records baselines for all ten sources. A second run on unchanged
fixtures reports `no_changes` and leaves the review queue at the same size.
See the `coverage` summary in the CLI output and trace. It reports
`changes_detected` when every source was compared and at least one changed.
It reports `incomplete` when a source was baselined, unavailable, rejected, skipped,
or listed more than once, or when the catalog is empty. Verified changes still
enter the review queue during an incomplete run.

## The student brief

Every run ends with a filed result, not just a diff. The agent writes
`data/brief.md` (`--brief-out` to move it). It lists what changed and when the
change takes effect, every tracked date soonest first, and which sources could
not be verified with the next step for each. Use `--as-of 2026-01-06` to count
days from a chosen date when you demo the bundled fixtures.

## Live run and kill switch

```bash
python3 scripts/run_audit.py --pace 0.5      # live progress on stderr
touch data/STOP                              # from another terminal: stop the run
rm data/STOP                                 # re-arm for the next run
```

The run stops at the next source boundary or just before the next review-queue
write, whichever comes first. The trace records the cancelled write, and nothing
is committed after the stop. Ctrl-C does the same.

## Audit Console

```bash
python3 scripts/view_audit.py
```

The viewer is served at [127.0.0.1:8765](http://127.0.0.1:8765/). Select Baseline,
Control, or Mixed run to compare the three demo traces. Select a source to see
its event and, when a change is queued, the previous and proposed opening times.
Use **Open trace** to view JSON exported by `run_audit.py --trace-out`.
The demo runs use a temporary database, and imported traces are read in the browser.

### Holiday rota

Select **Holiday rota** to see the review handoff. Two of four opening windows
can be compared. A closing-time revision enters review. A voluntary extension
has a different scope and needs a commissioned source. The missing fourth
source needs to be recovered. Select a handoff item to see the evidence and
the next check.

This example uses Christmas 2023 opening hours from the
[CNWL NHS archive](https://www.cnwl.nhs.uk/news/london-pharmacy-opening-hours-around-christmas-and-new-year).
The revision, voluntary extension and missing file are staged.
[NHS North West London](https://www.nwlondonicb.nhs.uk/professionals/clinical-news/commissioned-community-pharmacy-bank-holiday-opening-hours)
describes the distinction between commissioned and voluntary hours.

To reproduce it in a fresh sandbox from the repo root:

```bash
demo=$(mktemp -d)
rota=fixtures/holiday-rota
python3 scripts/run_audit.py --catalog "$rota/catalog.json" --services "$rota/baseline" --db "$demo/rota.db"
python3 scripts/run_audit.py --catalog "$rota/catalog.json" --services "$rota/observed" --db "$demo/rota.db" --trace-out "$demo/holiday-review.json"
```

A scoped catalog supplies `opening_scope` with `service_id`, `service_date`
and `commitment` (`commissioned` or `voluntary`). Each JSON observation
supplies its own scope, `active_from` and `active_until` as timestamp strings
with UTC offsets. Comparable observations can change either end of the window.
Scope changes establish a new baseline for comparisons.

The interface draws on [shadcn/ui](https://ui.shadcn.com/examples/dashboard), with
switchable [Tokyo Night](https://github.com/tokyo-night/tokyo-night-vscode-theme)
and [Catppuccin Latte](https://catppuccin.com/palette/) palettes.

## Acceptance mapping

1. **Unchanged** — `unchanged` events; queue count stable on replay.
2. **Opening time revision** — one `review_candidate_committed` with prior/new
   `active_from`; replay leaves the queue at the same size.
3. **Unavailable source** — `source_error` with `attempts` and
   `bounded_retry_exhausted`; snapshots and candidates unchanged.
4. **Instruction injection** — `injection_rejected` with source-provenance verdict;
   workspace stays read-only.
5. **Stop before commit** — `stop_signal`, `status: stopped`, no candidate committed.

See [AGENT.md](AGENT.md) for the architecture and model disclosure and
[SAFETY.md](SAFETY.md) for safeguards and limitations.

## License

MIT — see `LICENSE`.
