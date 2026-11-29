import csv

from django.db.models import Q, Sum
from django.http import StreamingHttpResponse
from rest_framework import generics, status
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from .decorators import manager_required
from .filters import LeaveRequestFilter
from .models import LeaveRequest, LeaveStatus
from .serializers import LeaveRequestSerializer, ReviewSerializer
from .services import LeaveError, approve_leave, reject_leave


def _current_employee(request):
    employee = getattr(request.user, "employee", None)
    if employee is None:
        raise PermissionDenied("Your account is not linked to an employee record.")
    return employee


class LeaveRequestListCreateView(generics.ListCreateAPIView):
    # GET lists (filtered + paginated), POST applies for leave
    serializer_class = LeaveRequestSerializer
    filterset_class = LeaveRequestFilter

    def get_queryset(self):
        employee = _current_employee(self.request)
        qs = LeaveRequest.objects.select_related("employee__department", "reviewed_by")  # avoid N+1
        if employee.is_manager:
            return qs.filter(Q(employee=employee) | Q(employee__manager=employee))
        return qs.filter(employee=employee)

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        if self.request.method == "POST":
            ctx["employee"] = _current_employee(self.request)
        return ctx


def _review(request, pk, action):
    body = ReviewSerializer(data=request.data)
    body.is_valid(raise_exception=True)
    try:
        leave = action(pk, request.employee, body.validated_data["comment"])
    except LeaveRequest.DoesNotExist:
        return Response({"detail": "Leave request not found."}, status=status.HTTP_404_NOT_FOUND)
    except LeaveError as exc:
        return Response({"detail": str(exc)}, status=exc.http_status)
    leave = LeaveRequest.objects.select_related("employee__department", "reviewed_by").get(pk=leave.pk)
    return Response(LeaveRequestSerializer(leave).data)


@api_view(["POST"])
@manager_required
def approve_leave_view(request, pk):
    return _review(request, pk, approve_leave)


@api_view(["POST"])
@manager_required
def reject_leave_view(request, pk):
    return _review(request, pk, reject_leave)


class _Echo:
    # fake file so csv.writer can be used with a StreamingHttpResponse
    def write(self, value):
        return value


EXPORT_HEADER = ["id", "emp_code", "employee", "department", "leave_type",
                 "start_date", "end_date", "days", "status", "reviewed_by", "created_at"]


def leave_report_rows(queryset):
    # streams one line at a time instead of building the whole CSV in memory
    writer = csv.writer(_Echo())
    yield writer.writerow(EXPORT_HEADER)
    rows = queryset.values_list(  # values_list + iterator(): skip building model instances
        "id", "employee__emp_code", "employee__name", "employee__department__name",
        "leave_type", "start_date", "end_date", "days", "status",
        "reviewed_by__name", "created_at",
    ).iterator(chunk_size=2000)
    for row in rows:
        yield writer.writerow(row)


@api_view(["GET"])
@manager_required
def export_leave_report(request):
    qs = LeaveRequestFilter(request.GET, queryset=LeaveRequest.objects.order_by("id")).qs
    response = StreamingHttpResponse(leave_report_rows(qs), content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="leave_report.csv"'
    return response


def approved_days_by_department():
    # e.g. {"HR": 12, "Sales": 8}
    rows = (LeaveRequest.objects.filter(status=LeaveStatus.APPROVED)
            .values("employee__department__name")
            .annotate(total=Sum("days"))
            .order_by("employee__department__name"))
    return {row["employee__department__name"]: row["total"] for row in rows}


@api_view(["GET"])
@manager_required
def department_approved_days(request):
    return Response(approved_days_by_department())
