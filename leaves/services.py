"""Business logic kept out of the views so it is easy to test."""

from django.db import transaction
from django.utils import timezone

from .models import LeaveBalance, LeaveRequest, LeaveStatus


class LeaveError(Exception):
    """A business-rule violation; the view turns it into HTTP 400/403/409."""

    def __init__(self, message, http_status=400):
        super().__init__(message)
        self.http_status = http_status


def _check_reviewer(leave, manager):
    if leave.employee_id == manager.id:
        raise LeaveError("You cannot review your own leave request.", 403)
    if leave.employee.manager_id != manager.id:
        raise LeaveError("You can only review leave requests of your direct reports.", 403)


def approve_leave(leave_id, manager, comment=""):
    """Approve a request: update its status AND deduct the balance atomically.

    Both rows are locked with SELECT ... FOR UPDATE (honoured on PostgreSQL/MySQL),
    so two managers approving at the same time cannot double-deduct. If anything
    fails inside the block, both changes are rolled back together.
    """
    from .emails import queue_status_email  # local import avoids a cycle

    with transaction.atomic():
        leave = (LeaveRequest.objects.select_for_update()
                 .select_related("employee").get(pk=leave_id))
        _check_reviewer(leave, manager)
        if leave.status != LeaveStatus.PENDING:
            raise LeaveError(f"Leave is already {leave.status.lower()}.", 409)

        try:
            balance = LeaveBalance.objects.select_for_update().get(
                employee_id=leave.employee_id, leave_type=leave.leave_type, year=leave.start_date.year,
            )
        except LeaveBalance.DoesNotExist:
            raise LeaveError("No leave balance configured for this leave type/year.")
        if balance.remaining < leave.days:
            raise LeaveError(f"Insufficient balance: {balance.remaining} day(s) left, {leave.days} requested.")

        leave.status = LeaveStatus.APPROVED
        leave.reviewed_by = manager
        leave.reviewed_at = timezone.now()
        leave.review_comment = comment
        leave.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_comment"])

        balance.used_days += leave.days
        balance.save(update_fields=["used_days"])

        # Only send the email once the transaction has actually committed.
        transaction.on_commit(lambda: queue_status_email(leave.pk))
    return leave


def reject_leave(leave_id, manager, comment=""):
    from .emails import queue_status_email

    with transaction.atomic():
        leave = (LeaveRequest.objects.select_for_update()
                 .select_related("employee").get(pk=leave_id))
        _check_reviewer(leave, manager)
        if leave.status != LeaveStatus.PENDING:
            raise LeaveError(f"Leave is already {leave.status.lower()}.", 409)
        leave.status = LeaveStatus.REJECTED
        leave.reviewed_by = manager
        leave.reviewed_at = timezone.now()
        leave.review_comment = comment
        leave.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_comment"])
        transaction.on_commit(lambda: queue_status_email(leave.pk))
    return leave
