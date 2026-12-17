#!/usr/bin/env python3
"""
BoardSYNC — end-to-end session orchestrator
===========================================
Runs the three AI stages one after another on a single session folder, so each stage
gets the whole GPU (each stage runs in its own process and frees VRAM when it exits):

    1. pipeline-vision     smartboard frames  -> smartboard_context.md
    2. pipeline-audio      lecture audio      -> transcript.json / transcript.md
    3. pipeline-reasoning  both of the above  -> evaluation_report.json

Inputs it understands (any combination):
    --video lecture.mp4          a recording; frames are extracted with SSIM, audio with ffmpeg
    --audio lecture.wav          a separate audio file
    --zip   session.zip          an Android edge-apk upload (frame_*.jpg + audio.wav)
    or simply files already inside --session-dir

Progress is written to <session-dir>/status.json so other services (edge_server.py,
the dashboard) can show it. Only the Python standard library is used here; each stage
runs with its own pipeline's interpreter (see PYTHON PATHS below).

Example:
    python3 server/orchestrator/run_session.py --session-dir /data/sessions/S1 \
        --video lecture.mp4 --faculty "Dr. Rao" --subject "Operating Systems" \
        --topic "Paging" --topic "TLB"
"""

import os
import sys
import json
import glob
import time
import shutil
import zipfile
import argparse
import subprocess

SERVER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
VISION_DIR = os.path.join(SERVER_DIR, "pipeline-vision")
AUDIO_DIR = os.path.join(SERVER_DIR, "pipeline-audio")
REASONING_DIR = os.path.join(SERVER_DIR, "pipeline-reasoning")

VIDEO_EXTS = (".mp4", ".mkv", ".mov", ".avi", ".webm")
AUDIO_EXTS = (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac")


# ─────────────────────────────────────────────────────────────
# PYTHON PATHS — override with env vars if your layout differs
# ─────────────────────────────────────────────────────────────

def _first_existing(*paths):
    for p in paths:
        if p and os.path.exists(p):
            return p
    return None


def _python_for(stage: str) -> str:
    env = os.getenv(f"{stage.upper()}_PYTHON")
    if env:
        return env
    folder = {"vision": VISION_DIR, "audio": AUDIO_DIR, "reasoning": REASONING_DIR}[stage]
    found = _first_existing(
        os.path.join(folder, "venv", "bin", "python3"),
        os.path.join(folder, "venv", "bin", "python"),
        os.path.expanduser("~/anaconda3/bin/python3") if stage == "reasoning" else None,
    )
    return found or sys.executable


def _vision_env() -> dict:
    return _venv_cuda_env(VISION_DIR)


def _venv_cuda_env(stage_dir: str) -> dict:
    """Venvs ship their CUDA libs as pip wheels (nvidia/<lib>/lib); put them on LD_LIBRARY_PATH."""
    env = dict(os.environ)
    site = os.path.join(stage_dir, "venv", "lib", "python3*", "site-packages", "nvidia")
    libs = glob.glob(os.path.join(site, "*", "lib")) + glob.glob(os.path.join(site, "*", "*", "lib"))
    if libs:
        env["LD_LIBRARY_PATH"] = ":".join(libs + [env.get("LD_LIBRARY_PATH", "")]).rstrip(":")
    env.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    return env


# ─────────────────────────────────────────────────────────────
# Status file
# ─────────────────────────────────────────────────────────────

class Status:
    def __init__(self, session_dir: str):
        self.path = os.path.join(session_dir, "status.json")
        self.data = {
            "session_dir": session_dir,
            "status": "RUNNING",
            "stage": "Starting",
            "stages": {"vision": "PENDING", "audio": "PENDING", "reasoning": "PENDING"},
            "errors": {},
            "started_at": time.time(),
            "finished_at": None,
        }
        self.save()

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)
        os.replace(tmp, self.path)

    def stage(self, name: str, state: str, label: str = None, error: str = None):
        self.data["stages"][name] = state
        if label:
            self.data["stage"] = label
        if error:
            self.data["errors"][name] = error
        self.save()
        print(f"[orchestrator] {name}: {state}" + (f" — {error}" if error else ""), flush=True)

    def finish(self, status: str, label: str):
        self.data["status"] = status
        self.data["stage"] = label
        self.data["finished_at"] = time.time()
        self.save()


def _run(cmd, cwd, env=None, log_path=None) -> int:
    print(f"[orchestrator] $ {' '.join(cmd)}  (cwd={cwd})", flush=True)
    if log_path:
        with open(log_path, "a", encoding="utf-8") as log:
            return subprocess.call(cmd, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT)
    return subprocess.call(cmd, cwd=cwd, env=env)


def _find(folder, exts):
    hits = []
    for e in exts:
        hits += glob.glob(os.path.join(folder, f"*{e}"))
    hits = [h for h in hits if not os.path.basename(h).startswith("normalized_")]
    return sorted(hits)[0] if hits else None


# ─────────────────────────────────────────────────────────────
# Main flow
# ─────────────────────────────────────────────────────────────

def prepare_session(session_dir, video=None, audio=None, zip_path=None):
    os.makedirs(session_dir, exist_ok=True)
    for src in (video, audio):
        if src:
            dst = os.path.join(session_dir, os.path.basename(src))
            if os.path.abspath(src) != os.path.abspath(dst):
                shutil.copy2(src, dst)
    if zip_path:
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(session_dir)
    # Android uploads put frame_*.jpg at the top level; move them into frames/
    frames_dir = os.path.join(session_dir, "frames")
    loose = glob.glob(os.path.join(session_dir, "*.jpg"))
    if loose:
        os.makedirs(frames_dir, exist_ok=True)
        for f in loose:
            shutil.move(f, os.path.join(frames_dir, os.path.basename(f)))


def run_session(session_dir, faculty, subject, topics, grader="agents", log_path=None,
                motion_threshold=0.98, change_threshold=0.95) -> int:
    session_dir = os.path.abspath(session_dir)
    status = Status(session_dir)
    log_path = log_path or os.path.join(session_dir, "pipeline.log")
    frames_dir = os.path.join(session_dir, "frames")
    context_md = os.path.join(session_dir, "smartboard_context.md")

    # ── 1. Vision ──
    video = _find(session_dir, VIDEO_EXTS)
    has_frames = bool(glob.glob(os.path.join(frames_dir, "*.jpg")))
    if video or has_frames:
        status.stage("vision", "RUNNING", "Reading the smartboard (Qwen2.5-VL)")
        cmd = [_python_for("vision"), "run_vision_pipeline.py", "--frames-dir", frames_dir,
               "--output", context_md,
               "--motion-threshold", str(motion_threshold), "--change-threshold", str(change_threshold)]
        cmd += ["--video", video] if video else ["--frames-only"]
        rc = _run(cmd, VISION_DIR, env=_vision_env(), log_path=log_path)
        if rc == 0 and os.path.exists(context_md):
            status.stage("vision", "COMPLETE")
        else:
            status.stage("vision", "FAILED", error=f"exit code {rc}; see pipeline.log")
    else:
        status.stage("vision", "SKIPPED", error="no video or frames in the session")

    # ── 2. Audio ──
    audio = _find(session_dir, AUDIO_EXTS)
    if not audio and video:
        status.stage("audio", "RUNNING", "Extracting audio track (ffmpeg)")
        audio = os.path.join(session_dir, "audio.wav")
        rc = _run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-vn", "-ac", "1", "-ar", "16000", audio],
                  session_dir, log_path=log_path)
        if rc != 0:
            audio = None
    if audio:
        status.stage("audio", "RUNNING", "Transcribing the lecture (Whisper)")
        rc = _run([_python_for("audio"), "main.py", "--session-dir", session_dir], AUDIO_DIR,
                  env=_venv_cuda_env(AUDIO_DIR), log_path=log_path)
        if rc == 0 and os.path.exists(os.path.join(session_dir, "transcript.json")):
            status.stage("audio", "COMPLETE")
        else:
            status.stage("audio", "FAILED", error=f"exit code {rc}; see pipeline.log")
    else:
        status.stage("audio", "SKIPPED", error="no audio file (and no video to extract it from)")

    # ── 3. Reasoning ──
    if status.data["stages"]["vision"] != "COMPLETE" and status.data["stages"]["audio"] != "COMPLETE":
        status.stage("reasoning", "SKIPPED", error="neither vision nor audio produced output")
        status.finish("FAILED", "Nothing to evaluate")
        return 1

    status.stage("reasoning", "RUNNING", "Evaluating the lecture")
    py = _python_for("reasoning")
    if grader == "qwen":
        cmd = [py, "run_grader.py", "--session-dir", session_dir]
    else:
        cmd = [py, "-m", "app.run_session_eval", "--session-dir", session_dir,
               "--faculty", faculty, "--subject", subject]
        for t in topics:
            cmd += ["--topic", t]
    rc = _run(cmd, REASONING_DIR, log_path=log_path)
    if rc == 0 and os.path.exists(os.path.join(session_dir, "evaluation_report.json")):
        status.stage("reasoning", "COMPLETE")
        status.finish("COMPLETE", "Done")
        return 0
    status.stage("reasoning", "FAILED", error=f"exit code {rc}; see pipeline.log")
    status.finish("FAILED", "Evaluation failed")
    return 1


def main():
    p = argparse.ArgumentParser(description="Run vision → audio → reasoning on one lecture session")
    p.add_argument("--session-dir", required=True, help="Folder for this session's inputs and outputs")
    p.add_argument("--video", help="Lecture video to copy into the session")
    p.add_argument("--audio", help="Audio file to copy into the session")
    p.add_argument("--zip", dest="zip_path", help="Android upload .zip to extract into the session")
    p.add_argument("--faculty", default="Unknown Faculty")
    p.add_argument("--subject", default="Unknown Subject")
    p.add_argument("--topic", action="append", default=[], help="Expected syllabus topic (repeatable)")
    p.add_argument("--grader", choices=["agents", "qwen"], default="agents",
                   help="agents = 7-agent LangGraph on Ollama (default); qwen = single Qwen2.5-7B grader")
    p.add_argument("--motion-threshold", type=float, default=0.98)
    p.add_argument("--change-threshold", type=float, default=0.95)
    a = p.parse_args()

    prepare_session(a.session_dir, a.video, a.audio, a.zip_path)
    rc = run_session(a.session_dir, a.faculty, a.subject, a.topic, grader=a.grader,
                     motion_threshold=a.motion_threshold, change_threshold=a.change_threshold)
    sys.exit(rc)


if __name__ == "__main__":
    main()
