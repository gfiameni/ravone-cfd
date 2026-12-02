#!/bin/bash
# Real-storm 3D re-render: 2.5 m simulation (observed Paderno rain) -> two camera movies. Detached; log in /tmp/rerender.log
export PATH=$HOME/.local/bin:$PATH
cd /home/gfiameni/work/bologna-ravone-cfd || exit 1
echo "[$(date +%T)] sim start"
uv run python run_anim_sim.py --dx 2.5 --tag anim_real --rain-src gauge --window 683960 684760 4928730 4929805 \
    --rec-from 330 --tend 690 --snap-dt 30 || { echo FAILED sim; exit 1; }
echo "[$(date +%T)] render start"
C="--tag anim_real --crop 0 560 10 310 --t0 330 --t1 690 --workers 16"
uv run --with imageio-ffmpeg python render_anim_3d.py $C --zoom 1.5 --name _camA_uphill_streets --elev 30 --azim 70 || { echo FAILED A; exit 1; }
uv run --with imageio-ffmpeg python render_anim_3d.py $C --zoom 2.0 --name _camB_downstream_streets --elev 24 --azim 235 || { echo FAILED B; exit 1; }
echo "[$(date +%T)] ALL DONE"
