"""Audit a TWSE daily OHLCV CSV against a supplied market calendar."""

import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from contextlib import suppress
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile

PRICE_FIELDS = ("open", "high", "low", "close")
DATA_FIELDS = ("date", "symbol", *PRICE_FIELDS, "volume")
CALENDAR_FIELDS = ("date", "status", "source")
CALENDAR_STATUSES = {"open", "closed", "settlement_only", "unknown"}


def iso_date(value):
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"日期必須是 YYYY-MM-DD，收到 {value!r}") from exc
    if value != parsed.isoformat():
        raise ValueError(f"日期必須是 YYYY-MM-DD，收到 {value!r}")
    return parsed


def read_csv(path, required):
    content = path.read_bytes()
    rows = csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
    fields = rows.fieldnames or []
    if len(fields) != len(set(fields)):
        raise ValueError(f"{path}: CSV 欄名重複")
    missing = [name for name in required if name not in fields]
    if missing:
        raise ValueError(f"{path}: CSV 缺少欄位 {', '.join(missing)}")
    return hashlib.sha256(content).hexdigest(), rows


def read_calendar(path):
    digest, rows = read_csv(path, CALENDAR_FIELDS)
    calendar = {}
    for row in rows:
        if None in row or any(row[field] is None for field in CALENDAR_FIELDS):
            raise ValueError(f"{path}:{rows.line_num}: 欄位數與標頭不符")
        day = iso_date(row["date"].strip())
        status, source = row["status"].strip(), row["source"].strip()
        if day in calendar or status not in CALENDAR_STATUSES or not source:
            raise ValueError(f"{path}:{rows.line_num}: 日期重複、狀態不合法或來源未填")
        calendar[day] = (status, source)
    return digest, calendar


def validate_values(row):
    try:
        opening, high, low, close = (Decimal(row[field].strip()) for field in PRICE_FIELDS)
        volume = Decimal(row["volume"].strip())
    except InvalidOperation:
        return "價格或成交股數空白或格式錯誤"
    if any(not value.is_finite() or value <= 0 for value in (opening, high, low, close)):
        return "OHLC 必須是有限正數"
    if low > min(opening, close) or high < max(opening, close):
        return "最低價與最高價未涵蓋開盤價、收盤價"
    if not volume.is_finite() or volume < 0 or volume != volume.to_integral_value():
        return "成交股數須為非負整數"
    return None


def audit(data_path, calendar_path, start, end):
    if start > end:
        raise ValueError("起日必須早於或等於迄日")
    calendar_hash, calendar = read_calendar(calendar_path)
    data_hash, rows = read_csv(data_path, DATA_FIELDS)
    issues = []
    observed = Counter()
    valid = Counter()
    keys = set()

    for row in rows:
        line = rows.line_num
        if None in row or any(row[field] is None for field in DATA_FIELDS):
            issues.append({"code": "invalid_row", "line": line, "detail": "欄位數與標頭不符"})
            continue
        try:
            day = iso_date(row["date"].strip())
        except ValueError as exc:
            issues.append({"code": "invalid_row", "line": line, "detail": str(exc)})
            continue
        if not start <= day <= end:
            continue
        observed[day] += 1
        symbol = row["symbol"].strip()
        details = {"line": line, "date": day.isoformat(), "symbol": symbol}
        if not symbol:
            issues.append({"code": "invalid_row", **details, "detail": "股票代號空白"})
            continue
        key = (day, symbol)
        if key in keys:
            issues.append({"code": "duplicate_key", **details})
        keys.add(key)
        problem = validate_values(row)
        if problem:
            issues.append({"code": "invalid_row", **details, "detail": problem})
        else:
            valid[day] += 1

    calendar_days = Counter()
    backfill = []
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        status, source = calendar.get(day, ("unknown", None))
        calendar_days[status] += 1
        details = {"date": day.isoformat(), "calendar_status": status, "source": source}
        if status == "unknown":
            issues.append({"code": "calendar_unknown", **details, "rows": observed[day]})
        if status == "open" and not valid[day]:
            issues.append({"code": "missing_daily_data", **details, "rows": observed[day]})
            backfill.append({**details, "reason": "開市但沒有可用日線列"})
        if status in ("closed", "settlement_only") and observed[day]:
            issues.append({"code": "unexpected_daily_data", **details, "rows": observed[day]})

    return {
        "schema_version": 1,
        "dataset": "TWSE daily OHLCV",
        "range": {"start": start.isoformat(), "end": end.isoformat()},
        "input_sha256": {"daily_csv": data_hash, "calendar_csv": calendar_hash},
        "calendar_days": dict(sorted(calendar_days.items())),
        "input_rows_in_range": sum(observed.values()),
        "issue_counts": dict(sorted(Counter(issue["code"] for issue in issues).items())),
        "issues": issues,
        "backfill": backfill,
    }


def write_report(target, payload):
    temporary = None
    try:
        with NamedTemporaryFile(
            dir=target.parent, prefix=".twse_audit_", delete=False, mode="w", encoding="utf-8"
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
            print(payload, end="")
        else:
            write_report(options.output, payload)
    except (OSError, ValueError, csv.Error) as exc:
        print(f"檢查失敗：{exc}", file=sys.stderr)
        return 2
    return int(bool(result["issues"]))


if __name__ == "__main__":
    sys.exit(main())
