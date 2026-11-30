"""Driver: cap_mid sensitivity (A/B/C x cap_mid 10/14/18, dx=10) + 5 m city-entrance runs (B, A).

New outputs only: output/sens_*, output/city5m_*.  Logs in /tmp/ravone_logs.
  uv run python run_sens.py            # run everything (pool of --workers)
Meant to be launched in the background (Shell block_until_ms=0).
"""
import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

LOG = Path("/tmp/ravone_logs")
LOG.mkdir(parents=True, exist_ok=True)
ROOT = Path(__file__).resolve().parent
env = dict(os.environ, MPLCONFIGDIR=str(ROOT / ".mplcache"))

SC = {
    "A": ["--intensity", "12", "--duration", "180", "--infil", "2"],
    "B": ["--intensity", "23.7", "--duration", "180", "--infil", "2", "--shape", "tri"],
    "C": ["--intensity", "47", "--duration", "60", "--infil", "10"],
}

JOBS = {}
# longest first: 5 m runs
JOBS["city5m_B"] = [*SC["B"], "--dx", "5", "--tag", "city5m_B"]
JOBS["city5m_A"] = [*SC["A"], "--dx", "5", "--tag", "city5m_A"]
for s in "BAC":
    for cm in (10, 14, 18):
        JOBS[f"sens_{s}_capmid{cm}"] = [*SC[s], "--cap-mid", str(cm), "--tag", f"sens_{s}_capmid{cm}"]


def run(item):
    k, a = item
    t0 = time.time()
    if (ROOT / "output" / k / "summary.json").exists():
        print(f"skip {k} (summary exists)", flush=True)
        return k, 0
    with open(LOG / f"{k}.log", "w") as f:
        rc = subprocess.call(["uv", "run", "python", "-u", "run_scenario.py", *a], cwd=ROOT, stdout=f,
                             stderr=subprocess.STDOUT, env=env)
    print(f"[{time.strftime('%H:%M:%S')}] {k} rc={rc} {time.time()-t0:.0f}s", flush=True)
    return k, rc


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--only", nargs="*", default=None)
    a = ap.parse_args()
    items = [(k, v) for k, v in JOBS.items() if not a.only or k in a.only]
    with ThreadPoolExecutor(a.workers) as ex:
        res = list(ex.map(run, items))
    print("DONE", res, flush=True)
