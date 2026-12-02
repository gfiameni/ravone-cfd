#!/bin/bash
export PATH=$HOME/.local/bin:$PATH
cd /home/gfiameni/work/bologna-ravone-cfd || exit 1
C="--tag anim_real --crop 0 560 10 310 --t0 330 --t1 690 --workers 16"
echo "[$(date +%T)] start"
uv run --with imageio-ffmpeg python render_anim_3d.py $C --zoom 1.5 --name _camA_uphill_streets_rain --elev 30 --azim 70 || { echo FAILED A; exit 1; }
uv run --with imageio-ffmpeg python render_anim_3d.py $C --zoom 2.0 --name _camB_downstream_streets_rain --elev 24 --azim 235 || { echo FAILED B; exit 1; }
echo "[$(date +%T)] ALL DONE"
