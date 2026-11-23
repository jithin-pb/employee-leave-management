from datetime import date

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from leaves.models import Department, Employee, LeaveBalance, LeaveType


class Command(BaseCommand):
    help = "Create demo users: manager 'meera' and employees 'arun', 'divya' (password: pass1234)."

    def handle(self, *args, **opts):
        year = date.today().year
        hr, _ = Department.objects.get_or_create(name="HR")
        sales, _ = Department.objects.get_or_create(name="Sales")

        def make(username, code, name, dept, is_manager=False, manager=None):
            user, created = User.objects.get_or_create(username=username, defaults={"email": f"{username}@example.com"})
            if created:
                user.set_password("pass1234")
                user.save()
            emp, _ = Employee.objects.update_or_create(
                emp_code=code,
                defaults=dict(user=user, name=name, email=f"{username}@example.com", department=dept,
                              is_manager=is_manager, manager=manager, date_joined=date(2022, 1, 1)))
            for lt, total in [(LeaveType.CASUAL, 12), (LeaveType.SICK, 10), (LeaveType.EARNED, 15)]:
                LeaveBalance.objects.get_or_create(employee=emp, leave_type=lt, year=year,
                                                   defaults={"total_days": total})
            return emp

        meera = make("meera", "M0001", "Meera Nair", hr, is_manager=True)
        make("arun", "E0001", "Arun Kumar", hr, manager=meera)
        make("divya", "E0002", "Divya Menon", sales, manager=meera)
        self.stdout.write(self.style.SUCCESS("Demo users ready: meera (manager), arun, divya — password pass1234"))
