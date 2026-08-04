"""
BoardSYNC — Vision Pipeline FastAPI Microservice
=================================================
Wraps run_vision_pipeline.py as a REST API.

Endpoints:
  GET  /                          — Health check
  POST /api/v1/process            — Upload an .mp4, start the pipeline (returns job_id immediately)
  GET  /api/v1/jobs/{job_id}      — Poll job status / retrieve results
  GET  /api/v1/jobs               — List all jobs (summary, no full transcript)
"""

import os
import uuid
import time
import shutil
import threading
from enum import Enum

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

# ── Import the two pipeline stages from the existing production script ──
from run_vision_pipeline import extract_frames, analyze_frames


# ─────────────────────────────────────────────────────────────
# App Setup
# ─────────────────────────────────────────────────────────────

app = FastAPI(
    title="BoardSYNC Vision Pipeline",
    description="Smartboard frame extraction and VLM transcription microservice.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],        # Tighten this when deploying to production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─────────────────────────────────────────────────────────────
# Job State — in-memory store (replace with Redis for production)
# ─────────────────────────────────────────────────────────────

class JobStatus(str, Enum):
    QUEUED     = "QUEUED"
    EXTRACTING = "EXTRACTING"      # Stage 1: SSIM frame extraction
    ANALYZING  = "ANALYZING"       # Stage 2: Qwen2.5-VL inference
    COMPLETE   = "COMPLETE"
    FAILED     = "FAILED"


# job_id -> job dict
_jobs: dict = {}

SESSIONS_DIR = "./received_sessions"
os.makedirs(SESSIONS_DIR, exist_ok=True)


# ─────────────────────────────────────────────────────────────
# Pipeline Runner — executes in a background daemon thread
# ─────────────────────────────────────────────────────────────

def _run_pipeline(job_id: str, video_path: str, frames_dir: str, output_md: str,
                  motion_threshold: float, change_threshold: float):
    """
    Executes both pipeline stages and updates job state throughout.
    Runs in a daemon thread — does NOT block the HTTP server.
    """
    job = _jobs[job_id]
    job["started_at"] = time.time()

    try:
        # ── Stage 1: Stable-state frame extraction ──
        job["status"] = JobStatus.EXTRACTING
        job["stage"]  = "Frame extraction (SSIM stable-state detection)"
        print(f"[Job {job_id[:8]}] Stage 1 — Frame extraction starting...")

        frame_count = extract_frames(
            video_path=video_path,
            frames_dir=frames_dir,
            motion_threshold=motion_threshold,
            change_threshold=change_threshold,
        )
        job["frame_count"] = frame_count
        print(f"[Job {job_id[:8]}] Stage 1 complete — {frame_count} unique frames extracted.")

        if frame_count == 0:
            job["status"] = JobStatus.FAILED
            job["error"]  = (
                "No stable frames were extracted from the video. "
                "Try lowering motion_threshold (e.g. 0.95) or change_threshold (e.g. 0.90)."
            )
            return

        # ── Stage 2: VLM analysis (Qwen2.5-VL-7B) ──
        job["status"] = JobStatus.ANALYZING
        job["stage"]  = f"VLM analysis ({frame_count} frames with Qwen2.5-VL-7B @ 8-bit)"
        print(f"[Job {job_id[:8]}] Stage 2 — VLM analysis starting on {frame_count} frames...")

        analyze_frames(
            frames_dir=frames_dir,
            output_file=output_md,
        )
        print(f"[Job {job_id[:8]}] Stage 2 complete — transcript written to {output_md}")

        # ── Read the generated markdown transcript ──
        with open(output_md, "r", encoding="utf-8") as f:
            transcript_md = f.read()

        # ── Extract per-frame timestamps from the markdown ──
        timestamps = []
        for line in transcript_md.splitlines():
            if line.startswith("## Timestamp:"):
                ts = line.replace("## Timestamp:", "").strip()
                timestamps.append(ts)

        job["status"]          = JobStatus.COMPLETE
        job["stage"]           = "Done"
        job["timestamps"]      = timestamps
        job["transcript_md"]   = transcript_md
        job["output_md_path"]  = os.path.abspath(output_md)
        job["finished_at"]     = time.time()
        job["elapsed_seconds"] = round(job["finished_at"] - job["started_at"], 2)
        print(f"[Job {job_id[:8]}] ✅ Pipeline complete in {job['elapsed_seconds']}s — {len(timestamps)} board states transcribed.")

    except Exception as exc:
        job["status"]      = JobStatus.FAILED
        job["error"]       = str(exc)
        job["finished_at"] = time.time()
        print(f"[Job {job_id[:8]}] ❌ Pipeline failed: {exc}")

    finally:
        # Clean up the uploaded video file to save disk space
        if os.path.exists(video_path):
            try:
                os.remove(video_path)
                print(f"[Job {job_id[:8]}] 🧹 Cleaned up uploaded video: {os.path.basename(video_path)}")
            except Exception:
                pass


# ─────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────

@app.get("/", tags=["Health"])
async def health_check():
    """Returns engine status and active job count."""
    active = sum(
        1 for j in _jobs.values()
        if j["status"] in (JobStatus.EXTRACTING, JobStatus.ANALYZING)
    )
    return {
        "engine_status": "ONLINE",
        "pipeline":      "pipeline-vision",
        "version":       "1.0.0",
        "active_jobs":   active,
        "total_jobs":    len(_jobs),
    }


@app.post("/api/v1/process", tags=["Pipeline"], status_code=202)
async def process_video(
    file: UploadFile = File(...),
    motion_threshold: float = 0.98,
    change_threshold: float = 0.95,
):
    """
    Upload a lecture `.mp4` to start the vision pipeline.

    - **motion_threshold** (0–1): SSIM score above which the screen is considered stable.  
      Default `0.98` — consecutive frames must be ≥98% similar before a frame is a candidate.
    - **change_threshold** (0–1): SSIM score below which a stable frame is saved as unique.  
      Default `0.95` — a frame is saved only if it's <95% similar to the last saved frame.

    Returns a `job_id` immediately. Heavy GPU work runs in the background.  
    Poll `GET /api/v1/jobs/{job_id}` for real-time status and the final transcript.
    """
    # ── Validate file type ──
    filename = file.filename or ""
    if not filename.lower().endswith(".mp4"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type '{os.path.splitext(filename)[1]}'. Only .mp4 files are accepted.",
        )

    # ── Create a unique session directory for this job ──
    job_id      = str(uuid.uuid4())
    session_dir = os.path.join(SESSIONS_DIR, job_id)
    frames_dir  = os.path.join(session_dir, "frames")
    output_md   = os.path.join(session_dir, "smartboard_context.md")
    os.makedirs(frames_dir, exist_ok=True)

    # ── Save the uploaded video ──
    video_path = os.path.join(session_dir, filename)
    try:
        with open(video_path, "wb") as buf:
            shutil.copyfileobj(file.file, buf)
    except Exception as exc:
        shutil.rmtree(session_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Failed to save uploaded file: {exc}")

    file_size_mb = round(os.path.getsize(video_path) / (1024 ** 2), 2)

    # ── Register job ──
    _jobs[job_id] = {
        "job_id":           job_id,
        "status":           JobStatus.QUEUED,
        "stage":            "Queued — waiting to start",
        "original_file":    filename,
        "file_size_mb":     file_size_mb,
        "motion_threshold": motion_threshold,
        "change_threshold": change_threshold,
        "frame_count":      None,
        "timestamps":       [],
        "transcript_md":    None,
        "output_md_path":   None,
        "error":            None,
        "created_at":       time.time(),
        "started_at":       None,
        "finished_at":      None,
        "elapsed_seconds":  None,
    }

    # ── Launch pipeline in a background thread ──
    thread = threading.Thread(
        target=_run_pipeline,
        args=(job_id, video_path, frames_dir, output_md, motion_threshold, change_threshold),
        daemon=True,
        name=f"vision-pipeline-{job_id[:8]}",
    )
    thread.start()

    return JSONResponse(
        status_code=202,
        content={
            "status":   "accepted",
            "job_id":   job_id,
            "message":  f"Pipeline started for '{filename}' ({file_size_mb} MB).",
            "poll_url": f"/api/v1/jobs/{job_id}",
        },
    )


@app.get("/api/v1/jobs/{job_id}", tags=["Jobs"])
async def get_job(job_id: str):
    """
    Poll the status and results of a processing job.

    Status values:
    - `QUEUED`     — Accepted, not yet started
    - `EXTRACTING` — Stage 1: SSIM frame extraction running
    - `ANALYZING`  — Stage 2: Qwen2.5-VL-7B inference running
    - `COMPLETE`   — Done; `transcript_md` and `timestamps` are populated
    - `FAILED`     — Failed; see `error` for details
    """
    if job_id not in _jobs:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")

    job = _jobs[job_id]

    response = {
        "job_id":           job["job_id"],
        "status":           job["status"],
        "stage":            job["stage"],
        "original_file":    job["original_file"],
        "file_size_mb":     job["file_size_mb"],
        "motion_threshold": job["motion_threshold"],
        "change_threshold": job["change_threshold"],
        "frame_count":      job["frame_count"],
        "timestamps":       job["timestamps"],
        "error":            job["error"],
        "elapsed_seconds":  job["elapsed_seconds"],
    }

    # Include full transcript only when complete (can be large)
    if job["status"] == JobStatus.COMPLETE:
        response["transcript_md"]  = job["transcript_md"]
        response["output_md_path"] = job["output_md_path"]

    return JSONResponse(content=response)


@app.get("/api/v1/jobs", tags=["Jobs"])
async def list_jobs():
    """Lists all jobs (most recent first), excluding full transcripts to keep the response compact."""
    summary = []
    for job in sorted(_jobs.values(), key=lambda j: j["created_at"], reverse=True):
        summary.append({
            "job_id":          job["job_id"],
            "status":          job["status"],
            "stage":           job["stage"],
            "original_file":   job["original_file"],
            "file_size_mb":    job["file_size_mb"],
            "frame_count":     job["frame_count"],
            "elapsed_seconds": job["elapsed_seconds"],
            "error":           job["error"],
        })
    return JSONResponse(content={"total": len(summary), "jobs": summary})


# ─────────────────────────────────────────────────────────────
# Entry Point
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api:app", host="0.0.0.0", port=8001, reload=False)
