"""In-memory construction project: budget, commitments, change orders, pay applications.

Current version:
  - budget report by cost code: original, approved changes, revised, committed, pending
  - change orders move from pending to approved or rejected; approval updates the
    budget and the commitment's schedule of values at the same time
  - pay applications store % complete per commitment line per period, and compute
    work completed, retainage and amount due

Known gap: pay application amounts are computed from the CURRENT scheduled values
every time they are read, so approving a change order changes pay applications
that were already issued (see the xfail test). Locking issued periods and
posting late changes as adjustments is planned work, as are forecast to complete,
retainage release, direct costs and persistence.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def cents(d: Decimal) -> Decimal:
    return d.quantize(CENT, rounding=ROUND_HALF_UP)


class ProjectError(ValueError):
    pass


class COStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass
class CommitmentLine:
    cost_code: str
    description: str
    scheduled_value: Decimal


@dataclass
class Commitment:
    id: str
    vendor: str
    retainage_pct: Decimal
    lines: list[CommitmentLine]


@dataclass(frozen=True)
class ChangeOrderLine:
    cost_code: str
    amount: Decimal  # positive = adds cost, negative = credit
    commitment_id: str | None = None  # if set, also changes that commitment's line for this cost code


@dataclass
class ChangeOrder:
    id: str
    description: str
    lines: tuple[ChangeOrderLine, ...]
    status: COStatus = COStatus.PENDING


@dataclass(frozen=True)
class PayAppLine:
    cost_code: str
    scheduled_value: Decimal
    previous: Decimal
    this_period: Decimal
    completed_to_date: Decimal
    retainage: Decimal

    @property
    def pct_complete(self) -> Decimal:
        return (self.completed_to_date / self.scheduled_value * 100).quantize(Decimal("0.1")) \
            if self.scheduled_value else Decimal("0")


@dataclass(frozen=True)
class PayApp:
    commitment_id: str
    number: int
    lines: tuple[PayAppLine, ...]
    previous_certified: Decimal = ZERO  # net amount certified on earlier pay apps

    @property
    def completed_to_date(self) -> Decimal:
        return sum((l.completed_to_date for l in self.lines), ZERO)

    @property
    def retainage(self) -> Decimal:
        return sum((l.retainage for l in self.lines), ZERO)

    @property
    def amount_due(self) -> Decimal:
        """Completed to date, less retainage, less what was certified before (net of its retainage)."""
        return self.completed_to_date - self.retainage - self.previous_certified


@dataclass
class Project:
    name: str
    budget: dict[str, Decimal] = field(default_factory=dict)  # cost code -> original budget
    commitments: dict[str, Commitment] = field(default_factory=dict)
    change_orders: dict[str, ChangeOrder] = field(default_factory=dict)
    # commitment id -> list of periods; each period maps cost code -> cumulative % complete
    progress: dict[str, list[dict[str, Decimal]]] = field(default_factory=dict)

    # ---------------------------------------------------------- setup

    def add_cost_code(self, code: str, original_budget: Decimal) -> None:
        if code in self.budget:
            raise ProjectError(f"cost code {code} already exists")
        if original_budget < 0:
            raise ProjectError("budget cannot be negative")
        self.budget[code] = cents(original_budget)

    def add_commitment(self, commitment: Commitment) -> None:
        if commitment.id in self.commitments:
            raise ProjectError(f"commitment {commitment.id} already exists")
        for line in commitment.lines:
            if line.cost_code not in self.budget:
                raise ProjectError(f"unknown cost code {line.cost_code}")
        if not Decimal("0") <= commitment.retainage_pct <= Decimal("100"):
            raise ProjectError("retainage must be between 0 and 100%")
        self.commitments[commitment.id] = commitment
        self.progress[commitment.id] = []

    # ---------------------------------------------------------- change orders

    def add_change_order(self, co: ChangeOrder) -> None:
        if co.id in self.change_orders:
            raise ProjectError(f"change order {co.id} already exists")
        for l in co.lines:
            if l.cost_code not in self.budget:
                raise ProjectError(f"unknown cost code {l.cost_code}")
            if l.commitment_id and l.commitment_id not in self.commitments:
                raise ProjectError(f"unknown commitment {l.commitment_id}")
        self.change_orders[co.id] = co

    def approve(self, co_id: str) -> None:
        co = self._pending(co_id)
        for l in co.lines:
            if l.commitment_id:
                commitment = self.commitments[l.commitment_id]
                line = next((x for x in commitment.lines if x.cost_code == l.cost_code), None)
                if line is None:
                    commitment.lines.append(CommitmentLine(l.cost_code, co.description, cents(l.amount)))
                else:
                    line.scheduled_value = cents(line.scheduled_value + l.amount)
        co.status = COStatus.APPROVED

    def reject(self, co_id: str) -> None:
        self._pending(co_id).status = COStatus.REJECTED

    def _pending(self, co_id: str) -> ChangeOrder:
        co = self.change_orders.get(co_id)
        if co is None:
            raise ProjectError(f"unknown change order {co_id}")
        if co.status != COStatus.PENDING:
            raise ProjectError(f"change order {co_id} is already {co.status.value}")
        return co

    # ---------------------------------------------------------- reports

    def budget_report(self) -> dict[str, dict[str, Decimal]]:
        report = {}
        for code, original in self.budget.items():
            approved = sum((l.amount for co in self.change_orders.values() if co.status == COStatus.APPROVED
                            for l in co.lines if l.cost_code == code), ZERO)
            pending = sum((l.amount for co in self.change_orders.values() if co.status == COStatus.PENDING
                           for l in co.lines if l.cost_code == code), ZERO)
            committed = sum((l.scheduled_value for c in self.commitments.values() for l in c.lines
                             if l.cost_code == code), ZERO)
            revised = original + approved
            report[code] = {"original": original, "approved_changes": approved, "revised": revised,
                            "committed": committed, "uncommitted": revised - committed, "pending_changes": pending}
        return report

    # ---------------------------------------------------------- pay applications

    def record_progress(self, commitment_id: str, pct_complete: dict[str, Decimal]) -> int:
        """Record cumulative % complete per cost code for a new period. Returns the pay app number."""
        commitment = self.commitments[commitment_id]
        codes = {l.cost_code for l in commitment.lines}
        periods = self.progress[commitment_id]
        prev = periods[-1] if periods else {}
        for code, pct in pct_complete.items():
            if code not in codes:
                raise ProjectError(f"{code} is not on commitment {commitment_id}")
            if not Decimal("0") <= pct <= Decimal("100"):
                raise ProjectError("% complete must be between 0 and 100")
            if pct < prev.get(code, Decimal("0")):
                raise ProjectError(f"% complete for {code} cannot go down")
        periods.append({**prev, **pct_complete})
        return len(periods)

    def pay_app(self, commitment_id: str, number: int) -> PayApp:
        commitment = self.commitments[commitment_id]
        periods = self.progress[commitment_id]
        if not 1 <= number <= len(periods):
            raise ProjectError(f"pay application {number} does not exist")
        now, before = periods[number - 1], (periods[number - 2] if number > 1 else {})
        rate = commitment.retainage_pct / 100
        lines = []
        prev_certified = ZERO
        for l in commitment.lines:
            done = cents(l.scheduled_value * now.get(l.cost_code, Decimal("0")) / 100)
            prev = cents(l.scheduled_value * before.get(l.cost_code, Decimal("0")) / 100)
            lines.append(PayAppLine(l.cost_code, l.scheduled_value, prev, done - prev, done, cents(done * rate)))
            prev_certified += prev - cents(prev * rate)
        return PayApp(commitment_id, number, tuple(lines), prev_certified)
