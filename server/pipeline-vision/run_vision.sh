#!/bin/bash
# ─────────────────────────────────────────────────────────────
# BoardSYNC — Vision Pipeline Launcher
#
# Usage:
#   ./run_vision.sh           → Starts FastAPI server on port 8101 (default)
#   ./run_vision.sh --api     → Starts FastAPI server on port 8101
#   ./run_vision.sh --cli     → Runs pipeline directly on the lecture video (CLI mode)
# ─────────────────────────────────────────────────────────────

cd /home/techpark-11/DYNAMO/BoardSYNC/server/pipeline-vision
source venv/bin/activate

export LD_LIBRARY_PATH="$VIRTUAL_ENV/lib/python3.13/site-packages/nvidia/cu13/lib:$LD_LIBRARY_PATH"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

MODE="${1:---api}"

if [ "$MODE" = "--cli" ]; then
    echo "[BoardSYNC Vision] Starting in CLI mode..."
    python3 run_vision_pipeline.py --video "/home/techpark-11/DYNAMO/BoardSYNC/server/2026-07-02-09-04-38.mp4"
else
    echo "[BoardSYNC Vision] Starting FastAPI server on http://0.0.0.0:8101 ..."
    echo "[BoardSYNC Vision] Docs: http://localhost:8101/docs"
    python3 -m uvicorn api:app --host 0.0.0.0 --port 8101 --reload
fi
