"""Offline conversion of official STOCK_DAY downloads."""

import csv
import glob
import io
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .official_calendar import FormatError, roc_date

FIELDS = ('date', 'symbol', 'open', 'high', 'low', 'close', 'volume')
SOURCE_FIELDS = ('日期', '開盤價', '最高價', '最低價', '收盤價', '成交股數')
TITLE = re.compile(r'\s*([0-9]{2,3})年\s*([0-9]{1,2})月\s+([0-9A-Za-z]+)\s+.+?\s+各日成交資訊\s*')


def expand_inputs(arguments):
    """Expand wildcard arguments only when no literal path exists."""
    paths = []
    for argument in arguments:
        path = Path(argument)
        if not path.exists() and any(char in argument for char in '*?'):
            matches = sorted(glob.glob(argument))
            if not matches:
                raise ValueError(f'{argument}: 沒有符合的檔案')
            paths.extend(Path(match) for match in matches)
        else:
            paths.append(path)
    return paths


def read_source(path):
    """Return title, fields, and (location, row) pairs."""
    reader = None
    try:
        content = path.read_bytes()
        try:
            text = content.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = content.decode('cp950')
        if text.lstrip().startswith(('{', '[')):
            payload = json.loads(text)
            if not isinstance(payload, dict):
                raise ValueError('JSON 必須是物件')
            if payload.get('stat') != 'OK':
                raise ValueError(f"stat 不是 OK：{payload.get('stat')!r}")
            fields, data = payload.get('fields'), payload.get('data')
            if not isinstance(data, list):
                raise ValueError('缺少 data 陣列')
            return payload.get('title'), fields, [
                (f'data[{index}]', row) for index, row in enumerate(data, 1)]
        reader = csv.reader(io.StringIO(text, newline=''), strict=True)
        title_row = next(reader, [])
        fields = next(reader, [])
        rows = []
        for row in reader:
            if row and row[0].strip().startswith('說明:'):
                break
            if not row or not any(cell.strip() for cell in row):
                continue
            rows.append((str(reader.line_num), row))
        title = title_row[0] if title_row and not any(cell.strip() for cell in title_row[1:]) else None
        return title, fields, rows
    except (OSError, ValueError, csv.Error) as exc:
        location = f':{reader.line_num}' if reader is not None else ''
        raise ValueError(f'{path}{location}: {exc}') from exc


def parse_source(path):
    """Validate numbers while preserving decimal text and no-trade markers."""
    title, fields, rows = read_source(path)
    match = TITLE.fullmatch(title) if isinstance(title, str) else None
    if not match:
        raise ValueError(f'{path}: 標題無法解析：{title!r}')
    year, month, symbol = match.groups()
    try:
        first = roc_date(f'{year}/{month}/01')
    except FormatError as exc:
        raise ValueError(f'{path}: 標題年月無法解析：{title!r}') from exc
    if not isinstance(fields, list) or not all(isinstance(field, str) for field in fields):
        raise ValueError(f'{path}: 缺少 fields 欄名陣列')
    missing = [field for field in SOURCE_FIELDS if field not in fields]
    if missing:
        raise ValueError(f'{path}: 缺少欄位 {", ".join(missing)}')
    if any(fields.count(field) != 1 for field in SOURCE_FIELDS):
        raise ValueError(f'{path}: 必要欄名重複')
    indices = [fields.index(field) for field in SOURCE_FIELDS]
    parsed = []
    for location, row in rows:
        try:
            if not isinstance(row, list) or len(row) <= max(indices):
                raise ValueError('資料列欄位數不足')
            values = [row[index] for index in indices]
            if not all(isinstance(value, str) for value in values):
                raise ValueError('資料列必須是字串')
            day = roc_date(values[0].strip())
            if (day.year, day.month) != (first.year, first.month):
                raise ValueError(f'資料列日期與標題年月不符：{day}')
            prices = [value.strip().replace(',', '') for value in values[1:5]]
            volume = values[5].strip().replace(',', '')
            for field, value in zip(SOURCE_FIELDS[1:5], prices):
                if value == '--':
                    continue
                try:
                    number = Decimal(value)
                except InvalidOperation as exc:
                    raise ValueError(f'{field}數字無法解析：{value!r}') from exc
                if not number.is_finite():
                    raise ValueError(f'{field}數字無法解析：{value!r}')
            if not re.fullmatch(r'[+-]?[0-9]+', volume):
                raise ValueError(f'成交股數無法解析：{volume!r}')
            parsed.append((location, (day.isoformat(), symbol, *prices, volume)))
        except (ValueError, FormatError) as exc:
            raise ValueError(f'{path}:{location}: {exc}') from exc
    return parsed


def convert_files(paths, *, log=None):
    """Merge and sort; reject conflicts before emitting no-trade warnings."""
    merged = {}
    for path in paths:
        for location, row in parse_source(path):
            key = row[:2]
            origin = f'{path}:{location}'
            if key in merged and merged[key][0] != row:
                raise ValueError(f'{origin}: {key} 內容衝突；另一筆來自 {merged[key][1]}')
            merged.setdefault(key, (row, origin))
    result = []
    for key in sorted(merged):
        row, origin = merged[key]
        if '--' in row[2:6]:
            if log:
                log(f'{origin}: 略過無成交列 {row[1]} {row[0]}（價格為 --）')
        else:
            result.append(row)
    return result
