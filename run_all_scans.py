"""Launch the threshold scans (soil saturation x storm duration) as parallel processes.

  uv run python run_all_scans.py [--workers 6]
Results land in output/scan_if<infil>_d<duration>/scan.json (resumable).
"""
import argparse
import itertools
import os
import subprocess
import sys
import time

LOGDIR = "/tmp/ravone_logs"  # OneDrive-synced folders can time out on streamed writes
os.makedirs(LOGDIR, exist_ok=True)
INTENS = ["8", "12", "16", "20", "30", "45", "60", "90"]


REFINE = {("2", "30"): ["24", "27", "33", "38"], ("2", "60"): ["13", "14", "15", "18", "22"],
          ("10", "30"): ["36", "40", "48", "55"], ("10", "60"): ["22", "24", "26", "35"],
          ("10", "180"): ["18", "22", "25"], ("2", "180"): ["10", "14"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--infil", nargs="+", default=["2", "10"])
    ap.add_argument("--refine", action="store_true", help="add intensities near the thresholds")
    ap.add_argument("--durations", nargs="+", default=["30", "60", "180"])
    a = ap.parse_args()
    env = dict(os.environ, MPLCONFIGDIR=".mplcache")
    jobs = [(f, D) for f, D in itertools.product(a.infil, a.durations)]
    running = []
    t0 = time.time()
    while jobs or running:
        while jobs and len(running) < a.workers:
            f, D = jobs.pop(0)
            log = open(f"{LOGDIR}/scan_if{f}_d{D}.log", "w")
            ints = REFINE[(f, D)] if a.refine else INTENS
            cmd = [sys.executable, "-u", "run_scan.py", "--durations", D, "--intensities", *ints,
                   "--infil", f, "--tail", "45", "--out", f"scan_if{f}_d{D}"]
            running.append(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=env))
            print(f"[{time.time()-t0:5.0f}s] started infil={f} D={D}", flush=True)
        for p in running:
            if p.poll() is not None:
                print(f"[{time.time()-t0:5.0f}s] finished {p.args[-1]} rc={p.returncode}", flush=True)
        running = [p for p in running if p.poll() is None]
        time.sleep(5)
    print(f"all scans done in {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
