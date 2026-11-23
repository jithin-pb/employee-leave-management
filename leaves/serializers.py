from rest_framework import serializers

from .models import LeaveBalance, LeaveRequest, LeaveStatus


class LeaveRequestSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source="employee.emp_code", read_only=True)
    employee_name = serializers.CharField(source="employee.name", read_only=True)
    department = serializers.CharField(source="employee.department.name", read_only=True)
    reviewed_by_name = serializers.CharField(source="reviewed_by.name", read_only=True, default=None)

    class Meta:
        model = LeaveRequest
        fields = [
            "id", "employee_code", "employee_name", "department", "leave_type",
            "start_date", "end_date", "days", "reason", "status",
            "reviewed_by_name", "reviewed_at", "review_comment", "created_at",
        ]
        read_only_fields = ["days", "status", "reviewed_at", "review_comment", "created_at"]

    def validate(self, attrs):
        start, end = attrs["start_date"], attrs["end_date"]
        if end < start:
            raise serializers.ValidationError("end_date must be on or after start_date.")
        if start.year != end.year:
            raise serializers.ValidationError("A leave request cannot span two calendar years.")

        employee = self.context["employee"]
        days = (end - start).days + 1

        overlap = LeaveRequest.objects.filter(
            employee=employee,
            status__in=[LeaveStatus.PENDING, LeaveStatus.APPROVED],
            start_date__lte=end, end_date__gte=start,
        ).exists()
        if overlap:
            raise serializers.ValidationError("You already have a leave request overlapping these dates.")

        balance = LeaveBalance.objects.filter(
            employee=employee, leave_type=attrs["leave_type"], year=start.year,
        ).first()
        if balance is None or balance.remaining < days:
            left = balance.remaining if balance else 0
            raise serializers.ValidationError(
                f"Insufficient {attrs['leave_type'].lower()} balance: {left} day(s) left, {days} requested.")
        return attrs

    def create(self, validated_data):
        return LeaveRequest.objects.create(employee=self.context["employee"], **validated_data)


class ReviewSerializer(serializers.Serializer):
    comment = serializers.CharField(required=False, allow_blank=True, default="")
