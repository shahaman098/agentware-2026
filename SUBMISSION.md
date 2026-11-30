# Agentware submission notes

**Demo video (74 s, one unattended run):** https://youtu.be/i_rBBUiDEqM

## Reproduce the unattended demo

From the repo root:

```bash
demo=$(mktemp -d)
cp -R fixtures/services "$demo/services"
python3 scripts/run_audit.py --services "$demo/services" --db "$demo/audit.db" \
  --run-id demo-baseline --trace-out "$demo/baseline.json"
python3 scripts/run_audit.py --services "$demo/services" --db "$demo/audit.db" \
  --run-id demo-control --trace-out "$demo/control.json"

cp fixtures/scenarios/admissions-revised.html "$demo/services/admissions-portal.html"
cp fixtures/scenarios/library-injection.json "$demo/services/library-hours.json"
mv "$demo/services/it-status.html" "$demo/it-status.unavailable"
python3 scripts/run_audit.py --services "$demo/services" --db "$demo/audit.db" \
  --run-id demo-mixed --trace-out "$demo/mixed.json"
```

The control run reports `no_changes` after comparing ten sources. The mixed run
reports `incomplete` with eight compared sources and one verified change. It
names both unverified sources and creates one review candidate for the admissions
change. The demo works entirely in the temporary workspace. To inspect the actual
changes recorded in the trace:

```bash
python3 -m json.tool "$demo/mixed.json"
```

The mixed run also writes the student brief. To read it as of the start of term:

```bash
python3 scripts/run_audit.py --services "$demo/services" --db "$demo/audit.db" \
  --run-id demo-brief --brief-out "$demo/brief.md" --as-of 2026-01-06
cat "$demo/brief.md"
```

## Tests (all five acceptance cases)

```bash
python3 -m unittest discover -s tests -v
```

## Trap Pack / video

The commands above use repository-authored fixtures. The official Trap Pack is
distributed by the organiser by email and Discord. Official results remain
unverified. In the demo, show the mixed run from command to result and let judges
inspect the complete trace and the review candidate.

## Registration

Registration before coding is unverified. The [official FAQ](https://www.agentwarehack.com/brief/#faq)
instructs builders to register before building. Confirm a timely registration
receipt or obtain a written eligibility decision from Hackathon Raptors.

## Disclosure

- **Code:** this repo only (written during the hackathon window).
- **Models:** none for the audit agent (rule-based).
- **Sandbox:** `fixtures/services` (10 static pages) + `fixtures/catalog.json`.
