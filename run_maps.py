"""Run the three headline flood-map scenarios in parallel (logs in /tmp)."""
import os, subprocess, sys, time
LOG = "/tmp/ravone_logs"; os.makedirs(LOG, exist_ok=True)
env = dict(os.environ, MPLCONFIGDIR=".mplcache")
S = {
 "A_saturated_36mm_3h":  ["--intensity", "12", "--duration", "180", "--infil", "2", "--tag", "A_saturated_36mm_3h"],
 "B_oct2024like_71mm_3h": ["--intensity", "23.7", "--duration", "180", "--infil", "2", "--shape", "tri", "--tag", "B_oct2024like_71mm_3h"],
 "C_dry_47mm_1h":        ["--intensity", "47", "--duration", "60", "--infil", "10", "--tag", "C_dry_47mm_1h"],
}
if "--sens" in sys.argv:
    S = {
     "A_backwater": ["--intensity", "12", "--duration", "180", "--infil", "2", "--backwater", "--tag", "A_backwater"],
     "B_backwater": ["--intensity", "23.7", "--duration", "180", "--infil", "2", "--shape", "tri", "--backwater", "--tag", "B_backwater"],
    }
ps = []
for k, a in S.items():
    ps.append((k, subprocess.Popen([sys.executable, "-u", "run_scenario.py", *a], stdout=open(f"{LOG}/{k}.log", "w"), stderr=subprocess.STDOUT, env=env)))
t0 = time.time()
for k, p in ps:
    p.wait(); print(f"[{time.time()-t0:4.0f}s] {k} rc={p.returncode}", flush=True)
