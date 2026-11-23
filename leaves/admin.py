from django.contrib import admin

from .models import Department, Employee, LeaveBalance, LeaveRequest


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    search_fields = ["name"]


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ["emp_code", "name", "email", "department", "is_manager"]
    list_select_related = ["department"]
    list_filter = ["department", "is_manager"]
    search_fields = ["emp_code", "name", "email"]
    raw_id_fields = ["manager", "user"]


@admin.register(LeaveBalance)
class LeaveBalanceAdmin(admin.ModelAdmin):
    list_display = ["employee", "leave_type", "year", "total_days", "used_days"]
    list_select_related = ["employee"]
    raw_id_fields = ["employee"]


@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = ["employee", "leave_type", "start_date", "end_date", "days", "status"]
    list_select_related = ["employee"]
    list_filter = ["status", "leave_type"]
    raw_id_fields = ["employee", "reviewed_by"]
