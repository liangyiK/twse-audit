"""Command-line interface and atomic report output."""

import argparse
import csv
import io
import json
import sys
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile

from .core import audit, iso_date
from .official_calendar import FIELDS, build_calendar
from .stock_day import FIELDS as DAILY_FIELDS, convert_files, expand_inputs


def write_report(target, payload):
    temporary = None
    try:
        with NamedTemporaryFile(
            dir=target.parent, prefix=".twse_audit_", delete=False,
            mode="w", encoding="utf-8", newline="\n"
        ) as handle:
            temporary = Path(handle.name)
            handle.write(payload)
        temporary.replace(target)
    finally:
        if temporary is not None:
            with suppress(FileNotFoundError):
                temporary.unlink()


def calendar_main(argv, **options):
    parser = argparse.ArgumentParser(
        prog="twse-audit calendar", description="讀證交所 FMTQIK 月表，產生 twse-audit 用的 calendar.csv")
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--delay", type=float, default=3.0, help="月與月之間的間隔秒數（預設 3）")
    arguments = parser.parse_args(argv)
    try:
        start, end = iso_date(arguments.start), iso_date(arguments.end)
        if start > end:
            raise ValueError("起日不能晚於迄日")
        if not arguments.delay >= 0:
            raise ValueError("--delay 不能小於 0")
        rows = build_calendar(
            start, end, delay=arguments.delay,
            log=lambda message: print(message, file=sys.stderr), **options)
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        if arguments.output is None:
            sys.stdout.reconfigure(encoding="utf-8", newline="\n")
            print(buffer.getvalue(), end="")
        else:
            write_report(arguments.output, buffer.getvalue())
    except (OSError, ValueError, csv.Error) as exc:
        print(f"建立日曆失敗：{exc}", file=sys.stderr)
        return 2
    return int(any(row["status"] == "unknown" for row in rows))


def convert_main(argv):
    parser = argparse.ArgumentParser(
        prog="twse-audit convert", description="離線轉換證交所 STOCK_DAY 官方下載檔為 daily.csv")
    parser.add_argument("files", nargs="+")
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args(argv)
    try:
        paths = expand_inputs(arguments.files)
        if arguments.output is not None:
            if arguments.output.resolve() in {path.resolve() for path in paths}:
                raise ValueError("輸出檔不能是輸入檔")
        rows = convert_files(paths, log=lambda message: print(message, file=sys.stderr))
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(DAILY_FIELDS)
        writer.writerows(rows)
        if arguments.output is None:
            sys.stdout.reconfigure(encoding="utf-8", newline="\n")
            print(buffer.getvalue(), end="")
        else:
            write_report(arguments.output, buffer.getvalue())
    except (OSError, ValueError, csv.Error) as exc:
        print(f"轉換失敗：{exc}", file=sys.stderr)
        return 2
    return 0


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "convert":
        return convert_main(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "calendar":
        return calendar_main(sys.argv[2:])
    parser = argparse.ArgumentParser(description="以交易日曆檢查 TWSE 日線 CSV 並列出回補日期")
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--calendar", type=Path, required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--output", type=Path)
    options = parser.parse_args()
    try:
        if options.output is not None:
            output = options.output.resolve()
            if output in {options.csv.resolve(), options.calendar.resolve()}:
                raise ValueError("輸出檔不能是輸入檔")
        result = audit(options.csv, options.calendar, iso_date(options.start), iso_date(options.end))
        payload = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if options.output is None:
            sys.stdout.reconfigure(encoding="utf-8", newline="\n")
            print(payload, end="")
        else:
            write_report(options.output, payload)
    except (OSError, ValueError, csv.Error) as exc:
        print(f"檢查失敗：{exc}", file=sys.stderr)
        return 2
    return int(bool(result["issues"]))
