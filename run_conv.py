"""Grid-convergence check: dx = 10 vs 5 m (unconstrained peak inflow + capacity-limited flooding)."""
import os, subprocess, sys, time
LOG = "/tmp/ravone_logs"; os.makedirs(LOG, exist_ok=True)
env = dict(os.environ, MPLCONFIGDIR=".mplcache")
J = {
 "conv_scan_dx10": ["run_scan.py", "--durations", "60", "--intensities", "30", "--infil", "2", "--dx", "10", "--tail", "45", "--out", "conv_dx10"],
 "conv_scan_dx5":  ["run_scan.py", "--durations", "60", "--intensities", "30", "--infil", "2", "--dx", "5", "--tail", "45", "--out", "conv_dx5"],
 "C_dx10": ["run_scenario.py", "--intensity", "47", "--duration", "60", "--infil", "10", "--dx", "10", "--tag", "C_dx10"],
 "C_dx5":  ["run_scenario.py", "--intensity", "47", "--duration", "60", "--infil", "10", "--dx", "5", "--tag", "C_dx5"],
}
ps = [(k, subprocess.Popen([sys.executable, "-u", *a], stdout=open(f"{LOG}/{k}.log", "w"), stderr=subprocess.STDOUT, env=env)) for k, a in J.items()]
t0 = time.time()
for k, p in ps:
    p.wait(); print(f"[{time.time()-t0:4.0f}s] {k} rc={p.returncode}", flush=True)
