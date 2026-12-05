# Changelog

All notable changes to this project will be documented in this file.
The format is based on Keep a Changelog, and this project follows Semantic Versioning.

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
