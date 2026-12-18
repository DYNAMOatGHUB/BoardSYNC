"""
BoardSYNC — pipeline-audio
==========================
Two ways to run the same audio pipeline
(FFmpeg normalisation -> Silero VAD -> faster-whisper large-v3-turbo):

1. As a FastAPI microservice (what start_all.sh and the dashboard use):
       uvicorn main:app --host 0.0.0.0 --port 8100

   Endpoints
     GET  /                        Health check
     POST /api/v1/ingest           Upload a .wav/.mp3/.m4a/.zip, returns a job_id at once (202)
     GET  /api/v1/status/{job_id}  Poll a job; when COMPLETE it carries pipeline_output
     GET  /api/v1/jobs             List jobs (summary only)

2. As one stage of the sequential, folder-based pipeline (server/orchestrator/run_session.py):
       python main.py --session-dir /path/to/session
   Reads the first audio file in the folder and writes transcript.json + transcript.md there,
   then frees the GPU so the next stage gets the whole card.
"""

import os
import gc
import glob
import json
import time
import uuid
import shutil
import logging
import zipfile
import argparse
import importlib
import threading
from enum import Enum

import torch

import audio_processor

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("pipeline-audio")

AUDIO_EXTENSIONS = (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac", ".mp4", ".webm")

# The VAD and Whisper modules load their models when imported. We import them lazily so the
# web server starts quickly and so the CLI mode can unload them again afterwards.
_vad = None
_asr = None
_model_lock = threading.Lock()   # one GPU job at a time


def _load_models():
    """Import (or re-import after a purge) the VAD and Whisper modules, which loads their models."""
    global _vad, _asr
    if _vad is None or not hasattr(_vad, "model"):
        import vad_processor
        _vad = importlib.reload(vad_processor) if _vad is not None else vad_processor
    if _asr is None or not hasattr(_asr, "model"):
        import transcribe_processor
        _asr = importlib.reload(transcribe_processor) if _asr is not None else transcribe_processor


def _purge_models():
    """Delete the model objects and empty the CUDA cache so the next pipeline stage has the GPU."""
    logger.info("[Audio Pipeline] Freeing VRAM...")
    for mod in (_vad, _asr):
        if mod is not None and hasattr(mod, "model"):
            try:
                del mod.model
            except Exception as exc:  # pragma: no cover
                logger.warning(f"[Audio Pipeline] Could not delete model: {exc}")
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    logger.info("[Audio Pipeline] VRAM freed.")


def _find_audio_file(folder: str):
    """Return the first audio file in a folder (wav preferred), or None."""
    wavs = sorted(glob.glob(os.path.join(folder, "*.wav")))
    wavs = [w for w in wavs if not os.path.basename(w).startswith("normalized_")]
    if wavs:
        return wavs[0]
    for ext in AUDIO_EXTENSIONS:
        hits = sorted(glob.glob(os.path.join(folder, f"*{ext}")))
        if hits:
            return hits[0]
    return None


def _to_markdown(title: str, utterances: list) -> str:
    lines = [f"# Transcript: {title}", ""]
    for u in utterances:
        if not u.get("text"):
            continue
        lines.append(f"**[{u['start']}s - {u['end']}s] {u['speaker']}:**")
        lines.append(u["text"])
        lines.append("")
    return "\n".join(lines)


def _duration(path: str):
    try:
        import soundfile as sf
        return round(sf.info(path).duration, 1)
    except Exception:
        try:
            import wave
            with wave.open(path) as w:
                return round(w.getnframes() / float(w.getframerate()), 1)
        except Exception:
            return None


def run_audio_pipeline(audio_path: str, out_dir: str) -> dict:
    """
    Normalise -> VAD -> Whisper on one audio file. Writes transcript.json and transcript.md
    into out_dir and returns the result dict. Models must already be loaded (_load_models()).
    """
    t0 = time.time()
    os.makedirs(out_dir, exist_ok=True)

    # 1. Normalise to 16 kHz mono at -20 dBFS. VAD timestamps assume 16 kHz, so this step is required.
    normalized = audio_processor.normalize_audio(audio_path)

    # 2. Whisper over the whole lecture in one pass, language fixed (WHISPER_LANGUAGE, default "en"),
    #    with its built-in voice detection. Transcribing each short VAD piece separately made Whisper
    #    guess a new language per piece and invent lines. A single speaker label is used: classroom
    #    recordings are dominated by the teacher and PyAnnote diarisation needs a HuggingFace token.
    asr = _asr.transcribe_full(normalized)
    utterances = asr["utterances"]
    if not utterances:
        logger.warning("[Audio Pipeline] No speech recognised in this recording.")

    full_text = " ".join(u["text"] for u in utterances if u.get("text")).strip()
    markdown = _to_markdown(os.path.basename(audio_path), utterances)

    json_path = os.path.join(out_dir, "transcript.json")
    md_path = os.path.join(out_dir, "transcript.md")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({"utterances": utterances, "full_text": full_text,
                   "language": asr.get("language"), "language_probability": asr.get("language_probability"),
                   "speech_seconds": asr.get("speech_seconds"), "dropped_lines": asr.get("dropped"),
                   "audio_seconds": _duration(normalized)}, f, indent=2)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(markdown)

    if os.path.abspath(normalized) != os.path.abspath(audio_path):
        try:
            os.remove(normalized)
        except OSError:
            pass

    return {
        "original_file": os.path.basename(audio_path),
        "pipeline_status": "Processing Complete",
        "whisper_status": "Success",
        "processing_time_seconds": round(time.time() - t0, 2),
        "tagged_transcript_json": utterances,
        "tagged_transcript_markdown": markdown,
        "full_text": full_text,
        "saved_md_file": md_path,
        "saved_json_file": json_path,
    }


# ─────────────────────────────────────────────────────────────
# Mode 2: folder-based stage for the sequential orchestrator
# ─────────────────────────────────────────────────────────────

def transcribe_audio(session_dir: str):
    """
    Sequential-pipeline entry point. Finds the audio file in session_dir, writes
    transcript.json / transcript.md next to it, then frees the GPU.
    Returns the result dict, or None if the folder has no audio.
    """
    audio_path = _find_audio_file(session_dir)
    if not audio_path:
        logger.warning(f"[Audio Pipeline] No audio file found in {session_dir}. Skipping.")
        return None

    logger.info(f"[Audio Pipeline] Found audio: {audio_path}")
    with _model_lock:
        try:
            _load_models()
            return run_audio_pipeline(audio_path, session_dir)
        finally:
            _purge_models()


# ─────────────────────────────────────────────────────────────
# Mode 1: FastAPI microservice
# ─────────────────────────────────────────────────────────────

from fastapi import FastAPI, UploadFile, File, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware            # noqa: E402

app = FastAPI(
    title="BoardSYNC Audio Pipeline",
    description="Audio normalisation, Silero VAD and Whisper-Turbo transcription.",
    version="2.0.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class JobStatus(str, Enum):
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    COMPLETE = "COMPLETE"
    FAILED = "FAILED"


SESSIONS_DIR = os.path.abspath(os.getenv("AUDIO_SESSIONS_DIR", "./received_sessions"))
os.makedirs(SESSIONS_DIR, exist_ok=True)
_jobs: dict = {}


def _run_job(job_id: str, upload_path: str, job_dir: str):
    job = _jobs[job_id]
    job["started_at"] = time.time()
    try:
        audio_path = upload_path
        if upload_path.lower().endswith(".zip"):
            job["stage"] = "Extracting .zip"
            with zipfile.ZipFile(upload_path) as zf:
                zf.extractall(job_dir)
            os.remove(upload_path)
            audio_path = None
            for root, _dirs, _files in os.walk(job_dir):
                audio_path = _find_audio_file(root)
                if audio_path:
                    break
            if not audio_path:
                raise ValueError("The .zip contains no audio file (.wav, .mp3, .m4a, ...).")

        with _model_lock:   # the GPU handles one job at a time; later jobs wait here as QUEUED
            job["status"] = JobStatus.PROCESSING
            job["stage"] = "Normalising, detecting speech and transcribing (Whisper)"
            _load_models()   # loaded once, kept warm for the next request
            result = run_audio_pipeline(audio_path, job_dir)

        job["pipeline_output"] = result
        job["status"] = JobStatus.COMPLETE
        job["stage"] = "Done"
    except Exception as exc:
        logger.error(f"[Audio Job {job_id[:8]}] Failed: {exc}", exc_info=True)
        job["status"] = JobStatus.FAILED
        job["error"] = str(exc)
    finally:
        job["finished_at"] = time.time()
        job["elapsed_seconds"] = round(job["finished_at"] - job["started_at"], 2)


@app.get("/", tags=["Health"])
async def health_check():
    active = sum(1 for j in _jobs.values() if j["status"] in (JobStatus.QUEUED, JobStatus.PROCESSING))
    return {
        "engine_status": "ONLINE",
        "models_loaded": bool(_asr is not None and hasattr(_asr, "model")),
        "active_jobs": active,
        "total_jobs": len(_jobs),
    }


@app.post("/api/v1/ingest", tags=["Pipeline"], status_code=202)
async def ingest(file: UploadFile = File(...)):
    name = os.path.basename(file.filename or "")
    if not name.lower().endswith(AUDIO_EXTENSIONS + (".zip",)):
        raise HTTPException(status_code=400, detail="Upload a .wav, .mp3, .m4a, .flac, .ogg or .zip file.")

    job_id = str(uuid.uuid4())
    job_dir = os.path.join(SESSIONS_DIR, job_id)
    os.makedirs(job_dir, exist_ok=True)
    upload_path = os.path.join(job_dir, name)
    with open(upload_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    _jobs[job_id] = {
        "job_id": job_id,
        "filename": name,
        "status": JobStatus.QUEUED,
        "stage": "Queued",
        "created_at": time.time(),
        "started_at": None,
        "finished_at": None,
        "elapsed_seconds": None,
        "error": None,
        "pipeline_output": None,
    }
    threading.Thread(target=_run_job, args=(job_id, upload_path, job_dir), daemon=True).start()
    return {
        "status": "accepted",
        "job_id": job_id,
        "poll_url": f"/api/v1/status/{job_id}",
        "message": f"Audio '{name}' received. Poll the status URL until status is COMPLETE.",
    }


@app.get("/api/v1/status/{job_id}", tags=["Jobs"])
async def get_status(job_id: str):
    job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Audio job '{job_id}' not found.")
    return job


@app.get("/api/v1/jobs", tags=["Jobs"])
async def list_jobs():
    jobs = [
        {k: v for k, v in j.items() if k != "pipeline_output"}
        for j in sorted(_jobs.values(), key=lambda j: j["created_at"], reverse=True)
    ]
    return {"total": len(jobs), "jobs": jobs}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="BoardSYNC audio pipeline")
    parser.add_argument("--session-dir", help="Run once on this folder (sequential pipeline mode)")
    parser.add_argument("--port", type=int, default=8100, help="Port for API mode")
    args = parser.parse_args()

    if args.session_dir:
        out = transcribe_audio(args.session_dir)
        raise SystemExit(0 if out is not None else 2)

    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=args.port)
