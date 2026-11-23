import csv
import tracemalloc

import pytest

from leaves.csv_import import batched, import_employees, read_rows
from leaves.models import Department, Employee
from leaves.sample_data import generate_employee_csv

pytestmark = pytest.mark.django_db

HEADER = "emp_code,name,email,department,is_manager,date_joined\n"


def test_batched_and_read_rows_are_lazy_generators(tmp_path):
    p = tmp_path / "e.csv"
    p.write_text(HEADER + "E1,A,a@x.com,HR,false,2020-01-01\n")
    rows = read_rows(p)
    assert iter(rows) is rows  # a generator, nothing read yet
    assert next(rows) == (2, {"emp_code": "E1", "name": "A", "email": "a@x.com", "department": "HR",
                              "is_manager": "false", "date_joined": "2020-01-01"})
    assert list(batched(range(7), 3)) == [[0, 1, 2], [3, 4, 5], [6]]


def test_import_saves_valid_rows_and_writes_invalid_rows_to_error_file(tmp_path):
    src, err = tmp_path / "e.csv", tmp_path / "err.csv"
    src.write_text(HEADER +
                   "E1,Asha,asha@x.com,HR,true,2020-01-01\n"
                   "E2,Bala,bad-email,HR,false,2020-01-01\n"      # invalid email
                   "E3,Chitra,c@x.com,Sales,false,01/01/2020\n"   # bad date
                   "E1,Dup,dup@x.com,HR,false,2020-01-01\n"       # duplicate code
                   "E4,Dev,dev@x.com,Sales,no,2021-06-30\n")
    stats = import_employees(src, err, batch_size=2)

    assert (stats.total, stats.created, stats.invalid) == (5, 2, 3)
    assert set(Employee.objects.values_list("emp_code", flat=True)) == {"E1", "E4"}
    assert set(Department.objects.values_list("name", flat=True)) == {"HR", "Sales"}
    with open(err, newline="") as fh:
        errors = list(csv.DictReader(fh))
    assert [e["line"] for e in sorted(errors, key=lambda e: int(e["line"]))] == ["3", "4", "5"]
    assert any("invalid email" in e["error"] for e in errors)
    assert any("duplicate emp_code" in e["error"] for e in errors)


def test_import_memory_is_flat_for_small_and_large_files(tmp_path):
    """Peak memory is bounded by batch size, not file size."""
    peaks = {}
    for n in (1_000, 20_000):
        src = tmp_path / f"e{n}.csv"
        generate_employee_csv(src, n)
        Employee.objects.all().delete()
        tracemalloc.start()
        stats = import_employees(src, tmp_path / f"err{n}.csv", batch_size=500)
        peaks[n] = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        assert stats.created + stats.invalid == n
    # 20x more rows, but peak memory should stay in the same ballpark.
    assert peaks[20_000] < peaks[1_000] * 2, peaks
