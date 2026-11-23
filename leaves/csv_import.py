"""Memory-flat employee CSV import built from generators.

Pipeline:   read_rows()  ->  validate  ->  batched()  ->  bulk_create
                                  \\-> invalid rows streamed straight to the error file

At any moment only ONE batch of rows is in memory, so a 1,000-row file and a
1,000,000-row file use roughly the same peak memory.

Expected columns: emp_code,name,email,department,is_manager,date_joined
"""

import csv
import logging
from dataclasses import dataclass
from datetime import date
from itertools import islice

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import reset_queries, transaction

from .models import Department, Employee

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = ["emp_code", "name", "email", "department", "is_manager", "date_joined"]
TRUE_VALUES = {"true", "1", "yes", "y"}
FALSE_VALUES = {"false", "0", "no", "n", ""}


@dataclass
class ImportStats:
    total: int = 0
    created: int = 0
    invalid: int = 0


def read_rows(path):
    """Generator: yield (line_number, row_dict) one at a time from the CSV."""
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        missing = set(REQUIRED_COLUMNS) - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"CSV is missing columns: {', '.join(sorted(missing))}")
        for row in reader:
            yield reader.line_num, row


def batched(iterable, size):
    """Generator: yield lists of up to ``size`` items (itertools.batched exists only on 3.12+)."""
    it = iter(iterable)
    while chunk := list(islice(it, size)):
        yield chunk


def validate_row(row):
    """Return (cleaned_dict, None) or (None, error_message)."""
    errors = []
    code = (row.get("emp_code") or "").strip()
    name = (row.get("name") or "").strip()
    email = (row.get("email") or "").strip().lower()
    dept = (row.get("department") or "").strip()
    mgr = (row.get("is_manager") or "").strip().lower()
    joined_raw = (row.get("date_joined") or "").strip()

    if not code:
        errors.append("emp_code is required")
    elif len(code) > 20:
        errors.append("emp_code longer than 20 chars")
    if not name:
        errors.append("name is required")
    try:
        validate_email(email)
    except ValidationError:
        errors.append(f"invalid email '{email}'")
    if not dept:
        errors.append("department is required")
    if mgr not in TRUE_VALUES | FALSE_VALUES:
        errors.append(f"is_manager must be true/false, got '{mgr}'")
    try:
        joined = date.fromisoformat(joined_raw)
    except ValueError:
        joined = None
        errors.append(f"date_joined must be YYYY-MM-DD, got '{joined_raw}'")

    if errors:
        return None, "; ".join(errors)
    return {"emp_code": code, "name": name, "email": email, "department": dept,
            "is_manager": mgr in TRUE_VALUES, "date_joined": joined}, None


def _clean_rows(rows, error_writer, stats):
    """Generator: yield only valid rows; write invalid ones to the error file as we go."""
    for line_no, row in rows:
        stats.total += 1
        cleaned, error = validate_row(row)
        if error:
            stats.invalid += 1
            error_writer.writerow([line_no, *[row.get(c, "") for c in REQUIRED_COLUMNS], error])
        else:
            cleaned["line_no"] = line_no
            yield cleaned


def _save_batch(batch, dept_cache, error_writer, stats):
    # Duplicates: within this batch, and against rows already in the DB (one query per batch).
    codes = {r["emp_code"] for r in batch}
    emails = {r["email"] for r in batch}
    existing_codes = set(Employee.objects.filter(emp_code__in=codes).values_list("emp_code", flat=True))
    existing_emails = set(Employee.objects.filter(email__in=emails).values_list("email", flat=True))

    seen_codes, seen_emails, objs = set(), set(), []
    for r in batch:
        dup = None
        if r["emp_code"] in existing_codes or r["emp_code"] in seen_codes:
            dup = f"duplicate emp_code '{r['emp_code']}'"
        elif r["email"] in existing_emails or r["email"] in seen_emails:
            dup = f"duplicate email '{r['email']}'"
        if dup:
            stats.invalid += 1
            error_writer.writerow([r["line_no"], *[r[c] for c in REQUIRED_COLUMNS], dup])
            continue
        seen_codes.add(r["emp_code"])
        seen_emails.add(r["email"])

        dept_id = dept_cache.get(r["department"])
        if dept_id is None:  # departments are few, so caching them is cheap
            dept_id = Department.objects.get_or_create(name=r["department"])[0].id
            dept_cache[r["department"]] = dept_id
        objs.append(Employee(emp_code=r["emp_code"], name=r["name"], email=r["email"],
                             department_id=dept_id, is_manager=r["is_manager"],
                             date_joined=r["date_joined"]))

    with transaction.atomic():
        Employee.objects.bulk_create(objs, batch_size=len(objs) or 1)
    stats.created += len(objs)


def import_employees(csv_path, error_path, batch_size=1000):
    """Import employees from ``csv_path``; invalid rows go to ``error_path``."""
    stats = ImportStats()
    dept_cache = {}
    with open(error_path, "w", newline="", encoding="utf-8") as err_fh:
        error_writer = csv.writer(err_fh)
        error_writer.writerow(["line", *REQUIRED_COLUMNS, "error"])
        valid_rows = _clean_rows(read_rows(csv_path), error_writer, stats)
        for batch in batched(valid_rows, batch_size):
            _save_batch(batch, dept_cache, error_writer, stats)
            reset_queries()  # with DEBUG=True Django keeps every SQL string; clear it per batch
    logger.info("Import done: %s", stats)
    return stats
