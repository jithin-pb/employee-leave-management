from django.urls import path

from . import views

urlpatterns = [
    path("leaves/", views.LeaveRequestListCreateView.as_view(), name="leave-list"),
    path("leaves/<int:pk>/approve/", views.approve_leave_view, name="leave-approve"),
    path("leaves/<int:pk>/reject/", views.reject_leave_view, name="leave-reject"),
    path("reports/leaves.csv", views.export_leave_report, name="leave-export"),
    path("reports/approved-days-by-department/", views.department_approved_days, name="dept-approved-days"),
]
