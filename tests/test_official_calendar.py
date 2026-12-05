"""Offline tests for the FMTQIK calendar builder; all numbers are synthetic."""

import contextlib
import csv
import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from twse_audit.cli import calendar_main
from twse_audit.core import audit
from twse_audit.official_calendar import build_calendar

FIELDS = ["日期", "成交股數", "成交金額", "成交筆數", "發行量加權股價指數", "漲跌點數"]


def payload(requested, days, **override):
    body = {
        "stat": "OK", "date": requested, "fields": FIELDS,
        "data": [[d, "1", "2", c, "3", "4"] for d, c in days],
    }
    body.update(override)
    return json.dumps(body).encode()


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body


def fake_opener(pages):
    """pages maps YYYYMM to bytes, an exception, or a list of those (one per call)."""
    calls = []

    def opener(request, timeout):
        key = request.full_url.rsplit("date=", 1)[1][:6]
        calls.append(key)
        step = pages[key]
        if isinstance(step, list):
            step = step[min(calls.count(key), len(step)) - 1]
        if isinstance(step, BaseException):
            raise step
        return FakeResponse(step)

    opener.calls = calls
    return opener


DEC = payload("20181201", [("107/12/21", "1,200"), ("107/12/22", "900"), ("107/12/24", "1,100")])
TODAY = date(2026, 1, 1)


def build(pages, start, end, **kwargs):
    kwargs.setdefault("today", TODAY)
    kwargs.setdefault("sleep", lambda seconds: None)
    return build_calendar(date.fromisoformat(start), date.fromisoformat(end),
                          opener=fake_opener(pages), **kwargs)


class CalendarTests(unittest.TestCase):
    def test_normal_month_with_saturday_trading_day(self):
        rows = build({"201812": DEC}, "2018-12-21", "2018-12-25")
        by_day = {row["date"]: row for row in rows}
        self.assertEqual(len(rows), 5)
        self.assertEqual(by_day["2018-12-22"]["status"], "open")
        self.assertEqual(by_day["2018-12-21"]["detail"], "成交筆數 1200")
        self.assertEqual(by_day["2018-12-23"]["status"], "closed")
        self.assertEqual(by_day["2018-12-25"]["status"], "closed")
        self.assertTrue(by_day["2018-12-22"]["source"].endswith("FMTQIK?response=json&date=20181201"))

    def test_zero_count_is_unknown(self):
        rows = build({"201812": payload("20181201", [("107/12/21", "0")])}, "2018-12-21", "2018-12-21")
        self.assertEqual(rows[0]["status"], "unknown")

    def failed(self, body, start="2018-12-21", end="2018-12-22"):
        rows = build({"201812": body}, start, end)
        self.assertEqual({row["status"] for row in rows}, {"unknown"})
        return rows[0]["detail"]

    def test_failures_make_whole_month_unknown(self):
        self.failed(payload("20181201", [], stat="很抱歉，沒有符合條件的資料!"))
        self.failed(payload("20181101", [("107/12/21", "5")]))
        self.failed(payload("20181201", [("107/11/30", "5")]))
        self.assertIn("成交筆數", self.failed(payload("20181201", [], fields=["日期"])))
        self.failed(payload("20181201", [("107/12/21", "abc")]))
        self.assertIn("重複", self.failed(payload("20181201", [("107/12/21", "5"), ("107/12/21", "6")])))
        self.assertIn("沒有任何資料列", self.failed(payload("20181201", [])))
        self.failed(b"not json")
        self.assertIn("network_timeout", self.failed(TimeoutError()))

    def test_partial_current_month(self):
        pages = {"202612": payload("20261201", [("115/12/01", "10"), ("115/12/02", "11")])}
        rows = build(pages, "2026-12-01", "2026-12-04", today=date(2026, 12, 3))
        self.assertEqual([row["status"] for row in rows], ["open", "open", "unknown", "unknown"])
        self.assertEqual(rows[3]["detail"], "月表尚未涵蓋此日")

    def test_gap_before_last_reported_day_is_closed(self):
        pages = {"202612": payload("20261201", [("115/12/01", "10"), ("115/12/04", "11")])}
        rows = build(pages, "2026-12-01", "2026-12-05", today=date(2026, 12, 5))
        self.assertEqual([row["status"] for row in rows],
                         ["open", "closed", "closed", "open", "unknown"])

    def test_retry_then_success_requests_month_again(self):
        opener = fake_opener({"201812": [TimeoutError(), DEC]})
        rows = build_calendar(date(2018, 12, 21), date(2018, 12, 21), opener=opener,
                              sleep=lambda s: None, today=TODAY)
        self.assertEqual(rows[0]["status"], "open")
        self.assertEqual(opener.calls, ["201812", "201812"])

    def test_one_sleep_between_two_months(self):
        sleeps = []
        pages = {"201812": DEC, "201901": payload("20190101", [("108/01/02", "7")])}
        rows = build(pages, "2018-12-31", "2019-01-02", sleep=sleeps.append, delay=2.5)
        self.assertEqual(sleeps, [2.5])
        self.assertEqual([row["status"] for row in rows], ["closed", "closed", "open"])

    def test_future_month_is_not_requested(self):
        sleeps = []
        pages = {"202612": payload("20261201", [("115/12/01", "10")])}
        opener = fake_opener(pages)
        rows = build_calendar(date(2026, 12, 1), date(2027, 1, 2), opener=opener,
                              sleep=sleeps.append, today=date(2026, 12, 1))
        self.assertEqual(opener.calls, ["202612"])
        self.assertEqual(sleeps, [])
        self.assertEqual(rows[0]["status"], "open")
        self.assertEqual({row["status"] for row in rows[31:]}, {"unknown"})
        self.assertEqual(rows[-1]["detail"], "月份尚未開始，未查詢")


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)

    def run_cli(self, argv, pages=None):
        out, err = io.TextIOWrapper(io.BytesIO(), encoding="utf-8"), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = calendar_main(argv, opener=fake_opener(pages or {"201812": DEC}),
                                 sleep=lambda s: None, today=TODAY)
        out.flush()
        return code, out.buffer.getvalue().decode("utf-8"), err.getvalue()

    def test_exit_zero_writes_file(self):
        target = self.directory / "calendar.csv"
        code, _, _ = self.run_cli(
            ["--start", "2018-12-21", "--end", "2018-12-23", "--output", str(target)])
        self.assertEqual(code, 0)
        data = target.read_bytes()
        self.assertTrue(data.startswith(b"date,status,source,detail\n"))
        self.assertNotIn(b"\r", data)

    def test_exit_one_when_unknown(self):
        code, _, _ = self.run_cli(["--start", "2018-12-21", "--end", "2018-12-23"],
                                  {"201812": b"not json"})
        self.assertEqual(code, 1)

    def test_exit_two_on_bad_arguments(self):
        for argv in (["--start", "2018-12-23", "--end", "2018-12-21"],
                     ["--start", "2018-12-21", "--end", "2018-12-22", "--delay", "-1"],
                     ["--start", "2018/12/21", "--end", "2018-12-22"]):
            self.assertEqual(self.run_cli(argv)[0], 2, argv)
        blocked = self.directory / "missing" / "calendar.csv"
        code, _, _ = self.run_cli(
            ["--start", "2018-12-21", "--end", "2018-12-22", "--output", str(blocked)])
        self.assertEqual(code, 2)

    def test_generated_calendar_drives_audit(self):
        calendar = self.directory / "calendar.csv"
        self.assertEqual(self.run_cli(
            ["--start", "2018-12-21", "--end", "2018-12-23", "--output", str(calendar)])[0], 0)
        daily = self.directory / "daily.csv"
        with daily.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(("date", "symbol", "open", "high", "low", "close", "volume"))
            writer.writerow(("2018-12-21", "0050", "30", "33", "29", "32", "1000"))
        result = audit(daily, calendar, date(2018, 12, 21), date(2018, 12, 23))
        issues = result["issues"]
        self.assertEqual([(i["date"], i["code"]) for i in issues],
                         [("2018-12-22", "missing_daily_data")])


if __name__ == "__main__":
    unittest.main()
