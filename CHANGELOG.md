# Changelog

All notable changes to this project will be documented in this file.
The format is based on Keep a Changelog, and this project follows Semantic Versioning.

## [Unreleased]

## [0.3.0] - 2026-12-19

### Added

- Offline `twse-audit convert FILE [FILE ...] [--output daily.csv]` for official
  STOCK_DAY CSV (UTF-8/cp950) and JSON downloads, preserving symbol strings and
  price decimal places, with ROC dates converted to ISO dates.
- Named-column parsing, sorted merging, identical-row deduplication, conflict
  diagnostics, no-trade warnings, and Windows wildcard expansion.
- Input protection and atomic output, synthetic conversion tests including
  direct audit integration, and bilingual convert → calendar → audit examples.

## [0.2.0] - 2026-12-06

### Added

- `twse-audit calendar` builds a `calendar.csv` from the exchange's monthly
  market-trading table (FMTQIK), one row per day, without weekday inference.
- `twse_audit.sources` (JSON fetch with retry, backoff and error classification)
  and `twse_audit.official_calendar`.
- Offline tests for both, including an end-to-end audit run.

### Changed

- README installation now uses `python -m pip install twse-audit`, and both
  READMEs document the calendar command.
- Package description now mentions building the calendar.
- CI and release workflows use the Node 24 releases of the checkout,
  setup-python, upload-artifact and download-artifact actions.

## [0.1.0] - 2026-12-05

### Added

- Installable, dependency-free Python 3.10+ package with a src layout.
- `twse-audit` console command and `python -m twse_audit` entry point.
- Standard-library regression tests and CI for Ubuntu/Windows on Python 3.10–3.13.
- English and Traditional Chinese documentation, contribution guide, MIT license
  and issue templates.

### Changed

- Split the original v0.1 single-file tool into a read-only audit core and CLI.
- Made UTF-8/LF report serialization explicit on Windows as well as Unix so that
  file and stdout bytes match the existing golden report.

### Preserved

- Audit rules, JSON schema, field order, Chinese details and backfill reasons.
- CLI option names, exit codes, input protection and atomic report replacement.
- Original example file bytes and their SHA-256 digests.
