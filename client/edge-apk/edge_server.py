"""
Edge Smartboard AI — Bridge Backend Server
==========================================
The server the Android edge-apk talks to. It receives classroom uploads, runs the real
BoardSYNC pipeline on them (server/orchestrator/run_session.py: vision → audio → reasoning)
and serves the resulting reports back to the app.

Run with:   python edge_server.py            (listens on 0.0.0.0:8000)
Env vars:   EDGE_PORT=8000                   port (8100-8102 belong to the AI pipelines)
            EDGE_SESSIONS_DIR=./sessions     where uploads and results are stored
            EDGE_ORCHESTRATOR=<path>         run_session.py (auto-detected in this repo)
            EDGE_RUN_PIPELINE=0              store uploads without processing them

Default credentials (development only — change before real use):
  admin@edge.school   / admin123
  admin@school.edu    / admin123
  teacher@edge.school / teacher123
"""

from fastapi import FastAPI, HTTPException, Depends, Header, UploadFile, File as FastAPIFile, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
import uvicorn, datetime, secrets, hashlib, json, os, sys, shutil, subprocess, threading, zipfile, shlex

app = FastAPI(title="Edge Smartboard AI Backend", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.getenv("EDGE_PORT", "8000"))
SESSIONS_DIR = os.path.abspath(os.getenv("EDGE_SESSIONS_DIR", os.path.join(HERE, "sessions")))
ORCHESTRATOR = os.getenv(
    "EDGE_ORCHESTRATOR",
    os.path.abspath(os.path.join(HERE, "..", "..", "server", "orchestrator", "run_session.py")),
)
RUN_PIPELINE = os.getenv("EDGE_RUN_PIPELINE", "1") != "0"
DB_FILE = os.path.join(SESSIONS_DIR, "sessions_db.json")
os.makedirs(SESSIONS_DIR, exist_ok=True)

# ── Users / tokens ───────────────────────────────────────────────
# Tokens are saved to disk: the app stays logged in, so if they lived only in memory every
# request after a server restart failed with 401 while the app still looked logged in.
TOKENS_FILE = os.path.join(SESSIONS_DIR, "tokens.json")


def _load_tokens() -> dict:
    try:
        with open(TOKENS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


TOKENS: dict[str, dict] = _load_tokens()


def _save_tokens():
    tmp = TOKENS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(TOKENS, f)
    os.replace(tmp, TOKENS_FILE)


def hash_pw(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()


USERS = {
    "admin@edge.school": {
        "id": "usr-001", "name": "Admin User", "email": "admin@edge.school",
        "school": "Edge Academy", "role": "admin", "hashed_password": hash_pw("admin123"),
    },
    "admin@school.edu": {
        "id": "usr-003", "name": "Admin User", "email": "admin@school.edu",
        "school": "Edge Academy", "role": "admin", "hashed_password": hash_pw("admin123"),
    },
    "teacher@edge.school": {
        "id": "usr-002", "name": "Dr. Smith", "email": "teacher@edge.school",
        "school": "Edge Academy", "role": "teacher", "hashed_password": hash_pw("teacher123"),
    },
}

# ── Sessions, persisted to disk so a restart keeps them ─────────
_db_lock = threading.Lock()


def _load_db() -> list:
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []


SESSIONS_DB: list[dict] = _load_db()


def _save_db():
    with _db_lock:
        tmp = DB_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(SESSIONS_DB, f, indent=2)
        os.replace(tmp, DB_FILE)


def _find_session(session_id: str) -> Optional[dict]:
    for s in SESSIONS_DB:
        if s["sessionId"] == session_id:
            return s
    return None


def _recover_interrupted():
    """Sessions left PROCESSING by a previous run of this server can no longer finish."""
    changed = False
    for s in SESSIONS_DB:
        if s.get("status") == "PROCESSING":
            done = os.path.exists(os.path.join(SESSIONS_DIR, s["sessionId"], "evaluation_report.json"))
            s["status"] = "COMPLETED" if done else "FAILED"
            changed = True
    if changed:
        _save_db()


def _now_ms() -> int:
    return int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000)


def get_current_user(authorization: str = Header(...)):
    token = authorization.replace("Bearer ", "").strip()
    if token not in TOKENS:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return TOKENS[token]


# ── Pipeline runner ──────────────────────────────────────────────

def _session_dir(session_id: str) -> str:
    return os.path.join(SESSIONS_DIR, session_id)


def _read_json(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _run_pipeline(session_id: str):
    """Runs the orchestrator for one session in a background thread and updates its status."""
    s = _find_session(session_id)
    if s is None:
        return
    sdir = _session_dir(session_id)
    cmd = [sys.executable, ORCHESTRATOR, "--session-dir", sdir,
           "--faculty", s.get("teacherName") or "Unknown Faculty",
           "--subject", s.get("subject") or "Unknown Subject"]
    print(f"[PIPELINE] {session_id}: {' '.join(shlex.quote(c) for c in cmd)}")
    try:
        with open(os.path.join(sdir, "orchestrator.log"), "a", encoding="utf-8") as log:
            rc = subprocess.call(cmd, stdout=log, stderr=subprocess.STDOUT)
    except Exception as exc:
        print(f"[PIPELINE] {session_id}: could not start orchestrator: {exc}")
        rc = -1
    report = _build_report(session_id)
    s["status"] = "COMPLETED" if (rc == 0 and report) else "FAILED"
    s["score"] = report["overallScore"] if report else None
    _save_db()
    print(f"[PIPELINE] {session_id}: finished with status {s['status']}")


def _start_pipeline(session_id: str):
    if not RUN_PIPELINE:
        return
    if not os.path.exists(ORCHESTRATOR):
        print(f"[PIPELINE] Orchestrator not found at {ORCHESTRATOR}; upload stored but not processed.")
        return
    threading.Thread(target=_run_pipeline, args=(session_id,), daemon=True).start()


def _register_session(session_id: str, teacher_name: str, subject: str, **extra) -> dict:
    entry = {
        "sessionId": session_id,
        "teacherName": teacher_name,
        "subject": subject,
        "classRoom": extra.pop("classRoom", ""),
        "department": extra.pop("department", ""),
        "date": _now_ms(),
        "durationSeconds": extra.pop("durationSeconds", 0),
        "imageCount": extra.pop("imageCount", 0),
        "status": "PROCESSING" if RUN_PIPELINE else "UPLOADED",
        "score": None,
    }
    entry.update(extra)
    SESSIONS_DB.append(entry)
    _save_db()
    return entry


# ── Reports: map the pipeline's evaluation_report.json to the app's Report model ──

def _pct(v) -> float:
    """Agents return scores either 0-10 or 0-100; normalise to 0-100."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return 0.0
    if v <= 10:
        v *= 10
    return round(max(0.0, min(100.0, v)), 1)


def _build_report(session_id: str) -> Optional[dict]:
    ev = _read_json(os.path.join(_session_dir(session_id), "evaluation_report.json"))
    if not ev:
        return None

    if "report" in ev:   # 7-agent LangGraph output (app/run_session_eval.py)
        rep = ev.get("report") or {}
        cur = ev.get("curriculum") or {}
        ped = ev.get("pedagogy") or {}
        coverage = _pct(cur.get("coverage_percentage"))
        clarity = _pct(ped.get("clarity_score"))
        flow = _pct(ped.get("flow_score"))
        examples = _pct(ped.get("example_score"))
        nonzero = [x for x in (coverage, clarity, flow, examples) if x > 0]
        overall = round(sum(nonzero) / len(nonzero), 1) if nonzero else 0.0
        return {
            "sessionId": session_id,
            "overallScore": overall,
            "lessonCoverage": coverage,
            "studentEngagement": 0.0,      # engagement agent gives text, not a number
            "speakingTime": 0.0,
            "boardUsage": 0.0,
            "visualTeachingScore": examples,
            "voiceClarity": clarity,
            "curriculumAlignment": coverage,
            "strengths": rep.get("strengths", []),
            "weaknesses": rep.get("areas_for_improvement", []),
            "recommendations": rep.get("recommendations", []),
            "executiveSummary": rep.get("executive_summary", ""),
            "finalVerdict": rep.get("final_verdict", ""),
        }

    # single-model grader output (run_grader.py)
    overall = _pct(ev.get("overall_score"))
    return {
        "sessionId": session_id,
        "overallScore": overall,
        "lessonCoverage": 0.0, "studentEngagement": 0.0, "speakingTime": 0.0, "boardUsage": 0.0,
        "visualTeachingScore": 0.0, "voiceClarity": 0.0, "curriculumAlignment": 0.0,
        "strengths": ev.get("strengths", []),
        "weaknesses": ev.get("areas_for_improvement", []),
        "recommendations": [],
        "executiveSummary": ev.get("topic_alignment", ""),
        "finalVerdict": "",
    }


_recover_interrupted()
for _s in SESSIONS_DB:              # fill in scores for sessions that finished while we were down
    if _s.get("status") == "COMPLETED" and _s.get("score") is None:
        _r = _build_report(_s["sessionId"])
        _s["score"] = _r["overallScore"] if _r else None


# ── Request models ───────────────────────────────────────────────
class LoginRequest(BaseModel):
    email: str
    password: str


# ── Auth ─────────────────────────────────────────────────────────
@app.post("/login")
@app.post("/api/v1/auth/login")          # path the Android app uses
def login(body: LoginRequest):
    user = USERS.get(body.email)
    if not user or user["hashed_password"] != hash_pw(body.password):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token = secrets.token_hex(32)
    TOKENS[token] = {k: v for k, v in user.items() if k != "hashed_password"}
    _save_tokens()
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {k: user[k] for k in ("id", "name", "email", "school", "role")},
    }


# ── Status (real numbers where the machine can provide them) ─────
def _gpu_stats():
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits"],
            timeout=3, text=True,
        ).strip().splitlines()[0]
        util, mem = [x.strip() for x in out.split(",")]
        return float(util), int(float(mem))
    except Exception:
        return 0.0, 0


def _cpu_percent() -> float:
    try:
        load1 = os.getloadavg()[0]
        return round(min(100.0, load1 / (os.cpu_count() or 1) * 100), 1)
    except Exception:
        return 0.0


@app.get("/status")
def get_status(user=Depends(get_current_user)):
    gpu, gpu_mem = _gpu_stats()
    processing = sum(1 for s in SESSIONS_DB if s["status"] == "PROCESSING")
    failed = sum(1 for s in SESSIONS_DB if s["status"] == "FAILED")
    return {
        "cpuPercent": _cpu_percent(),
        "gpuPercent": gpu,
        "gpuMemoryMb": gpu_mem,
        "queues": [
            {"name": "Pipeline Queue", "length": processing,
             "status": "PROCESSING" if processing else "IDLE", "latencyMs": 0},
            {"name": "Failed Sessions", "length": failed,
             "status": "FAILED" if failed else "IDLE", "latencyMs": 0},
        ],
    }


# ── Dashboard (computed from stored sessions) ────────────────────
@app.get("/dashboard")
def get_dashboard(user=Depends(get_current_user)):
    gpu, _ = _gpu_stats()
    today = datetime.datetime.now(datetime.timezone.utc).date()
    scores = [s["score"] for s in SESSIONS_DB if s.get("score") is not None]

    def day_of(s):
        return datetime.datetime.fromtimestamp(s["date"] / 1000, datetime.timezone.utc).date()

    weekly = []
    for back in range(6, -1, -1):
        d = today - datetime.timedelta(days=back)
        day_scores = [s["score"] for s in SESSIONS_DB if s.get("score") is not None and day_of(s) == d]
        weekly.append(round(sum(day_scores) / len(day_scores), 1) if day_scores else 0.0)

    by_dept: dict[str, list] = {}
    for s in SESSIONS_DB:
        if s.get("score") is not None:
            by_dept.setdefault(s.get("department") or s.get("subject") or "General", []).append(s["score"])

    storage = 0
    for root, _dirs, files in os.walk(SESSIONS_DIR):
        for f in files:
            try:
                storage += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass

    done = [s for s in SESSIONS_DB if s["status"] in ("COMPLETED", "FAILED")]
    ok = [s for s in done if s["status"] == "COMPLETED"]
    return {
        "totalSessions": len(SESSIONS_DB),
        "todaySessions": sum(1 for s in SESSIONS_DB if day_of(s) == today),
        "avgTeachingScore": round(sum(scores) / len(scores), 1) if scores else 0.0,
        "gpuUtilization": gpu,
        "cpuUtilization": _cpu_percent(),
        "storageUsedGb": round(storage / 1024 ** 3, 2),
        "uploadSuccessRate": round(len(ok) / len(done) * 100, 1) if done else 0.0,
        "weeklyData": weekly,
        "monthlyData": [],
        "departmentData": {k: round(sum(v) / len(v), 1) for k, v in by_dept.items()},
    }


# ── Sessions ─────────────────────────────────────────────────────
@app.get("/session")
def list_sessions(user=Depends(get_current_user)):
    return SESSIONS_DB


@app.get("/session/{session_id}")
def get_session(session_id: str, user=Depends(get_current_user)):
    s = _find_session(session_id)
    if s is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return s


@app.get("/session/{session_id}/progress")
def get_session_progress(session_id: str, user=Depends(get_current_user)):
    """Stage-by-stage progress written by the orchestrator (status.json)."""
    if _find_session(session_id) is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return _read_json(os.path.join(_session_dir(session_id), "status.json")) or {"status": "QUEUED"}


# ── Uploads ──────────────────────────────────────────────────────
def _save_upload(upload: UploadFile, dest: str):
    with open(dest, "wb") as f:
        shutil.copyfileobj(upload.file, f)


@app.post("/api/v1/sessions/upload")     # used by the app's background UploadWorker
async def upload_session_zip(
    file: UploadFile = FastAPIFile(...),
    session_id: str = Form(None),
    metadata: str = Form("{}"),
    user=Depends(get_current_user),
):
    """Receives the capture .zip (frame_*.jpg + audio.wav) and starts the pipeline on it."""
    sid = session_id or f"SID-{secrets.token_hex(4).upper()}"
    if _find_session(sid):
        sid = f"{sid}-{secrets.token_hex(2).upper()}"
    try:
        meta = json.loads(metadata or "{}")
    except json.JSONDecodeError:
        meta = {}

    sdir = _session_dir(sid)
    os.makedirs(sdir, exist_ok=True)
    zip_path = os.path.join(sdir, "upload.zip")
    _save_upload(file, zip_path)

    frames = 0
    try:
        with zipfile.ZipFile(zip_path) as zf:
            for member in zf.namelist():
                name = os.path.basename(member)
                if not name or name.startswith("."):
                    continue
                target = os.path.join(sdir, "frames", name) if name.lower().endswith(".jpg") else os.path.join(sdir, name)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with zf.open(member) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                frames += name.lower().endswith(".jpg")
        os.remove(zip_path)
    except zipfile.BadZipFile:
        shutil.rmtree(sdir, ignore_errors=True)
        raise HTTPException(status_code=400, detail="Uploaded file is not a valid .zip")

    with open(os.path.join(sdir, "metadata.json"), "w", encoding="utf-8") as mf:
        json.dump({"sessionId": sid, "uploadedBy": user["name"], "metadata": meta}, mf, indent=2)

    _register_session(sid, meta.get("teacherName") or user["name"], meta.get("subject") or "General",
                      imageCount=frames)
    _start_pipeline(sid)
    print(f"[UPLOAD] {sid}: {frames} frames stored in {sdir}")
    return {"success": True, "sessionId": sid, "message": "Upload received. Processing started."}


@app.post("/capture/upload")             # older single-file upload path, kept for compatibility
async def upload_session(file: UploadFile = FastAPIFile(None), user=Depends(get_current_user)):
    sid = f"SID-{secrets.token_hex(4).upper()}"
    sdir = _session_dir(sid)
    os.makedirs(sdir, exist_ok=True)
    if file and file.filename:
        name = os.path.basename(file.filename)
        dest = os.path.join(sdir, name)
        _save_upload(file, dest)
        if name.lower().endswith(".zip"):
            with zipfile.ZipFile(dest) as zf:
                zf.extractall(sdir)
            os.remove(dest)
    _register_session(sid, user["name"], "General")
    _start_pipeline(sid)
    return {"success": True, "sessionId": sid, "message": "Upload received. Processing started."}


@app.post("/teacher/upload")
async def upload_teacher_session(
    video:          UploadFile = FastAPIFile(...),
    frames:         List[UploadFile] = FastAPIFile(default=[]),
    audio:          Optional[UploadFile] = FastAPIFile(default=None),
    teacher_id:     str = Form(...),
    teacher_name:   str = Form(...),
    subject:        str = Form(...),
    duration_ms:    str = Form("0"),
    frame_count:    str = Form("0"),
    file_size_bytes: str = Form("0"),
    user=Depends(get_current_user),
):
    sid = f"TS-{secrets.token_hex(4).upper()}"
    sdir = _session_dir(sid)
    os.makedirs(os.path.join(sdir, "frames"), exist_ok=True)

    _save_upload(video, os.path.join(sdir, os.path.basename(video.filename or "video.mp4")))
    for i, fr in enumerate(frames):
        _save_upload(fr, os.path.join(sdir, "frames", os.path.basename(fr.filename or f"frame_{i:05d}.jpg")))
    audio_saved = False
    if audio and audio.filename:
        _save_upload(audio, os.path.join(sdir, os.path.basename(audio.filename)))
        audio_saved = True

    with open(os.path.join(sdir, "metadata.json"), "w", encoding="utf-8") as mf:
        json.dump({
            "sessionId": sid, "teacherId": teacher_id, "teacherName": teacher_name, "subject": subject,
            "uploadedBy": user["name"], "durationMs": int(duration_ms or 0),
            "framesReceived": len(frames), "audioIncluded": audio_saved,
            "fileSizeBytes": int(file_size_bytes or 0),
        }, mf, indent=2)

    _register_session(sid, teacher_name, subject, teacherId=teacher_id,
                      durationSeconds=int(duration_ms or 0) // 1000, imageCount=len(frames))
    _start_pipeline(sid)
    return {
        "success": True,
        "sessionId": sid,
        "teacherId": teacher_id,
        "framesReceived": len(frames),
        "audioReceived": audio_saved,
        "message": f"Received video, {len(frames)} frames {'+ audio' if audio_saved else '(no audio)'}. AI analysis started.",
    }


# ── Reports ──────────────────────────────────────────────────────
@app.get("/reports")
def list_reports(user=Depends(get_current_user)):
    return [r for r in (_build_report(s["sessionId"]) for s in SESSIONS_DB) if r]


@app.get("/reports/{session_id}")
def get_report(session_id: str, user=Depends(get_current_user)):
    s = _find_session(session_id)
    if s is None:
        raise HTTPException(status_code=404, detail="Session not found")
    report = _build_report(session_id)
    if report is None:
        detail = "Report not ready yet — the pipeline is still running." if s["status"] == "PROCESSING" \
            else f"No report for this session (status: {s['status']})."
        raise HTTPException(status_code=404, detail=detail)
    return report


# ── History ──────────────────────────────────────────────────────
@app.get("/history")
def get_history(page: int = 0, limit: int = 20, user=Depends(get_current_user)):
    ordered = sorted(SESSIONS_DB, key=lambda s: s["date"], reverse=True)
    chunk = ordered[page * limit:(page + 1) * limit]
    return [{"session": s, "report": _build_report(s["sessionId"])} for s in chunk]


# ── Live view: latest board text and speech the pipeline has produced ──
@app.get("/live/{session_id}")
def get_live_frame(session_id: str, user=Depends(get_current_user)):
    if _find_session(session_id) is None:
        raise HTTPException(status_code=404, detail="Session not found")
    sdir = _session_dir(session_id)
    tr = _read_json(os.path.join(sdir, "transcript.json")) or {}
    utterances = tr.get("utterances") or []
    last = utterances[-1] if utterances else {}

    board = ""
    try:
        with open(os.path.join(sdir, "smartboard_context.md"), encoding="utf-8") as f:
            board = f.read()
    except OSError:
        pass
    last_board = board.split("## Timestamp:")[-1].strip() if board else ""

    status = _read_json(os.path.join(sdir, "status.json")) or {}
    stages = status.get("stages", {})
    agent = "REPORT_WRITER" if stages.get("reasoning") == "COMPLETE" else \
            "PEDAGOGY" if stages.get("reasoning") == "RUNNING" else \
            "CONTENT_GRADER" if stages.get("vision") == "RUNNING" else "RETRIEVER"
    return {
        "frameIndex": board.count("## Timestamp:"),
        "transcript": last.get("text", ""),
        "speakerLabel": "Teacher" if last else "",
        "detectedText": last_board[:500],
        "visualContext": status.get("stage", ""),
        "diagramDetected": "diagram" in board.lower(),
        "mathDetected": "$" in board,
        "chartDetected": "chart" in board.lower(),
        "whiteboardDetected": bool(board),
        "currentAgent": agent,
    }


# ── Health check ─────────────────────────────────────────────────
@app.get("/")
def root():
    return {"status": "ok", "app": "Edge Smartboard AI", "version": "2.0.0",
            "pipeline": "enabled" if (RUN_PIPELINE and os.path.exists(ORCHESTRATOR)) else "disabled"}


if __name__ == "__main__":
    print("\n" + "=" * 55)
    print("  Edge Smartboard AI — Backend Server")
    print("=" * 55)
    print(f"  URL:      http://0.0.0.0:{PORT}/   (use this machine's LAN IP in the app)")
    print(f"  Docs:     http://localhost:{PORT}/docs")
    print(f"  Sessions: {SESSIONS_DIR}")
    print(f"  Pipeline: {'ON -> ' + ORCHESTRATOR if RUN_PIPELINE else 'OFF (EDGE_RUN_PIPELINE=0)'}")
    print("  Dev logins: admin@edge.school/admin123, teacher@edge.school/teacher123")
    print("=" * 55 + "\n")
    uvicorn.run(app, host="0.0.0.0", port=PORT, reload=False)
