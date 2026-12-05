"""Build a twse-audit calendar from the exchange's monthly market-trading table (FMTQIK)."""

import time
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone

from . import __version__
from .sources import FetchError, fetch_json

URL = "https://www.twse.com.tw/exchangeReport/FMTQIK?response=json&date={}01"
USER_AGENT = f"twse-audit/{__version__} (+https://github.com/liangyiK/twse-audit)"
FIELDS = ("date", "status", "source", "detail")


class FormatError(Exception):
    pass


def taipei_today():
    return datetime.now(timezone(timedelta(hours=8))).date()


def roc_date(text):
    try:
        year, month, day = (int(part) for part in str(text).strip().split("/"))
        return date(year + 1911, month, day)
    except ValueError as exc:
        raise FormatError(f"日期格式無法解析：{text!r}") from exc


def parse_month(payload, year, month):
    """Return {date: trade count} for one FMTQIK month, or raise FormatError."""
    if not isinstance(payload, dict):
        raise FormatError("回應不是 JSON 物件")
    if payload.get("stat") != "OK":
        raise FormatError(f"stat 不是 OK：{payload.get('stat')!r}")
    if payload.get("date") != f"{year:04d}{month:02d}01":
        raise FormatError(f"回報日期不符：{payload.get('date')!r}")
    fields, data = payload.get("fields"), payload.get("data")
    if not isinstance(fields, list) or not isinstance(data, list):
        raise FormatError("缺少 fields 或 data")
    if "日期" not in fields or "成交筆數" not in fields:
        raise FormatError("欄位找不到「日期」或「成交筆數」，格式可能已改變")
    if not data:
        raise FormatError("月表沒有任何資料列")
    date_index, count_index = fields.index("日期"), fields.index("成交筆數")
    counts = {}
    for row in data:
        if not isinstance(row, list) or len(row) <= max(date_index, count_index):
            raise FormatError("資料列欄位數不足")
        day = roc_date(row[date_index])
        if (day.year, day.month) != (year, month):
            raise FormatError(f"資料列日期不在該月：{day.isoformat()}")
        if day in counts:
            raise FormatError(f"資料列日期重複：{day.isoformat()}")
        try:
            counts[day] = int(str(row[count_index]).replace(",", "").strip())
        except ValueError as exc:
            raise FormatError(f"成交筆數無法解析：{row[count_index]!r}") from exc
    return counts


def month_rows(year, month, start, end, counts, today, url, error=None):
    last = date(year, month, monthrange(year, month)[1])
    reported = max(counts) if counts else None
    rows = []
    for offset in range((max(start, date(year, month, 1)) - date(year, month, 1)).days,
                        (min(end, last) - date(year, month, 1)).days + 1):
        day = date(year, month, 1) + timedelta(days=offset)
        if error is not None:
            status, detail = "unknown", error
        elif day in counts:
            if counts[day] > 0:
                status, detail = "open", f"成交筆數 {counts[day]}"
            else:
                status, detail = "unknown", "月表成交筆數為 0"
        elif (reported is not None and day <= reported) or last < today:
            status, detail = "closed", "月表無此日"
        else:
            status, detail = "unknown", "月表尚未涵蓋此日"
        rows.append({"date": day.isoformat(), "status": status, "source": url, "detail": detail})
    return rows


def build_calendar(start, end, *, opener=None, sleep=time.sleep, today=None, delay=3.0,
                   log=None):
    """One row per day from start to end; each month is requested once."""
    today = today or taipei_today()
    rows = []
    year, month = start.year, start.month
    requested = False
    while (year, month) <= (end.year, end.month):
        url = URL.format(f"{year:04d}{month:02d}")
        if date(year, month, 1) > today:
            if log:
                log(f"{year:04d}-{month:02d} 尚未開始，未查詢")
            rows.extend(month_rows(year, month, start, end, {}, today, url, "月份尚未開始，未查詢"))
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
            continue
        if requested and delay:
            sleep(delay)
        requested = True
        counts, error = None, None
        try:
            counts = parse_month(
                fetch_json(url, user_agent=USER_AGENT, opener=opener, sleep=sleep),
                year, month)
        except FetchError as exc:
            error = f"{exc.code} {exc.reason}：{exc}"
        except FormatError as exc:
            error = f"format_changed：{exc}"
        if log:
            log(f"{year:04d}-{month:02d} {'失敗' if error else '完成'}")
        rows.extend(month_rows(year, month, start, end, counts or {}, today, url, error))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return rows
