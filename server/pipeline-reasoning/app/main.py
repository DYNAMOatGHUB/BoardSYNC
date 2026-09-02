"""
BoardSYNC — Pipeline Reasoning FastAPI Microservice
=====================================================
Wraps the LangGraph multi-agent faculty evaluation engine as a REST API.

Endpoints:
  GET  /                         — Health check
  POST /api/v1/evaluate          — Trigger full evaluation for a completed job
  GET  /api/v1/evaluations/{id}  — Poll evaluation status / retrieve report
  GET  /api/v1/evaluations       — List all evaluations (summary)
"""

import uuid
import time
import logging
import threading
from enum import Enum

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List

from app.services.context_builder import build_context_from_jobs
from app.services.evaluation_service import run_evaluation
from app.models.schemas import TeachingContext

# ─────────────────────────────────────────────────────────────
# Logging
# ─────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("pipeline-reasoning")


# ─────────────────────────────────────────────────────────────
# App Setup
# ─────────────────────────────────────────────────────────────

app = FastAPI(
    title="BoardSYNC Reasoning Pipeline",
    description="Multi-agent faculty evaluation engine. Fetches outputs from vision & audio pipelines and produces structured evaluation reports.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─────────────────────────────────────────────────────────────
# Evaluation Job State — in-memory store
# ─────────────────────────────────────────────────────────────

class EvalStatus(str, Enum):
    QUEUED      = "QUEUED"
    BUILDING    = "BUILDING"      # Fetching outputs from vision + audio APIs
    EVALUATING  = "EVALUATING"    # Running LangGraph faculty_graph
    COMPLETE    = "COMPLETE"
    FAILED      = "FAILED"


_evaluations: dict = {}


# ─────────────────────────────────────────────────────────────
# Request / Response Models
# ─────────────────────────────────────────────────────────────

class EvaluationRequest(BaseModel):
    """
    Trigger a faculty evaluation.
    Option B: pipeline-reasoning fetches data directly from vision & audio jobs.
    """
    faculty_name: str
    subject: str

    # Job IDs from the other two pipelines — reasoning will fetch their outputs directly
    vision_job_id: str
    audio_job_id: str

    # Optional: syllabus topics the faculty was supposed to cover
    syllabus_topics: Optional[List[str]] = []


# ─────────────────────────────────────────────────────────────
# Evaluation Runner — executes in a background daemon thread
# ─────────────────────────────────────────────────────────────

def _run_evaluation(eval_id: str, request: EvaluationRequest):
    """Runs context building + LangGraph evaluation in a background thread."""
    ev = _evaluations[eval_id]
    ev["started_at"] = time.time()

    try:
        # ── Stage 1: Build TeachingContext from vision + audio job outputs ──
        ev["status"] = EvalStatus.BUILDING
        ev["stage"]  = "Fetching outputs from pipeline-vision and pipeline-audio..."
        logger.info(f"[Eval {eval_id[:8]}] Building context from vision_job={request.vision_job_id[:8]}, audio_job={request.audio_job_id[:8]}")

        context: TeachingContext = build_context_from_jobs(
            faculty_name     = request.faculty_name,
            subject          = request.subject,
            session_id       = eval_id,
            vision_job_id    = request.vision_job_id,
            audio_job_id     = request.audio_job_id,
            syllabus_topics  = request.syllabus_topics,
        )
        logger.info(f"[Eval {eval_id[:8]}] TeachingContext built successfully.")

        # ── Stage 2: Run LangGraph faculty_graph ──
        ev["status"] = EvalStatus.EVALUATING
        ev["stage"]  = "Running 7-agent LangGraph evaluation (Curriculum → Report)..."
        logger.info(f"[Eval {eval_id[:8]}] Starting LangGraph faculty graph...")

        report = run_evaluation(context)
        logger.info(f"[Eval {eval_id[:8]}] Evaluation complete.")

        ev["status"]      = EvalStatus.COMPLETE
        ev["stage"]       = "Done"
        ev["report"]      = report.model_dump()
        ev["finished_at"] = time.time()
        ev["elapsed_seconds"] = round(ev["finished_at"] - ev["started_at"], 2)
        logger.info(f"[Eval {eval_id[:8]}] ✅ Done in {ev['elapsed_seconds']}s")

    except Exception as exc:
        ev["status"]      = EvalStatus.FAILED
        ev["error"]       = str(exc)
        ev["finished_at"] = time.time()
        logger.error(f"[Eval {eval_id[:8]}] ❌ Failed: {exc}", exc_info=True)


# ─────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────

@app.get("/", tags=["Health"])
async def health_check():
    active = sum(
        1 for e in _evaluations.values()
        if e["status"] in (EvalStatus.BUILDING, EvalStatus.EVALUATING)
    )
    return {
        "engine_status": "ONLINE",
        "pipeline":      "pipeline-reasoning",
        "version":       "1.0.0",
        "active_evaluations": active,
        "total_evaluations":  len(_evaluations),
    }


@app.post("/api/v1/evaluate", tags=["Evaluation"], status_code=202)
async def start_evaluation(request: EvaluationRequest):
    """
    Start a faculty evaluation.

    pipeline-reasoning will:
    1. Fetch the completed transcript from `pipeline-audio` using `audio_job_id`
    2. Fetch the completed smartboard context from `pipeline-vision` using `vision_job_id`
    3. Build a `TeachingContext` and run the 7-agent LangGraph graph
    4. Return a `FacultyEvaluationReport`

    Poll `GET /api/v1/evaluations/{eval_id}` for real-time status and the final report.
    """
    eval_id = str(uuid.uuid4())

    _evaluations[eval_id] = {
        "eval_id":        eval_id,
        "status":         EvalStatus.QUEUED,
        "stage":          "Queued — waiting to start",
        "faculty_name":   request.faculty_name,
        "subject":        request.subject,
        "vision_job_id":  request.vision_job_id,
        "audio_job_id":   request.audio_job_id,
        "report":         None,
        "error":          None,
        "created_at":     time.time(),
        "started_at":     None,
        "finished_at":    None,
        "elapsed_seconds": None,
    }

    thread = threading.Thread(
        target=_run_evaluation,
        args=(eval_id, request),
        daemon=True,
        name=f"reasoning-{eval_id[:8]}",
    )
    thread.start()

    return JSONResponse(
        status_code=202,
        content={
            "status":   "accepted",
            "eval_id":  eval_id,
            "message":  f"Evaluation started for '{request.faculty_name}' — '{request.subject}'.",
            "poll_url": f"/api/v1/evaluations/{eval_id}",
        },
    )


@app.get("/api/v1/evaluations/{eval_id}", tags=["Evaluation"])
async def get_evaluation(eval_id: str):
    """
    Poll the status and result of a faculty evaluation.

    Status values:
    - `QUEUED`     — Accepted, not yet started
    - `BUILDING`   — Fetching vision + audio pipeline outputs
    - `EVALUATING` — LangGraph 7-agent graph is running
    - `COMPLETE`   — Done; `report` field contains the full FacultyEvaluationReport
    - `FAILED`     — Failed; see `error` for details
    """
    if eval_id not in _evaluations:
        raise HTTPException(status_code=404, detail=f"Evaluation '{eval_id}' not found.")

    ev = _evaluations[eval_id]
    return JSONResponse(content={
        "eval_id":         ev["eval_id"],
        "status":          ev["status"],
        "stage":           ev["stage"],
        "faculty_name":    ev["faculty_name"],
        "subject":         ev["subject"],
        "elapsed_seconds": ev["elapsed_seconds"],
        "error":           ev["error"],
        "report":          ev["report"],
    })


@app.get("/api/v1/evaluations", tags=["Evaluation"])
async def list_evaluations():
    """Lists all evaluations (most recent first), excluding full reports for compactness."""
    summary = []
    for ev in sorted(_evaluations.values(), key=lambda e: e["created_at"], reverse=True):
        summary.append({
            "eval_id":         ev["eval_id"],
            "status":          ev["status"],
            "stage":           ev["stage"],
            "faculty_name":    ev["faculty_name"],
            "subject":         ev["subject"],
            "elapsed_seconds": ev["elapsed_seconds"],
            "error":           ev["error"],
        })
    return JSONResponse(content={"total": len(summary), "evaluations": summary})


# ─────────────────────────────────────────────────────────────
# Entry Point
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8102, reload=False)