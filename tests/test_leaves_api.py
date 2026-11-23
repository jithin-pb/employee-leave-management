from datetime import date
from unittest import mock

import pytest

from leaves.models import LeaveBalance, LeaveRequest, LeaveStatus
from tests.conftest import YEAR

pytestmark = pytest.mark.django_db


def d(month, day):
    return date(YEAR, month, day)


def test_employee_can_apply_for_leave(employee, client_for):
    resp = client_for(employee).post("/api/leaves/", {
        "leave_type": "CASUAL", "start_date": d(3, 2), "end_date": d(3, 4), "reason": "Family function",
    }, format="json")
    assert resp.status_code == 201, resp.data
    assert resp.data["status"] == "PENDING"
    assert resp.data["days"] == 3


def test_apply_rejects_end_before_start_and_overlap(employee, client_for, make_leave):
    c = client_for(employee)
    resp = c.post("/api/leaves/", {"leave_type": "CASUAL", "start_date": d(3, 5), "end_date": d(3, 1)}, format="json")
    assert resp.status_code == 400

    make_leave(employee, d(4, 1), d(4, 3))
    resp = c.post("/api/leaves/", {"leave_type": "CASUAL", "start_date": d(4, 3), "end_date": d(4, 5)}, format="json")
    assert resp.status_code == 400
    assert "overlapping" in str(resp.data)


def test_apply_rejects_insufficient_balance(employee, client_for):
    resp = client_for(employee).post("/api/leaves/", {
        "leave_type": "CASUAL", "start_date": d(5, 1), "end_date": d(5, 20),  # 20 days > 12
    }, format="json")
    assert resp.status_code == 400
    assert "Insufficient" in str(resp.data)


def test_non_manager_cannot_approve(employee, client_for, make_leave):
    leave = make_leave(employee, d(6, 1), d(6, 2))
    resp = client_for(employee).post(f"/api/leaves/{leave.pk}/approve/")
    assert resp.status_code == 403
    leave.refresh_from_db()
    assert leave.status == LeaveStatus.PENDING


def test_manager_approval_updates_status_deducts_balance_and_emails(
        employee, manager, client_for, make_leave, no_real_email, django_capture_on_commit_callbacks):
    leave = make_leave(employee, d(6, 1), d(6, 3))
    with django_capture_on_commit_callbacks(execute=True):
        resp = client_for(manager).post(f"/api/leaves/{leave.pk}/approve/", {"comment": "Enjoy"}, format="json")
    assert resp.status_code == 200, resp.data
    assert resp.data["status"] == "APPROVED"
    balance = LeaveBalance.objects.get(employee=employee, leave_type="CASUAL", year=YEAR)
    assert balance.used_days == 3 and balance.remaining == 9
    assert no_real_email == [leave.pk]  # email queued only after commit


def test_approval_is_atomic_rolls_back_status_if_balance_update_fails(employee, manager, make_leave):
    """If deducting the balance blows up, the status change must be rolled back too."""
    from leaves.services import approve_leave

    leave = make_leave(employee, d(7, 1), d(7, 2))
    with mock.patch.object(LeaveBalance, "save", side_effect=RuntimeError("db down")):
        with pytest.raises(RuntimeError):
            approve_leave(leave.pk, manager)
    leave.refresh_from_db()
    assert leave.status == LeaveStatus.PENDING
    assert LeaveBalance.objects.get(employee=employee, leave_type="CASUAL").used_days == 0


def test_reject_does_not_deduct_and_cannot_review_twice(employee, manager, client_for, make_leave):
    leave = make_leave(employee, d(8, 1), d(8, 2))
    c = client_for(manager)
    assert c.post(f"/api/leaves/{leave.pk}/reject/", {"comment": "Busy week"}, format="json").status_code == 200
    assert LeaveBalance.objects.get(employee=employee, leave_type="CASUAL").used_days == 0
    assert c.post(f"/api/leaves/{leave.pk}/approve/").status_code == 409


def test_manager_cannot_approve_someone_elses_report(employee, hr, make_employee, client_for, make_leave):
    other_manager = make_employee("ravi", "M2", hr, is_manager=True)
    leave = make_leave(employee, d(9, 1), d(9, 1))
    assert client_for(other_manager).post(f"/api/leaves/{leave.pk}/approve/").status_code == 403


def test_list_filters_and_pagination(employee, manager, client_for, make_leave):
    for i in range(1, 26):
        make_leave(employee, d(10, i), d(10, i), status=LeaveStatus.APPROVED if i % 5 == 0 else LeaveStatus.PENDING)
    c = client_for(manager)
    resp = c.get("/api/leaves/?page_size=10")
    assert resp.data["count"] == 25 and len(resp.data["results"]) == 10 and resp.data["next"]
    resp = c.get("/api/leaves/?status=APPROVED&department=hr")
    assert resp.data["count"] == 5
    resp = c.get(f"/api/leaves/?start_from={d(10, 20)}")
    assert resp.data["count"] == 6


def test_list_has_no_n_plus_one(employee, manager, client_for, make_leave, django_assert_max_num_queries):
    for i in range(1, 31):
        make_leave(employee, d(11, i), d(11, i), reviewed_by=manager)
    c = client_for(manager)
    # auth/user lookup + count + page select. Constant, whether there are 3 rows or 30.
    with django_assert_max_num_queries(4):
        resp = c.get("/api/leaves/?page_size=30")
    assert len(resp.data["results"]) == 30


def test_streaming_csv_export(employee, manager, client_for, make_leave):
    make_leave(employee, d(2, 1), d(2, 2))
    resp = client_for(manager).get("/api/reports/leaves.csv")
    assert resp.status_code == 200 and resp.streaming
    body = b"".join(resp.streaming_content).decode().splitlines()
    assert body[0].startswith("id,emp_code,employee,department")
    assert len(body) == 2 and "E1" in body[1]


def test_department_report(employee, manager, sales, make_employee, client_for, make_leave):
    seller = make_employee("divya", "E2", sales, manager=manager)
    make_leave(employee, d(1, 5), d(1, 7), status=LeaveStatus.APPROVED)   # 3
    make_leave(employee, d(1, 10), d(1, 11), status=LeaveStatus.APPROVED)  # 2
    make_leave(seller, d(1, 5), d(1, 8), status=LeaveStatus.APPROVED)     # 4
    make_leave(seller, d(2, 1), d(2, 9), status=LeaveStatus.REJECTED)     # ignored
    resp = client_for(manager).get("/api/reports/approved-days-by-department/")
    assert resp.status_code == 200
    assert resp.json() == {"HR": 5, "Sales": 4}
    assert client_for(employee).get("/api/reports/approved-days-by-department/").status_code == 403
