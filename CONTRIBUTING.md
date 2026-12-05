# Contributing

Use Python 3.10 or newer. Runtime code must use only the Python standard library.

## Development environment

Create and activate a virtual environment:

```sh
python -m venv .venv
# Linux/macOS
. .venv/bin/activate
# Windows PowerShell (use this instead of the preceding activation command)
.venv\Scripts\Activate.ps1
python -m pip install -e .
```

For optional pytest-based development, install `pytest` separately.
CI installs the editable package and pytest, then runs the same unittest cases.

## Offline tests without installation

POSIX shell:

```sh
PYTHONPATH=src python -X utf8 -m unittest discover -s tests -v
PYTHONPATH=src python -X utf8 tests/check_golden.py
```

Windows PowerShell:

```powershell
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONPATH = "src"
python -X utf8 -m unittest discover -s tests -v
python -X utf8 tests/check_golden.py
```

After editable installation, `python -X utf8 -m pytest -v` also runs the suite.
CI uses Ubuntu and Windows with Python 3.10, 3.11, 3.12 and 3.13, and separately
compares the golden report through both module and installed console entry points.

## Change requirements

- Use only synthetic data. Never submit private or paid market data, credentials
  or proprietary datasets in code, fixtures, issue reports or logs.
- Generate new test data inside temporary directories; use `unittest.TestCase`
  so no third-party runner is needed locally.
- Preserve CLI flags and exit-code meanings, deterministic JSON field order,
  Chinese reason strings and input-file protection.
- Do not change `examples/daily.csv`, `examples/calendar.csv`,
  `examples/expected-report.json` or `.gitattributes`. Their exact bytes and
  SHA-256 digests are regression evidence.
- Keep project text UTF-8 with LF. Do not normalize the example files.
- Include focused regression tests and document implemented behavior. Label
  future work as not implemented.
- Send a pull request describing the problem, resulting behavior and validation.
