import django_filters

from .models import LeaveRequest


class LeaveRequestFilter(django_filters.FilterSet):
    """?status=PENDING&leave_type=SICK&department=HR&employee=E00001&from=2026-01-01&to=2026-12-31"""

    department = django_filters.CharFilter(field_name="employee__department__name", lookup_expr="iexact")
    employee = django_filters.CharFilter(field_name="employee__emp_code", lookup_expr="iexact")
    start_from = django_filters.DateFilter(field_name="start_date", lookup_expr="gte", label="from")
    start_to = django_filters.DateFilter(field_name="start_date", lookup_expr="lte", label="to")

    class Meta:
        model = LeaveRequest
        fields = ["status", "leave_type", "department", "employee", "start_from", "start_to"]
