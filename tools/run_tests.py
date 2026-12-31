"""Run every tests/test_*.py as its own process and fail if any fails. Usage: python tools/run_tests.py"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    env = {**os.environ, "PYTHONUTF8": "1"}   # Windows consoles default to a code page without the characters we print
    files = sorted((ROOT / "tests").glob("test_*.py"))
    failed = []
    for f in files:
        print(f"== {f.name}", flush=True)
        if subprocess.run([sys.executable, str(f)], cwd=ROOT, env=env).returncode:
            failed.append(f.name)
    print(f"\n{len(files) - len(failed)}/{len(files)} test files passed" + (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed or not files else 0


if __name__ == "__main__":
    sys.exit(main())
