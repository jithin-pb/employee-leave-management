# Generates a synthetic employee CSV with ~2% deliberately bad rows, used by the
# import tests and the benchmark_import / generate_employees_csv commands.

import csv
import random
from datetime import date, timedelta

DEPARTMENTS = ["HR", "Sales", "Engineering", "Finance", "Support", "Marketing"]


def generate_employee_csv(path, rows, invalid_ratio=0.02, seed=42):
    rnd = random.Random(seed)
    start = date(2015, 1, 1)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["emp_code", "name", "email", "department", "is_manager", "date_joined"])
        for i in range(1, rows + 1):  # row by row so this stays memory-flat too
            code = f"E{i:07d}"
            row = [code, f"Employee {i}", f"emp{i}@example.com", rnd.choice(DEPARTMENTS),
                   "true" if i % 25 == 0 else "false",
                   (start + timedelta(days=rnd.randint(0, 3650))).isoformat()]
            if rnd.random() < invalid_ratio:
                bad = rnd.choice(["email", "date", "name", "manager"])
                if bad == "email":
                    row[2] = "not-an-email"
                elif bad == "date":
                    row[5] = "31/02/2020"
                elif bad == "name":
                    row[1] = ""
                else:
                    row[4] = "maybe"
            w.writerow(row)
