# Employee Leave Management API

Django 5.1 + Django REST Framework service where employees apply for leave and
managers approve or reject it. Includes a memory-flat CSV importer, a streaming
CSV report, background HTML emails with retry, and a per-department report.

## 1. Setup

```bash
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt      # all versions pinned
python manage.py migrate
python manage.py seed_demo           # manager: meera, employees: arun, divya (password pass1234)
python manage.py runserver
```

Optional email config — copy `.env.example`, fill in SMTP values, and export them.
If `SMTP_HOST` is empty, emails are skipped (and logged).

## 2. Run the tests

```bash
pytest            # 19 tests
pytest -v         # see each test name
```

## 3. API

Auth: HTTP Basic (or session). All endpoints require login.

| Method | URL | Who | What |
|---|---|---|---|
| POST | `/api/leaves/` | any employee | Apply for leave |
| GET | `/api/leaves/` | any employee | List (own; managers also see direct reports) |
| POST | `/api/leaves/<id>/approve/` | managers | Approve + deduct balance (one transaction) |
| POST | `/api/leaves/<id>/reject/` | managers | Reject |
| GET | `/api/reports/leaves.csv` | managers | Streaming CSV export (accepts the same filters) |
| GET | `/api/reports/approved-days-by-department/` | managers | `{"HR": 12, "Sales": 8}` |

List filters: `status`, `leave_type`, `department`, `employee` (emp_code),
`start_from`, `start_to`. Pagination: `page`, `page_size` (default 20, max 100).

```bash
# employee applies
curl -u arun:pass1234 -H 'Content-Type: application/json' \
  -d '{"leave_type":"CASUAL","start_date":"2026-12-01","end_date":"2026-12-03","reason":"Trip"}' \
  http://127.0.0.1:8000/api/leaves/

# manager approves (an employee gets 403)
curl -u meera:pass1234 -X POST -H 'Content-Type: application/json' \
  -d '{"comment":"Enjoy"}' http://127.0.0.1:8000/api/leaves/1/approve/

curl -u meera:pass1234 "http://127.0.0.1:8000/api/leaves/?status=APPROVED&department=HR&page_size=10"
curl -u meera:pass1234 http://127.0.0.1:8000/api/reports/approved-days-by-department/
curl -u meera:pass1234 -o report.csv http://127.0.0.1:8000/api/reports/leaves.csv
```

## 4. CSV import

Columns: `emp_code,name,email,department,is_manager,date_joined` (see `samples/employees_sample.csv`).

```bash
python manage.py generate_employees_csv employees.csv --rows 100000
python manage.py import_employees employees.csv --errors import_errors.csv --batch-size 1000
```

## 5. Memory benchmark (tracemalloc)

```bash
DJANGO_DEBUG=0 python manage.py benchmark_import --small 1000 --large 100000
```

See [WRITEUP.md](WRITEUP.md) for results and design notes.

## Project layout

```
config/                 settings (env-driven), root urls
leaves/
  models.py             Department, Employee, LeaveBalance, LeaveRequest
  decorators.py         @manager_required, @retry(times, delay)
  services.py           approve/reject in one transaction
  views.py              API views, streaming export, department report
  serializers.py        validation (dates, overlap, balance)
  filters.py            django-filter FilterSet
  csv_import.py         generator pipeline + batched bulk_create + error file
  emails.py             smtplib HTML email, background thread pool, retry
  management/commands/  import_employees, generate_employees_csv, benchmark_import, seed_demo
tests/                  pytest suite
```
