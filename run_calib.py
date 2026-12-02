"""Parameter sweep vs the observed flood perimeter (dx=10): rain source x infiltration x cap_mid. Logs /tmp/ravone_logs."""
import itertools, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parent
LOG = Path("/tmp/ravone_logs"); LOG.mkdir(exist_ok=True)
env = dict(os.environ, MPLCONFIGDIR=str(ROOT / ".mplcache"))
jobs = []
for rain, inf, cm in itertools.product(("gauge", "radar"), (2, 5, 8), (10, 14, 18)):
    tag = f"cal_{rain}_i{inf}_c{cm}"
    if (ROOT / "output" / tag / "comparison.json").exists():
        continue
    jobs.append((tag, ["--rain", rain, "--infil", str(inf), "--cap-mid", str(cm), "--dx", "10", "--no-fig", "--tag", tag]))
def go(j):
    tag, a = j
    with open(LOG / f"{tag}.log", "w") as f:
        r = subprocess.run([sys.executable, "run_observed.py", *a], cwd=ROOT, env=env, stdout=f, stderr=subprocess.STDOUT)
    print(tag, "rc", r.returncode, flush=True)
with ThreadPoolExecutor(int(sys.argv[1]) if len(sys.argv) > 1 else 6) as ex:
    list(ex.map(go, jobs))
