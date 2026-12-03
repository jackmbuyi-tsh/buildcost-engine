# buildcost-engine

An incremental recalculation engine over an event-sourced cost ledger, with construction cost control (the financial core of a tool like Procore) as its first use. Every change on a construction program is an event: a budget line, a subcontract, a change order approved or rejected, progress recorded, a pay application issued, retainage released. Dozens of figures derive from those events (revised budget, committed cost, uncommitted, forecast to complete, every line of every pay application), and they all have to agree to the cent.

The engine has three parts:
- **an append-only event log** as the single source of truth, with locked accounting periods
- **a dependency graph of derived figures**: when an event arrives, only the figures it affects are recomputed
- **a deterministic projector** that rebuilds everything from the log, used as the reference the incremental engine is always checked against

**Consistency guarantee:** after every event, every derived figure equals what a full rebuild from the event log gives, to the cent.

## The hard problem

Deterministic replay of late changes into locked periods. A change order approved today can relate to work billed three months ago, in a period that's already certified and paid. The locked period must never change; the late change must become exact adjustments in the next open period; and the result must be the same whatever order the late events arrive in, as long as it's the same set of events.

## Targets

- scale: a generated program of 200 projects, 50,000 cost codes, 20,000 commitments and 1 million events
- after every event in a random stream, the incremental engine equals the full rebuild on every figure, to the cent
- applying the same set of late events in any order gives identical adjustments and identical final state
- issued pay applications are byte-for-byte identical before and after any later event
- invariants always hold: revised budget = original + approved changes; certified to date = completed - retainage; retainage held - released = retainage balance
- an incremental update in under 20 ms (95th percentile) and a full rebuild of 1 million events in under 5 minutes on 4 cores

## Plan

1. Event types and the append-only log, the full-rebuild projector (reference), period locking, the invariants as checks.
2. The dependency graph of derived figures, incremental recalculation, continuous equivalence checks against the full rebuild.
3. Late changes into locked periods (adjustments in the next open period, order independence), retainage release, forecast to complete.
4. The generated 200-project program, performance targets, property-based tests with random event streams and permutations of late events.

## Stack

Python 3.12, `decimal` for every amount, PostgreSQL for the event log and snapshots, SQLAlchemy 2, FastAPI, pydantic, pytest and hypothesis. The dependency graph and the incremental engine are written in the project, with no external framework. The workspace has no internet, so programs and event streams are generated with seeds at realistic scale. No GPU or Docker needed.

## Status

This is the starting scaffold.

| Area | State |
|---|---|
| Cost codes with original budgets | done |
| Commitments with schedule of values and retainage % | done |
| Change orders: pending, approved, rejected; approval updates budget and commitment together | done |
| Budget report: original, approved changes, revised, committed, uncommitted, pending | done |
| Progress by period (cumulative %, never decreasing) and pay applications with retainage | done |
| Locked pay applications, late changes as adjustments | planned |
| Change events (before they become change orders), potential change orders | planned |
| Direct costs, forecast to complete per cost code | planned |
| Retainage release, stored materials | planned |
| PostgreSQL storage, generated large projects, performance | planned |
| Property-based tests with random change histories | planned |
| Append-only event log as the single source of truth | planned |
| Full-rebuild projector (reference) and continuous equivalence checks | planned |
| Dependency graph of derived figures, incremental recalculation | planned |
| Order-independent replay of late events into locked periods | planned |
| Generated 200-project program, 1 million events | planned |

`tests/test_buildcost.py` has one test marked `xfail(strict=True)`: approving a
change order after pay application #1 was issued changes pay application #1.

## Run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
```

## License

MIT, see [LICENSE](LICENSE).
