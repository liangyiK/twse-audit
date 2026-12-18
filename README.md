# twse-audit

Offline auditing of TWSE daily OHLCV CSV files against a supplied market calendar.
Produces a deterministic JSON issue report and dates needing backfill.
Python 3.10+, standard library only, no runtime dependencies.

[繁體中文](https://github.com/liangyiK/twse-audit/blob/main/README.zh-TW.md) · [Contributing](https://github.com/liangyiK/twse-audit/blob/main/CONTRIBUTING.md) · [Changelog](https://github.com/liangyiK/twse-audit/blob/main/CHANGELOG.md)

## Installation

```sh
python -m pip install twse-audit
```

Or install from a local checkout:

```sh
python -m pip install .
```

The distribution name is `twse-audit`; the Python package is `twse_audit`.

## One-minute example

From the repository root after installation:

```sh
twse-audit --csv examples/daily.csv --calendar examples/calendar.csv --start 2018-12-21 --end 2018-12-23 --output audit.json
```

The equivalent module command is:

```sh
python -m twse_audit --csv examples/daily.csv --calendar examples/calendar.csv --start 2018-12-21 --end 2018-12-23 --output audit.json
```

The synthetic example reports a duplicate symbol/date on December 21, missing
usable daily data on the Saturday open session of December 22, and unexpected
data on the closed December 23 session. Exit code **1 is expected**.
The output matches `examples/expected-report.json` byte for byte.
Omit `--output` to write the same UTF-8/LF JSON to stdout.
The output file is written to a temporary file in the same directory and then
replaced; its parent directory must exist. Output cannot resolve to either
input path. Report contents contain no input paths.

## Input formats

Both files are UTF-8 CSV (an optional UTF-8 BOM is accepted), with a header.
Required column names are case-sensitive; extra columns are allowed.
Use ISO `YYYY-MM-DD` dates. The inclusive range is selected by `--start` and `--end`.

Daily data:

```csv
date,symbol,open,high,low,close,volume
2018-12-21,0050,30,33,29,32,1000
```

Symbols remain strings, including leading zeros. Prices must be finite positive
decimal numbers; low/high must cover open and close. Volume is a nonnegative
integer number of shares. The duplicate key is `(date, symbol)`; this format
assumes one daily row per symbol. Convert thousands separators, ROC dates and
other source formats before auditing.

Calendar:

```csv
date,status,source
2018-12-21,open,synthetic
```

Each date must be unique, and `source` must be nonempty. It records the supplied
evidence reference; the tool does not fetch or verify that reference.

| Status | Meaning and behavior |
| --- | --- |
| `open` | A trading session; no valid daily rows produces an issue and a backfill date. |
| `closed` | No trading; any observed daily rows produce an issue. |
| `settlement_only` | Settlement without trading; any observed daily rows produce an issue. |
| `unknown` | An issue is always reported; never added to backfill. |

A date missing from the calendar becomes `unknown` with a null source.
Weekends, typhoon closures and settlement-only days follow the supplied calendar;
there is no weekday heuristic.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | No issues. |
| 1 | Issues found, including unknown calendar dates. A report is produced. |
| 2 | Input, argument or execution error. No successful report is produced. |

Input validation errors leave an existing report untouched. Successful file
output replaces the report atomically on the destination filesystem.

## Converting official STOCK_DAY downloads

Download the TWSE “Daily Stock Trading” (STOCK_DAY / 個股日成交資訊)
monthly files for each symbol, then convert them locally. With downloads for
December 2018, the complete workflow is:

```sh
twse-audit convert STOCK_DAY_0050_201812.csv STOCK_DAY_00632R_201812.json --output daily.csv
twse-audit calendar --start 2018-12-01 --end 2018-12-31 --output calendar.csv
twse-audit --csv daily.csv --calendar calendar.csv --start 2018-12-01 --end 2018-12-31 --output audit.json
```

Replace filenames and dates with your own downloads. Only the calendar step
accesses the network; conversion and auditing are offline. Use an existing
calendar to keep the entire workflow offline. The module entry point also works:
`python -m twse_audit convert FILE ...`.

`convert` detects JSON or CSV by content, regardless of extension. JSON is UTF-8;
CSV is decoded as UTF-8 (optional BOM), falling back to cp950. Columns are read
by name; older CSV files without 註記 and trailing commas are supported. Parsing
stops at the 說明: footer. The title supplies the symbol and ROC year/month;
row dates must belong to that month. Leading zeros and letter suffixes remain
intact. Prices retain decimal places after removing commas; volume is shares
with commas removed. OHLC consistency is left to the audit.

Official STOCK_DAY share volume includes odd-lot trades, after-hours fixed-price
trades and block trades, rather than only regular-session round lots.
Rows containing a price of `--` are skipped, with symbol and date on stderr.
The audit may then report that day as missing data if it is open and has no
other usable rows; coverage is currently checked per market day.

Multiple inputs are merged and sorted by `(date, symbol)`. Identical converted
rows are deduplicated; differing values for the same key fail with both source
filenames. Quote wildcard patterns, for example
`twse-audit convert "downloads/STOCK_DAY_*.csv" --output daily.csv`, so they also
work in PowerShell. An unmatched pattern is an error.

Omit `--output` for UTF-8/LF CSV on stdout. Exit code 0 means conversion succeeded,
including when no-trade rows were skipped; 2 means an input, argument or write
error. Errors identify the source file and, for row errors, the CSV line or JSON
`data[n]` entry (numbered from 1). Output cannot resolve to an input path.
All inputs are validated before atomic file replacement; errors preserve an
existing output. The output directory must already exist.

## Building a calendar

`twse-audit calendar` reads the exchange's monthly market-trading table
(FMTQIK) and writes a `calendar.csv` that the audit can use directly:

```sh
twse-audit calendar --start 2018-12-01 --end 2018-12-31 --output calendar.csv
```

One row is written per day, weekends included, with columns
`date,status,source,detail`; `source` is the monthly FMTQIK URL. Each month is
requested once, with a 3-second pause between months by default (`--delay`
seconds, not below 0). Rules:

- Listed with a trade count above 0: `open`. Listed with a count of 0: `unknown`.
- Not listed, and the month already has a later reported day or has ended
  (Taipei time): `closed`. Otherwise `unknown` (the table does not cover it yet).
- A failed month (network or HTTP error after retries, bad JSON, `stat` not
  `OK`, mismatched dates, missing fields, unparsable numbers, duplicate or no
  rows) makes every day of that month `unknown`, with the error in `detail`.
- A month that has not started yet (Taipei time) is not requested; its days are
  `unknown`.

The table lists trading days only, so settlement-only days come out as
`closed`; the audit treats both statuses the same way.

Weekdays are never used to infer trading days: Saturday make-up trading days
are `open` when the table lists them. Exit code 0 means no `unknown` day, 1
means at least one, 2 means an argument or I/O error. Use of the data must
follow the exchange's [terms of use](https://www.twse.com.tw/zh/terms/use.html);
this repository ships no real exchange data.

## Report fields

Schema version 1 preserves the following top-level order:

| Field | Contents |
| --- | --- |
| `schema_version` | Integer `1`. |
| `dataset` | `TWSE daily OHLCV`. |
| `range` | Inclusive `start` and `end`. |
| `input_sha256` | SHA-256 of the exact `daily_csv` and `calendar_csv` bytes. |
| `calendar_days` | Day counts by status, sorted by status name. |
| `input_rows_in_range` | Observed rows with a parseable date in the range and required fields present. |
| `issue_counts` | Counts by issue code, sorted by code. |
| `issues` | Ordered issue objects: row issues in input order, followed by calendar issues in date order. |
| `backfill` | Open dates without usable daily rows, with calendar status, source and Chinese reason. |

Issue codes are `invalid_row`, `duplicate_key`, `calendar_unknown`,
`missing_daily_data` and `unexpected_daily_data`. Depending on the issue, fields
include a CSV `line`, `date`, `symbol`, `detail`, `calendar_status`, `source`,
and observed `rows`. Details and backfill reasons retain their Chinese wording.
Identical input bytes and arguments produce identical JSON bytes.

For Python callers, `twse_audit.core.audit(data_path, calendar_path, start, end)`
accepts `pathlib.Path` inputs and `datetime.date` bounds and returns a dictionary.
The core reads and validates inputs without printing or writing a report.

## Limitations

Coverage is checked at the market-day level: one valid row makes an open day
covered. Per-symbol completeness requires a daily listing universe, which is
not implemented. A duplicate is reported but can still count as usable if its
values pass validation. Invalid dates and malformed rows may be reported even
when they cannot be assigned to the requested range. Files are read into memory.
The report lists backfill dates; it does not download or repair data, validate
calendar evidence, update a dashboard or replay announcement timing.

## Roadmap — not implemented

- Other official formats: MI_INDEX all-market downloads and TPEx files.
- Resumable backfill.
- Per-symbol coverage checks using a daily listing universe.

## Development and license

See [CONTRIBUTING.md](https://github.com/liangyiK/twse-audit/blob/main/CONTRIBUTING.md) for offline standard-library tests and CI.
Only synthetic fixtures belong in this repository. Licensed under the
[MIT License](https://github.com/liangyiK/twse-audit/blob/main/LICENSE).
