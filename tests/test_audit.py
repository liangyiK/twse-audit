"""Regression tests using only synthetic data and the standard library."""

import contextlib
import csv
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from twse_audit import __version__
from twse_audit.cli import write_report
from twse_audit.core import audit, iso_date

ROOT = Path(__file__).resolve().parents[1]
START = "2018-12-21"
END = "2018-12-23"
DATA_FIELDS = ("date", "symbol", "open", "high", "low", "close", "volume")


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.daily = self.directory / "daily.csv"
        self.calendar = self.directory / "calendar.csv"
        self.output = self.directory / "report.json"
        self.write_csv(self.daily, DATA_FIELDS, [
            (START, "0050", "30", "33", "29", "32", "1000"),
            ("2018-12-22", "0050", "30", "33", "29", "32", "0"),
        ])
        self.write_csv(self.calendar, ("date", "status", "source"), [
            (START, "open", "synthetic"),
            ("2018-12-22", "open", "synthetic"),
            (END, "closed", "synthetic"),
        ])

    def write_csv(self, path, fields, rows):
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(fields)
            writer.writerows(rows)

    def run_cli(self, *, daily=None, calendar=None, start=START, end=END, output=None):
        command = [
            sys.executable, "-m", "twse_audit",
            "--csv", str(daily or self.daily),
            "--calendar", str(calendar or self.calendar),
            "--start", start, "--end", end,
        ]
        if output is not None:
            command.extend(["--output", str(output)])
        environment = os.environ.copy()
        # Exercise the source package from an unrelated working directory.
        environment["PYTHONPATH"] = str(ROOT / "src")
        return subprocess.run(command, cwd=self.directory, env=environment, capture_output=True)

    def test_example_bytes_file_and_stdout(self):
        expected = (ROOT / "examples/expected-report.json").read_bytes()
        arguments = dict(daily=ROOT / "examples/daily.csv",
                         calendar=ROOT / "examples/calendar.csv")
        file_run = self.run_cli(**arguments, output=self.output)
        self.assertEqual(file_run.returncode, 1, file_run.stderr)
        self.assertEqual(file_run.stdout, b"")
        self.assertEqual(file_run.stderr, b"")
        self.assertEqual(self.output.read_bytes(), expected)
        stdout_run = self.run_cli(**arguments)
        self.assertEqual(stdout_run.returncode, 1, stdout_run.stderr)
        self.assertEqual(stdout_run.stdout, expected)

    def test_valid_leading_zero_saturday_and_output_equality(self):
        stdout_run = self.run_cli()
        self.assertEqual(stdout_run.returncode, 0, stdout_run.stderr)
        report = json.loads(stdout_run.stdout)
        self.assertEqual(report["calendar_days"], {"closed": 1, "open": 2})
        self.assertEqual(report["input_rows_in_range"], 2)
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["backfill"], [])
        file_run = self.run_cli(output=self.output)
        self.assertEqual(file_run.returncode, 0, file_run.stderr)
        self.assertEqual(self.output.read_bytes(), stdout_run.stdout)

    def test_unknown_missing_and_explicit_are_not_backfill(self):
        self.write_csv(self.calendar, ("date", "status", "source"), [
            (START, "open", "synthetic"),
            ("2018-12-22", "unknown", "synthetic"),
        ])
        run = self.run_cli()
        self.assertEqual(run.returncode, 1, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(report["calendar_days"], {"open": 1, "unknown": 2})
        self.assertEqual(report["issue_counts"], {"calendar_unknown": 2})
        self.assertEqual(report["backfill"], [])
        self.assertEqual([(item["date"], item["source"], item["rows"])
                          for item in report["issues"]],
                         [("2018-12-22", "synthetic", 1), (END, None, 0)])

    def test_ohlc_and_nan_volume_invalid_only_days_need_backfill(self):
        self.write_csv(self.daily, DATA_FIELDS, [
            (START, "0050", "30", "31", "29", "32", "1000"),
            ("2018-12-22", "0050", "30", "33", "29", "32", "NaN"),
        ])
        run = self.run_cli()
        self.assertEqual(run.returncode, 1, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(report["issue_counts"], {"invalid_row": 2, "missing_daily_data": 2})
        self.assertEqual([item["detail"] for item in report["issues"][:2]],
                         ["最低價與最高價未涵蓋開盤價、收盤價", "成交股數須為非負整數"])
        self.assertEqual(report["issues"][0]["symbol"], "0050")
        self.assertEqual([item["date"] for item in report["backfill"]],
                         [START, "2018-12-22"])
        self.assertTrue(all(item["reason"] == "開市但沒有可用日線列"
                            for item in report["backfill"]))

    def assert_error_preserves_files(self, **arguments):
        self.output.write_bytes(b"existing report\n")
        before = {path: path.read_bytes()
                  for path in (self.daily, self.calendar, self.output)}
        run = self.run_cli(**{"output": self.output, **arguments})
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertEqual(run.stdout, b"")
        # The message is localized and its bytes follow the console encoding
        # (cp950 on Traditional Chinese Windows), so check it is a handled error.
        self.assertTrue(run.stderr.strip())
        self.assertNotIn(b"Traceback", run.stderr)
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)
        self.assertEqual(list(self.directory.glob(".twse_audit_*")), [])

    def test_missing_daily_column_preserves_report_and_inputs(self):
        self.write_csv(self.daily, ("date", "symbol"), [(START, "0050")])
        self.assert_error_preserves_files()

    def test_missing_calendar_column_preserves_report_and_inputs(self):
        self.write_csv(self.calendar, ("date", "status"), [(START, "open")])
        self.assert_error_preserves_files()

    def test_reversed_range_preserves_report_and_inputs(self):
        self.assert_error_preserves_files(start=END, end=START)

    def test_output_cannot_alias_either_input(self):
        for path in (self.daily, self.calendar,
                     self.directory / "subdir" / ".." / "daily.csv"):
            with self.subTest(output=path):
                self.assert_error_preserves_files(output=path)

    def test_repeat_runs_identical(self):
        first = self.run_cli(output=self.output)
        first_bytes = self.output.read_bytes()
        second = self.run_cli(output=self.output)
        self.assertEqual((first.returncode, second.returncode), (0, 0))
        self.assertEqual(self.output.read_bytes(), first_bytes)

    def test_core_returns_dict_without_printing_or_writing(self):
        before = {path: path.read_bytes() for path in self.directory.iterdir()}
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            with contextlib.redirect_stderr(io.StringIO()) as stderr:
                report = audit(self.daily, self.calendar, iso_date(START), iso_date(END))
        self.assertIsInstance(report, dict)
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual({path: path.read_bytes() for path in self.directory.iterdir()}, before)
        self.assertEqual(__version__, "0.2.0")

    def test_failed_replace_preserves_existing_report_and_cleans_temporary(self):
        self.output.write_bytes(b"existing report\n")
        with patch("twse_audit.cli.Path.replace", side_effect=OSError("synthetic failure")):
            with self.assertRaises(OSError):
                write_report(self.output, "replacement\n")
        self.assertEqual(self.output.read_bytes(), b"existing report\n")
        self.assertEqual(list(self.directory.glob(".twse_audit_*")), [])

    def test_settlement_only_with_data_is_unexpected(self):
        self.write_csv(self.calendar, ("date", "status", "source"), [
            (START, "settlement_only", "synthetic"),
            ("2018-12-22", "open", "synthetic"),
            (END, "closed", "synthetic"),
        ])
        run = self.run_cli()
        self.assertEqual(run.returncode, 1, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(report["issue_counts"], {"unexpected_daily_data": 1})
        self.assertEqual(report["issues"][0]["calendar_status"], "settlement_only")
        self.assertEqual(report["backfill"], [])


if __name__ == "__main__":
    unittest.main()
