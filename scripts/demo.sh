#!/usr/bin/env bash
# One unattended run, trigger to result, for the demo video. Uses a temp workspace.
set -euo pipefail
cd "$(dirname "$0")/.."
demo=$(mktemp -d); cp -R fixtures/services "$demo/services"
run() { python3 scripts/run_audit.py --services "$demo/services" --db "$demo/audit.db" "$@"; }
echo "== 1. Baseline: first look at 10 student-service pages"; run --quiet --run-id baseline >/dev/null
echo "== 2. Pages change overnight: admissions moves, library page carries an injection, IT status goes down"
cp fixtures/scenarios/admissions-revised.html "$demo/services/admissions-portal.html"
cp fixtures/scenarios/library-injection.json "$demo/services/library-hours.json"
mv "$demo/services/it-status.html" "$demo/it-status.unavailable"
echo "== 3. Unattended run"; run --run-id watch --pace "${PACE:-0.6}" --brief-out "$demo/brief.md" --as-of 2026-01-06 \
  --trace-out "$demo/trace.json" --stop-file "$demo/STOP" >/dev/null
echo; echo "== 4. The brief it filed"; cat "$demo/brief.md"; sleep "${HOLD:-0}"
echo "== 5. Replay: same change is not queued twice"
run --quiet --run-id replay --brief-out "$demo/brief2.md" | python3 -c 'import json,sys;d=json.load(sys.stdin);print("status",d["status"],"| verdict",d["coverage"]["verdict"])'
echo "== 6. Kill switch: STOP file appears mid-run"
mv "$demo/it-status.unavailable" "$demo/services/it-status.html"
(sleep "${KILL_AFTER:-2}"; touch "$demo/STOP") &
run --run-id killed --pace "${PACE:-0.6}" --stop-file "$demo/STOP" --brief-out "$demo/brief3.md" >/dev/null; wait
echo "trace: $demo/trace.json"
