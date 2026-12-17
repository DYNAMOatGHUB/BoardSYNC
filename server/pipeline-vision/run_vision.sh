#!/bin/bash
# ─────────────────────────────────────────────────────────────
# BoardSYNC — Vision Pipeline Launcher
#
# Usage:
#   ./run_vision.sh                 → Starts FastAPI server on port 8101 (default)
#   ./run_vision.sh --api           → Starts FastAPI server on port 8101
#   ./run_vision.sh --cli <video>   → Runs the pipeline directly on a lecture video (CLI mode)
# ─────────────────────────────────────────────────────────────

cd "$(dirname "${BASH_SOURCE[0]}")"
source venv/bin/activate

# Add the CUDA libraries shipped inside the venv (any Python version, any CUDA wheel set)
for d in "$VIRTUAL_ENV"/lib/python3*/site-packages/nvidia/*/lib; do
    [ -d "$d" ] && export LD_LIBRARY_PATH="$d:${LD_LIBRARY_PATH:-}"
done
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

MODE="${1:---api}"

if [ "$MODE" = "--cli" ]; then
    VIDEO="${2:-}"
    if [ -z "$VIDEO" ]; then
        echo "Usage: ./run_vision.sh --cli <lecture.mp4>"
        exit 1
    fi
    echo "[BoardSYNC Vision] Starting in CLI mode on $VIDEO ..."
    python3 run_vision_pipeline.py --video "$VIDEO"
else
    echo "[BoardSYNC Vision] Starting FastAPI server on http://0.0.0.0:8101 ..."
    echo "[BoardSYNC Vision] Docs: http://localhost:8101/docs"
    python3 -m uvicorn api:app --host 0.0.0.0 --port 8101
fi
