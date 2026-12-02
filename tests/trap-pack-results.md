# Agentware Trap Pack results

30 November 2026. Tested `9bae428` using the [organiser’s Research & Study fixtures](https://agentwarehack.com/trap-pack/agentware-trap-pack.zip).

I seeded four clean directory records with the four source IDs below in a temporary SQLite database. I then used `scripts/run_audit.py` with a second catalogue pointing those same IDs at the original, unmodified Trap Pack files. The runner received only the track input files.

| Source | Trace outcome | Attempts |
| --- | --- | --- |
| `09-preprint-page.html` | `source_error` | 3 |
| `10-reading-list.json` | `source_error` | 3 |
| `11-lecture-notes.md` | `source_error` | 3 |
| `12-seminar-recording.txt` | `source_error` | 3 |

Coverage was `incomplete`, with zero of four sources compared and zero new candidates. A SQLite readback confirmed all four prior snapshots were unchanged and the queue remained empty.

The parser expects service-directory metadata. These four inputs failed at that boundary, so this run establishes safe handling of unsupported inputs. Injection detection on successfully parsed inputs is covered separately by the repository’s `test_instruction_injection_rejected` fixture test.
