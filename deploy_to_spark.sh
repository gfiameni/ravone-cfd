#!/usr/bin/env bash
# Copy the ravone-cfd project to the DGX Spark ("myspark", defined by NVIDIA Sync),
# install dependencies with uv and check that the Warp solver sees the CUDA GPU.
#
# Run from your own terminal (not from the agent):
#   ./deploy_to_spark.sh              # code + data
#   ./deploy_to_spark.sh --outputs    # also copy output/ (maps, tables)
#   ./deploy_to_spark.sh --run-test   # after setup, run a short scenario on the GPU
set -euo pipefail

HOST="${SPARK_HOST:-myspark}"
DEST="${SPARK_DEST:-~/ravone-cfd}"
HERE="$(cd "$(dirname "$0")" && pwd)"

WITH_OUTPUTS=0
RUN_TEST=0
for a in "$@"; do
  case "$a" in
    --outputs)  WITH_OUTPUTS=1 ;;
    --run-test) RUN_TEST=1 ;;
    *) echo "unknown option $a"; exit 2 ;;
  esac
done

EXCLUDES=(--exclude '.venv' --exclude '.warp_cache' --exclude '.mplcache'
          --exclude '__pycache__' --exclude '*.pyc' --exclude '.DS_Store')
[ "$WITH_OUTPUTS" = 1 ] || EXCLUDES+=(--exclude 'output')

echo ">> connecting to $HOST"
ssh "$HOST" "mkdir -p $DEST && uname -m && nvidia-smi --query-gpu=name,memory.total --format=csv,noheader"

echo ">> syncing project to $HOST:$DEST"
rsync -az --info=progress2 "${EXCLUDES[@]}" "$HERE"/ "$HOST":"$DEST"/

echo ">> installing dependencies with uv (installs uv if missing)"
ssh "$HOST" "cd $DEST && (command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh) \
  && export PATH=\$HOME/.local/bin:\$PATH && uv sync"

echo ">> checking Warp + CUDA"
ssh "$HOST" "cd $DEST && export PATH=\$HOME/.local/bin:\$PATH && uv run python -c \"
import warp as wp
wp.init()
print('devices:', [str(d) for d in wp.get_devices()])
print('cuda available:', wp.is_cuda_available())
\""

if [ "$RUN_TEST" = 1 ]; then
  echo ">> short GPU test run"
  ssh "$HOST" "cd $DEST && export PATH=\$HOME/.local/bin:\$PATH && uv run python run_scenario.py --help"
fi

echo ">> done. Log in with:  ssh $HOST  then  cd $DEST && uv run python run_everything.py"
