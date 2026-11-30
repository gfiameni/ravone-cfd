"""Recompute all headline results at dx=10 m (scans, refinement, scenarios, backwater variants)."""
import subprocess
import sys
import time

t0 = time.time()


def step(*a):
    r = subprocess.run([sys.executable, "-u", *a])
    print(f"[{time.time()-t0:5.0f}s] {' '.join(a)} rc={r.returncode}", flush=True)


step("run_all_scans.py", "--workers", "8")
step("run_all_scans.py", "--workers", "8", "--refine")
step("run_maps.py")
step("run_maps.py", "--sens")
step("make_report.py")
