"""Standalone byte comparison used by CI; no third-party dependencies."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "report.json"
        arguments = [
            "--csv", str(ROOT / "examples/daily.csv"),
            "--calendar", str(ROOT / "examples/calendar.csv"),
            "--start", "2018-12-21", "--end", "2018-12-23",
        ]
        expected = (ROOT / "examples/expected-report.json").read_bytes()
        module = [sys.executable, "-m", "twse_audit"]
        commands = [module]
        if os.environ.get("TWSE_AUDIT_CHECK_CONSOLE") == "1":
            commands.append(["twse-audit"])
        for command in commands:
            file_run = subprocess.run(command + arguments + ["--output", str(output)],
                                      capture_output=True)
            if file_run.returncode != 1 or file_run.stdout or output.read_bytes() != expected:
                raise SystemExit(f"Golden file check failed: {file_run!r}")
            stdout_run = subprocess.run(command + arguments, capture_output=True)
            if stdout_run.returncode != 1 or stdout_run.stdout != expected:
                raise SystemExit(f"Golden stdout check failed: {stdout_run!r}")
        print("Golden bytes match; exit code 1 for file and stdout.")


if __name__ == "__main__":
    main()
