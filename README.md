# twse-audit

Offline auditing of TWSE daily OHLCV CSV files against a supplied market calendar.
Produces a deterministic JSON issue report and dates needing backfill.
Python 3.10+, standard library only, no runtime dependencies.

[繁體中文](https://github.com/liangyiK/twse-audit/blob/main/README.zh-TW.md) · [Contributing](https://github.com/liangyiK/twse-audit/blob/main/CONTRIBUTING.md) · [Changelog](https://github.com/liangyiK/twse-audit/blob/main/CHANGELOG.md)

## Installation

Install from a local checkout:

```sh
python -m pip install .
```

The distribution name is `twse-audit`; the Python package is `twse_audit`.
After a release is published to PyPI, installation will be
`python -m pip install twse-audit`. This repository does not establish that a
PyPI release already exists.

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

- Official source format conversion.
- Resumable backfill.
- Per-symbol coverage checks using a daily listing universe.

## Development and license

See [CONTRIBUTING.md](https://github.com/liangyiK/twse-audit/blob/main/CONTRIBUTING.md) for offline standard-library tests and CI.
Only synthetic fixtures belong in this repository. Licensed under the
[MIT License](https://github.com/liangyiK/twse-audit/blob/main/LICENSE).
