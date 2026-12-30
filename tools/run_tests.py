"""Run every tests/test_*.py as its own process and fail if any fails. Usage: python tools/run_tests.py"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


TIMEOUT = 420   # seconds for one file, after which it says where every thread is stuck
# Nothing is opened in Edge or Excel: on a machine without a program for the file, Windows asks and waits.
RUN = f"""
import faulthandler, os, runpy, sys
faulthandler.dump_traceback_later({TIMEOUT}, exit=True)
if hasattr(os, "startfile"):
    os.startfile = lambda *a, **k: None
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def main() -> int:
    env = {**os.environ, "PYTHONUTF8": "1"}   # Windows consoles default to a code page without the characters we print
    files = sorted((ROOT / "tests").glob("test_*.py"))
    failed = []
    for f in files:
        print(f"== {f.name}", flush=True)
        if subprocess.run([sys.executable, "-u", "-c", RUN, str(f)], cwd=ROOT, env=env).returncode:
            failed.append(f.name)
    print(f"\n{len(files) - len(failed)}/{len(files)} test files passed" + (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed or not files else 0


if __name__ == "__main__":
    sys.exit(main())
