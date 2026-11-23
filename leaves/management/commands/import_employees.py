from django.core.management.base import BaseCommand

from leaves.csv_import import import_employees


class Command(BaseCommand):
    help = "Import employees from a CSV file in batches; invalid rows go to an error CSV."

    def add_arguments(self, parser):
        parser.add_argument("csv_path")
        parser.add_argument("--errors", default="import_errors.csv", help="where to write invalid rows")
        parser.add_argument("--batch-size", type=int, default=1000)

    def handle(self, *args, **opts):
        stats = import_employees(opts["csv_path"], opts["errors"], opts["batch_size"])
        self.stdout.write(self.style.SUCCESS(
            f"Rows read: {stats.total} | created: {stats.created} | invalid: {stats.invalid} "
            f"(see {opts['errors']})"))
