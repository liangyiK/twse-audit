"""Command-line interface and atomic report output."""

import argparse
import csv
import json
import sys
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile

from .core import audit, iso_date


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


def main():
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
