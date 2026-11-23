from django.core.management.base import BaseCommand

from leaves.sample_data import generate_employee_csv


class Command(BaseCommand):
    help = "Generate a synthetic employees CSV (about 2% invalid rows)."

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--rows", type=int, default=100_000)

    def handle(self, *args, **opts):
        generate_employee_csv(opts["path"], opts["rows"])
        self.stdout.write(self.style.SUCCESS(f"Wrote {opts['rows']} rows to {opts['path']}"))
