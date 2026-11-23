from datetime import date

import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from leaves.models import Department, Employee, LeaveBalance, LeaveRequest, LeaveType

YEAR = date.today().year


@pytest.fixture(autouse=True)
def no_real_email(monkeypatch):
    """Never touch a real SMTP server or background thread in tests; record what would be sent."""
    sent = []
    monkeypatch.setattr("leaves.emails.queue_status_email", lambda leave_id: sent.append(leave_id))
    return sent


@pytest.fixture
def hr(db):
    return Department.objects.create(name="HR")


@pytest.fixture
def sales(db):
    return Department.objects.create(name="Sales")


def _employee(username, code, dept, is_manager=False, manager=None, casual=12):
    user = User.objects.create_user(username, password="pw")
    emp = Employee.objects.create(user=user, emp_code=code, name=username.title(),
                                  email=f"{username}@example.com", department=dept,
                                  is_manager=is_manager, manager=manager, date_joined=date(2022, 1, 1))
    LeaveBalance.objects.create(employee=emp, leave_type=LeaveType.CASUAL, year=YEAR, total_days=casual)
    return emp


@pytest.fixture
def manager(hr):
    return _employee("meera", "M1", hr, is_manager=True)


@pytest.fixture
def employee(hr, manager):
    return _employee("arun", "E1", hr, manager=manager)


@pytest.fixture
def make_employee():
    return _employee


@pytest.fixture
def client_for():
    def _client(emp):
        c = APIClient()
        c.force_authenticate(emp.user)
        return c
    return _client


@pytest.fixture
def make_leave():
    def _make(emp, start, end, leave_type=LeaveType.CASUAL, **kw):
        return LeaveRequest.objects.create(employee=emp, leave_type=leave_type,
                                           start_date=start, end_date=end, **kw)
    return _make
