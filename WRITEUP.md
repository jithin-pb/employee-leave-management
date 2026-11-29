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

**Transactional approval** (`leaves/services.py`) - approving or rejecting happens inside a
single `transaction.atomic()` block. Both the leave row and the balance row are grabbed with
`select_for_update()`, the status gets re-checked (it has to still be PENDING), the balance
gets checked, then both are saved. If anything in there blows up, both changes roll back
together - `test_approval_is_atomic_rolls_back_status_if_balance_update_fails` forces the
balance save to raise and checks the status is still PENDING afterwards. The email send is
queued through `transaction.on_commit` so a rolled-back approval never fires one off.
SQLite doesn't actually honour `FOR UPDATE`, but on Postgres this is what stops two managers
racing to approve the same request.

**N+1.** List view uses `select_related("employee__department", "reviewed_by")`, the export
uses `values_list(...).iterator()`, and the report is aggregated in SQL rather than in
Python. `test_list_has_no_n_plus_one` pins the list endpoint to 4 queries for 30 rows.

**Decorators.** `@manager_required` checks `request.user.employee.is_manager`, 401 if not
logged in, 403 if logged in but not a manager. `@retry(times, delay, exceptions, backoff)`
only retries the exception types you pass in, sleeps between attempts, and re-raises on the
last failure. The SMTP send is wrapped with it.

**Email.** Plain `smtplib` + `MIMEMultipart("alternative")` for the HTML part, credentials
pulled from `SMTP_*` env vars. Sent from a `ThreadPoolExecutor` so the HTTP response doesn't
wait on SMTP. If this were going to production I'd move the queue to Celery/RQ instead so a
restart doesn't drop an in-flight email.

**CSV import** (`leaves/csv_import.py`) is a small generator pipeline:
`read_rows()` → `_clean_rows()` (bad rows go straight to the error file, not kept around) →
`batched()` → `_save_batch()` (one `bulk_create` per batch). Duplicate checks run once per
batch instead of loading every existing emp_code/email into memory up front, and
`reset_queries()` keeps Django's DEBUG query log from eating memory over a big import.

**Streaming export** - a generator writes one CSV row at a time through a dummy
file-like object, and `StreamingHttpResponse` streams that straight to the client, so the
whole report is never held in memory at once.

**Department report** is a SQL `GROUP BY` + `SUM(days)`, then shaped into the requested
format with a dict comprehension: `{row["employee__department__name"]: row["total"] for row in rows}`.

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
