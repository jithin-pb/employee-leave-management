from django.conf import settings
from django.db import models


class Department(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class Employee(models.Model):
    # Optional link to a login account. Imported employees may not have one yet.
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="employee",
    )
    emp_code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=150)
    email = models.EmailField(unique=True)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="employees")
    manager = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="reports",
    )
    is_manager = models.BooleanField(default=False)
    date_joined = models.DateField()

    def __str__(self):
        return f"{self.emp_code} - {self.name}"


class LeaveType(models.TextChoices):
    CASUAL = "CASUAL", "Casual"
    SICK = "SICK", "Sick"
    EARNED = "EARNED", "Earned"


class LeaveBalance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="balances")
    leave_type = models.CharField(max_length=10, choices=LeaveType.choices)
    year = models.PositiveIntegerField()
    total_days = models.PositiveIntegerField(default=0)
    used_days = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["employee", "leave_type", "year"], name="uniq_balance"),
            # Database-level guard: used can never exceed total, even under a race.
            models.CheckConstraint(
                condition=models.Q(used_days__lte=models.F("total_days")), name="used_lte_total",
            ),
        ]

    @property
    def remaining(self):
        return self.total_days - self.used_days

    def __str__(self):
        return f"{self.employee.emp_code} {self.leave_type} {self.year}: {self.remaining}"


class LeaveStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    APPROVED = "APPROVED", "Approved"
    REJECTED = "REJECTED", "Rejected"


class LeaveRequest(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="leave_requests")
    leave_type = models.CharField(max_length=10, choices=LeaveType.choices)
    start_date = models.DateField()
    end_date = models.DateField()
    # Stored (not computed on the fly) so reports can SUM() it in the database.
    days = models.PositiveIntegerField(editable=False)
    reason = models.TextField(blank=True)
    status = models.CharField(
        max_length=10, choices=LeaveStatus.choices, default=LeaveStatus.PENDING, db_index=True,
    )
    reviewed_by = models.ForeignKey(
        Employee, null=True, blank=True, on_delete=models.SET_NULL, related_name="reviewed_leaves",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["employee", "status"])]

    def save(self, *args, **kwargs):
        self.days = (self.end_date - self.start_date).days + 1  # inclusive calendar days
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.employee.emp_code} {self.leave_type} {self.start_date}->{self.end_date} [{self.status}]"
