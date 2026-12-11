#!/usr/bin/env python3
"""Rebuild the whole P42 pack and run every check, in order.

Run: python3 src/run_all.py            (SAMPLE data, from scratch)
     python3 src/run_all.py --client   (skip data generation; use the
                                        CSVs already in data/raw/)
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEPS = ["build_pipeline.py", "analysis.py",
         "build_charts.py", "build_workbook.py", "recalc.py",
         "build_report.py", "build_method.py", "checks.py"]


def main():
    steps = list(STEPS)
    if "--client" not in sys.argv:
        steps.insert(0, "generate_data.py")
    for step in steps:
        print(f"== src/{step}")
        r = subprocess.run([sys.executable, str(ROOT / "src" / step)],
                           cwd=ROOT)
        if r.returncode != 0:
            print(f"FAIL: src/{step} exited {r.returncode}", file=sys.stderr)
            raise SystemExit(r.returncode)
    print("P42 rebuild complete - all checks passed.")


if __name__ == "__main__":
    main()
