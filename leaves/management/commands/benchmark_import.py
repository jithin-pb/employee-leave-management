"""Measure peak Python memory of the CSV import with tracemalloc, for a small and a large file."""

import os
import tempfile
import time
import tracemalloc

from django.core.management.base import BaseCommand

from leaves.csv_import import import_employees
from django.db import connection

from leaves.models import Employee, LeaveBalance, LeaveRequest
from leaves.sample_data import generate_employee_csv


def wipe_employees():
    """Raw DELETE: the ORM's cascade collector hits SQLite's variable limit at 100k rows."""
    with connection.cursor() as cur:
        for model in (LeaveRequest, LeaveBalance, Employee):
            cur.execute(f"DELETE FROM {model._meta.db_table}")


def measure(csv_path, err_path, batch_size):
    wipe_employees()
    tracemalloc.start()
    t0 = time.perf_counter()
    stats = import_employees(csv_path, err_path, batch_size)
    elapsed = time.perf_counter() - t0
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return stats, peak, elapsed


class Command(BaseCommand):
    help = "Compare tracemalloc peak memory for a small vs large CSV import."

    def add_arguments(self, parser):
        parser.add_argument("--small", type=int, default=1_000)
        parser.add_argument("--large", type=int, default=100_000)
        parser.add_argument("--batch-size", type=int, default=1000)

    def handle(self, *args, **opts):
        lines = [f"{'rows':>10} {'created':>9} {'invalid':>8} {'peak MiB':>9} {'seconds':>8}"]
        with tempfile.TemporaryDirectory() as tmp:
            for n in (opts["small"], opts["large"]):
                path = os.path.join(tmp, f"emp_{n}.csv")
                generate_employee_csv(path, n)
                stats, peak, secs = measure(path, os.path.join(tmp, f"err_{n}.csv"), opts["batch_size"])
                lines.append(f"{n:>10} {stats.created:>9} {stats.invalid:>8} "
                             f"{peak / 1024 / 1024:>9.2f} {secs:>8.1f}")
        wipe_employees()
        self.stdout.write("\n".join(lines))
