# buildcost-engine

The financial core of a construction management tool: budgets by cost code,
subcontracts and purchase orders, change orders, forecast to complete,
retainage and monthly pay applications (AIA G702/G703 style). One approved
change order touches the budget, a commitment, the forecast and the next pay
application at once, and every report has to agree to the cent.

## Targets

- a project with 500 cost codes and 2,000 change orders: every report reconciles to the cent
- full recalculation in under 5 s on 4 cores
- issued pay applications never change; late changes appear as adjustments in the next one
- retainage held and released always balance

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
