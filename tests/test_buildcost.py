from decimal import Decimal

import pytest

from buildcost.project import (
    ChangeOrder, ChangeOrderLine, Commitment, CommitmentLine, COStatus, Project, ProjectError,
)

D = Decimal


@pytest.fixture
def project():
    p = Project("Clinic expansion")
    p.add_cost_code("03-300", D("250000"))  # concrete
    p.add_cost_code("26-000", D("180000"))  # electrical
    p.add_commitment(Commitment("SC-1", "Béton Laval", D("10"),
                                [CommitmentLine("03-300", "Foundations and slabs", D("240000"))]))
    p.add_commitment(Commitment("SC-2", "Électro Nord", D("10"),
                                [CommitmentLine("26-000", "Electrical rough-in and finish", D("175000"))]))
    return p


def test_budget_report_initial(project):
    r = project.budget_report()["03-300"]
    assert (r["original"], r["revised"], r["committed"], r["uncommitted"]) == (
        D("250000.00"), D("250000.00"), D("240000"), D("10000.00"))


def test_change_order_lifecycle_updates_budget_and_commitment(project):
    project.add_change_order(ChangeOrder("CO-1", "Extra footing", (ChangeOrderLine("03-300", D("12500"), "SC-1"),)))
    assert project.budget_report()["03-300"]["pending_changes"] == D("12500")
    project.approve("CO-1")
    r = project.budget_report()["03-300"]
    assert (r["approved_changes"], r["revised"], r["committed"], r["pending_changes"]) == (
        D("12500"), D("262500.00"), D("252500.00"), D("0.00"))
    with pytest.raises(ProjectError):
        project.approve("CO-1")


def test_rejected_change_order_has_no_effect(project):
    project.add_change_order(ChangeOrder("CO-2", "Upgrade panel", (ChangeOrderLine("26-000", D("8000"), "SC-2"),)))
    project.reject("CO-2")
    assert project.change_orders["CO-2"].status == COStatus.REJECTED
    assert project.budget_report()["26-000"]["revised"] == D("180000.00")


def test_pay_applications_with_retainage(project):
    project.record_progress("SC-1", {"03-300": D("25")})
    project.record_progress("SC-1", {"03-300": D("60")})
    app1, app2 = project.pay_app("SC-1", 1), project.pay_app("SC-1", 2)
    # App 1: 25% of 240,000 = 60,000; retainage 10% = 6,000; due 54,000
    assert (app1.completed_to_date, app1.retainage, app1.amount_due) == (D("60000.00"), D("6000.00"), D("54000.00"))
    # App 2: 60% = 144,000; retainage 14,400; previously certified 54,000 -> due 75,600
    assert (app2.completed_to_date, app2.retainage, app2.amount_due) == (D("144000.00"), D("14400.00"), D("75600.00"))
    assert app2.lines[0].this_period == D("84000.00") and app2.lines[0].pct_complete == D("60.0")


def test_progress_validation(project):
    project.record_progress("SC-1", {"03-300": D("50")})
    with pytest.raises(ProjectError, match="cannot go down"):
        project.record_progress("SC-1", {"03-300": D("40")})
    with pytest.raises(ProjectError):
        project.record_progress("SC-1", {"26-000": D("10")})
    with pytest.raises(ProjectError):
        project.pay_app("SC-1", 5)


def test_setup_validation(project):
    with pytest.raises(ProjectError):
        project.add_cost_code("03-300", D("1"))
    with pytest.raises(ProjectError):
        project.add_commitment(Commitment("SC-3", "X", D("10"), [CommitmentLine("99-999", "?", D("1"))]))
    with pytest.raises(ProjectError):
        project.add_change_order(ChangeOrder("CO-9", "?", (ChangeOrderLine("03-300", D("1"), "SC-404"),)))


@pytest.mark.xfail(strict=True, reason="Planned work: locked pay applications. A later change order must not alter an issued pay app.")
def test_issued_pay_app_never_changes(project):
    project.record_progress("SC-1", {"03-300": D("50")})
    before = project.pay_app("SC-1", 1).completed_to_date
    project.add_change_order(ChangeOrder("CO-3", "Extra slab", (ChangeOrderLine("03-300", D("20000"), "SC-1"),)))
    project.approve("CO-3")
    assert project.pay_app("SC-1", 1).completed_to_date == before
