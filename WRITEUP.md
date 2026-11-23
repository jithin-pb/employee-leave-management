# Write-up

## Data model

- **Department** – unique name.
- **Employee** – `emp_code`, `email` (both unique), FK to Department, self-FK `manager`,
  `is_manager` flag, optional one-to-one to Django `User` for login.
- **LeaveBalance** – one row per (employee, leave_type, year) with `total_days` / `used_days`.
  A DB `CHECK (used_days <= total_days)` makes over-deduction impossible even if app code is wrong.
- **LeaveRequest** – type, dates, `status` (PENDING/APPROVED/REJECTED), reviewer and comment.
  `days` is stored (computed in `save()`) so reports can `SUM()` it in SQL.

## Key decisions

**Transactional approval** (`leaves/services.py`). Inside `transaction.atomic()` the leave and
its balance are locked with `select_for_update()`, the status is checked (must still be
PENDING), the balance is checked, and both rows are saved. Any failure rolls back both — the
test `test_approval_is_atomic_rolls_back_status_if_balance_update_fails` forces the balance
save to crash and asserts the status stays PENDING. The email is queued with
`transaction.on_commit`, so it is never sent for a rolled-back approval.
(SQLite ignores `FOR UPDATE`; on PostgreSQL it prevents double approval races.)

**Avoiding N+1.** The list view uses `select_related("employee__department", "reviewed_by")`;
the export uses `values_list(...).iterator()`; the report aggregates in SQL. The test
`test_list_has_no_n_plus_one` lists 30 rows within a fixed budget of 4 queries.

**Decorators.** `@manager_required` checks `request.user.employee.is_manager` and returns 401/403
otherwise. `@retry(times, delay, exceptions, backoff)` retries only the listed exception
types, sleeps between attempts and re-raises the last error. It wraps the SMTP send.

**Email.** `smtplib` + `MIMEMultipart("alternative")` with an HTML part. Credentials come from
`SMTP_*` environment variables. Sending happens in a `ThreadPoolExecutor` so the API response
is not delayed. In production I would swap the thread pool for Celery/RQ so that queued
emails survive a process restart.

**CSV import** (`leaves/csv_import.py`). A chain of generators:
`read_rows()` → `_clean_rows()` (validates; streams bad rows straight to the error file) →
`batched()` → `_save_batch()` (`bulk_create` per batch). Duplicate checks run one query per
batch rather than loading every existing code into memory, and `reset_queries()` stops
Django's DEBUG query log from growing.

**Streaming export.** `StreamingHttpResponse` over a generator that writes one CSV line at a
time via a pseudo-buffer, so the report is never built in memory.

**Department report.** SQL `GROUP BY` + `SUM(days)` and then a dict comprehension:
`{row["employee__department__name"]: row["total"] for row in rows}`.

## Memory results (tracemalloc)

`DJANGO_DEBUG=0 python manage.py benchmark_import --small 1000 --large 100000`, batch size 1000:

| Rows | Created | Invalid (→ error file) | Peak memory | Time |
|---:|---:|---:|---:|---:|
| 1,000 | 986 | 14 | 1.73 MiB | 0.1 s |
| 100,000 | 98,002 | 1,998 | 1.77 MiB | 17.5 s |

A file 100× larger used about the same peak memory (+0.04 MiB), because only one batch is
held at a time. Peak memory scales with `--batch-size`, not with file size. A pytest
(`test_import_memory_is_flat_for_small_and_large_files`) asserts this on 1k vs 20k rows.
Note that tracemalloc measures Python allocations only, not the SQLite page cache.

## Limitations / next steps

- Leave days are calendar days; excluding weekends/holidays would need a holiday calendar.
- A leave request cannot span two calendar years (balances are per year).
- The CSV import does not set `manager` links; that could be a second pass keyed on `manager_code`.
- Use PostgreSQL in production so row locks are real.
