# Agentware submission notes

## One reproducible run (trigger → result)

From the repo root:

```bash
cd /Users/efi/Hackathons/agentware-2026
rm -f data/audit.db data/last-trace.json
python3 scripts/run_audit.py --run-id demo-baseline --trace-out data/last-trace.json
python3 scripts/run_audit.py --run-id demo-replay --trace-out data/replay-trace.json
```

Expected:

- `demo-baseline`: `status` `completed`, ten `baseline_recorded` events (first time),
  `queue_count_after` 0.
- `demo-replay`: `status` `completed`, ten `unchanged` verdicts for stable fixtures,
  `queue_count_after` still 0.

Inspect trace:

```bash
python3 -c "import json; t=json.load(open('data/last-trace.json')); print(t['run_id'], t['status'], len(t['events']))"
```

Database (review queue):

```bash
sqlite3 data/audit.db "SELECT COUNT(*) FROM review_candidates;"
```

## Tests (all five acceptance cases)

```bash
python3 -m unittest discover -s tests -v
```

## Trap Pack / video

When the official Trap Pack is released, drop scenario files under
`fixtures/scenarios/` and point `--services` or per-source overrides at them.
Record screen capture of the commands above plus one revision scenario
(copy `fixtures/scenarios/admissions-revised.html` over
`fixtures/services/admissions-portal.html`, run again, show one new review row).

## Registration

Not confirmed in Daily Log as of build time. Complete the form at
https://www.agentwarehack.com/ before submission.

## Disclosure

- **Code:** this repo only (written during the hackathon window).
- **Models:** none for the audit agent (rule-based).
- **Sandbox:** `fixtures/services` (10 static pages) + `fixtures/catalog.json`.