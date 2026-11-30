# Agent architecture and model disclosure

**Track:** Research & Study.

The audit is a Python CLI for checking labelled opening times and generations in a
local service-directory fixture catalog. An operator starts a run. The runner loads
each fixture from the supplied workspace, parses the fields, compares them against
the prior SQLite snapshot, and queues material revisions for human review.
The coverage summary records how many sources had a usable comparison and names
the sources the runner could not verify.

| Component | Role |
| --- | --- |
| `scripts/run_audit.py` | CLI entry point and JSON summary |
| `agentware/source.py` and `agentware/parse.py` | Fixture reading, retry and parsing |
| `agentware/runner.py` | Comparison, coverage and trace |
| `agentware/store.py` | Local snapshots, candidate queue and traces |

The runner uses Python 3.11+ and SQLite through the Python standard library. Its
actions are local fixture reads and writes to the selected database and optional
trace path. No runtime API keys, accounts, hosted models, or model downloads are
required. Codex assisted development. The runtime is deterministic and uses no
language model. See [SAFETY.md](SAFETY.md) for the control boundaries.
