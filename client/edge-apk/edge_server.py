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

Accounts are stored in sessions/users.json (PBKDF2-hashed passwords). On first start it is filled
with these development accounts — change their passwords (app: Settings, or the Admin screen) or
delete them once real accounts exist:
  admin@edge.school   / admin123
  admin@school.edu    / admin123
  teacher@edge.school / teacher123
Admins manage accounts in the app's Admin screen (or POST/DELETE /api/v1/users).
"""

from fastapi import FastAPI, HTTPException, Depends, Header, UploadFile, File as FastAPIFile, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel
from typing import List, Optional
import uvicorn, datetime, secrets, hashlib, json, os, sys, shutil, subprocess, threading, zipfile, shlex, socket, time
from fastapi import Request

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


USERS_FILE = os.path.join(SESSIONS_DIR, "users.json")
NOTIF_STATE_FILE = os.path.join(SESSIONS_DIR, "notifications_read.json")
_users_lock = threading.Lock()


def hash_pw(pw: str, salt: Optional[str] = None) -> str:
    """PBKDF2-SHA256 with a per-user salt, stored as pbkdf2$<iterations>$<salt>$<hash>."""
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 200_000).hex()
    return f"pbkdf2$200000${salt}${digest}"


def check_pw(pw: str, stored: str) -> bool:
    if stored.startswith("pbkdf2$"):
        _, iters, salt, digest = stored.split("$", 3)
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), int(iters)).hex()
        return secrets.compare_digest(calc, digest)
    return secrets.compare_digest(hashlib.sha256(pw.encode()).hexdigest(), stored)   # older plain SHA-256


def _public_user(u: dict) -> dict:
    return {k: u.get(k, "") for k in ("id", "name", "email", "school", "role", "department", "subject")}


def _default_users() -> dict:
    seed = [
        ("usr-001", "Admin User", "admin@edge.school", "admin", "admin123", "", ""),
        ("usr-003", "Admin User", "admin@school.edu", "admin", "admin123", "", ""),
        ("usr-002", "Dr. Smith", "teacher@edge.school", "teacher", "teacher123", "Science", "Physics"),
    ]
    return {email: {"id": uid, "name": name, "email": email, "school": "Edge Academy", "role": role,
                    "department": dept, "subject": subj, "hashed_password": hash_pw(pw)}
            for uid, name, email, role, pw, dept, subj in seed}


def _load_users() -> dict:
    if os.path.exists(USERS_FILE):
        try:
            with open(USERS_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            print(f"[USERS] could not read {USERS_FILE}: {exc}; using the default accounts")
    return _default_users()


def _save_users():
    with _users_lock:
        tmp = USERS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(USERS, f, indent=2)
        os.replace(tmp, USERS_FILE)


USERS: dict[str, dict] = _load_users()
if not os.path.exists(USERS_FILE):
    _save_users()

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
    user = TOKENS[token]
    if user.get("email") not in USERS:          # account was deleted
        TOKENS.pop(token, None)
        _save_tokens()
        raise HTTPException(status_code=401, detail="Account no longer exists")
    return user


def require_admin(user=Depends(get_current_user)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admins only")
    return user


def _visible(user: dict) -> list:
    """Admins see every session; a teacher sees the sessions they recorded or that are filed under their name."""
    if user.get("role") == "admin":
        return SESSIONS_DB
    return [s for s in SESSIONS_DB
            if s.get("uploadedBy") == user.get("email") or s.get("teacherName") == user.get("name")]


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
    if s.get("topic"):
        cmd += ["--topic", s["topic"]]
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
    s["finishedAt"] = _now_ms()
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


def _speaking_time_pct(session_id: str) -> float:
    """Share of the lecture the teacher was speaking, from the transcript's utterance times."""
    tr = _read_json(os.path.join(_session_dir(session_id), "transcript.json")) or {}
    spoken, last_end = 0.0, 0.0
    for u in tr.get("utterances") or []:
        try:
            start, end = float(u.get("start", 0)), float(u.get("end", 0))
        except (TypeError, ValueError):
            continue
        if end > start:
            spoken += end - start
            last_end = max(last_end, end)
    s = _find_session(session_id) or {}
    total = max(float(s.get("durationSeconds") or 0), last_end)
    return round(min(100.0, spoken / total * 100), 1) if total > 0 else 0.0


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
            "lessonFlow": flow,
            "studentEngagement": 0.0,      # engagement agent gives text, not a number (app hides 0 = not measured)
            "speakingTime": _speaking_time_pct(session_id),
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
        "lessonCoverage": 0.0, "lessonFlow": 0.0, "studentEngagement": 0.0, "speakingTime": _speaking_time_pct(session_id), "boardUsage": 0.0,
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


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


class CreateUserRequest(BaseModel):
    name: str
    email: str
    password: str
    role: str = "teacher"
    department: Optional[str] = ""
    subject: Optional[str] = ""
    school: Optional[str] = ""


# ── Auth ─────────────────────────────────────────────────────────
@app.post("/login")
@app.post("/api/v1/auth/login")          # path the Android app uses
def login(body: LoginRequest):
    user = USERS.get(body.email.strip().lower()) or USERS.get(body.email)
    if not user or not check_pw(body.password, user["hashed_password"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user["hashed_password"].startswith("pbkdf2$"):      # upgrade an old hash on login
        user["hashed_password"] = hash_pw(body.password)
        _save_users()

    token = secrets.token_hex(32)
    TOKENS[token] = _public_user(user)
    _save_tokens()
    return {"access_token": token, "token_type": "bearer", "user": _public_user(user)}


@app.post("/api/v1/auth/logout")
def logout(authorization: str = Header(...)):
    TOKENS.pop(authorization.replace("Bearer ", "").strip(), None)
    _save_tokens()
    return {"success": True}


@app.get("/api/v1/auth/me")
def me(user=Depends(get_current_user)):
    return _public_user(USERS[user["email"]])


@app.post("/api/v1/auth/change-password")
def change_password(body: ChangePasswordRequest, user=Depends(get_current_user)):
    account = USERS[user["email"]]
    if not check_pw(body.old_password, account["hashed_password"]):
        raise HTTPException(status_code=400, detail="Current password is wrong")
    if len(body.new_password) < 6:
        raise HTTPException(status_code=400, detail="New password must be at least 6 characters")
    account["hashed_password"] = hash_pw(body.new_password)
    _save_users()
    return {"success": True, "message": "Password changed"}


# ── Accounts (admin) ─────────────────────────────────────────────
@app.get("/api/v1/users")
def list_users(user=Depends(require_admin)):
    return sorted((_public_user(u) for u in USERS.values()), key=lambda u: (u["role"], u["name"]))


@app.post("/api/v1/users")
def create_user(body: CreateUserRequest, user=Depends(require_admin)):
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Enter a valid email")
    if email in USERS:
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    if body.role not in ("teacher", "admin"):
        raise HTTPException(status_code=400, detail="Role must be teacher or admin")
    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
    if not body.name.strip():
        raise HTTPException(status_code=400, detail="Enter a name")
    USERS[email] = {
        "id": f"usr-{secrets.token_hex(3)}", "name": body.name.strip(), "email": email,
        "school": body.school or user.get("school", ""), "role": body.role,
        "department": body.department or "", "subject": body.subject or "",
        "hashed_password": hash_pw(body.password),
    }
    _save_users()
    return _public_user(USERS[email])


@app.delete("/api/v1/users/{email}")
def delete_user(email: str, user=Depends(require_admin)):
    email = email.strip().lower()
    if email == user["email"]:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    if email not in USERS:
        raise HTTPException(status_code=404, detail="No such account")
    if USERS[email]["role"] == "admin" and sum(u["role"] == "admin" for u in USERS.values()) <= 1:
        raise HTTPException(status_code=400, detail="Cannot delete the last admin")
    del USERS[email]
    _save_users()
    for tok in [t for t, u in TOKENS.items() if u.get("email") == email]:
        TOKENS.pop(tok, None)
    _save_tokens()
    return {"success": True}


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
    SESSIONS = _visible(user)
    gpu, _ = _gpu_stats()
    today = datetime.datetime.now(datetime.timezone.utc).date()
    scores = [s["score"] for s in SESSIONS if s.get("score") is not None]

    def day_of(s):
        return datetime.datetime.fromtimestamp(s["date"] / 1000, datetime.timezone.utc).date()

    weekly = []
    for back in range(6, -1, -1):
        d = today - datetime.timedelta(days=back)
        day_scores = [s["score"] for s in SESSIONS if s.get("score") is not None and day_of(s) == d]
        weekly.append(round(sum(day_scores) / len(day_scores), 1) if day_scores else 0.0)

    monthly = []                      # last 6 months: (label, average score)
    y, mth = today.year, today.month
    for back in range(5, -1, -1):
        yy, mm = y, mth - back
        while mm <= 0:
            mm += 12
            yy -= 1
        sc = [s["score"] for s in SESSIONS if s.get("score") is not None
              and day_of(s).year == yy and day_of(s).month == mm]
        monthly.append((datetime.date(yy, mm, 1).strftime("%b"), round(sum(sc) / len(sc), 1) if sc else 0.0))

    by_dept: dict[str, list] = {}
    for s in SESSIONS:
        if s.get("score") is not None:
            by_dept.setdefault(s.get("department") or s.get("subject") or "General", []).append(s["score"])

    storage = 0
    for root, _dirs, files in os.walk(SESSIONS_DIR):
        for f in files:
            try:
                storage += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass

    done = [s for s in SESSIONS if s["status"] in ("COMPLETED", "FAILED")]
    ok = [s for s in done if s["status"] == "COMPLETED"]
    return {
        "totalSessions": len(SESSIONS),
        "todaySessions": sum(1 for s in SESSIONS if day_of(s) == today),
        "avgTeachingScore": round(sum(scores) / len(scores), 1) if scores else 0.0,
        "gpuUtilization": gpu,
        "cpuUtilization": _cpu_percent(),
        "storageUsedGb": round(storage / 1024 ** 3, 2),
        "uploadSuccessRate": round(len(ok) / len(done) * 100, 1) if done else 0.0,
        "weeklyData": weekly,
        "monthlyData": [m[1] for m in monthly],
        "monthlyLabels": [m[0] for m in monthly],
        "departmentData": {k: round(sum(v) / len(v), 1) for k, v in by_dept.items()},
    }


# ── Sessions ─────────────────────────────────────────────────────
@app.get("/session")
def list_sessions(user=Depends(get_current_user)):
    return sorted(_visible(user), key=lambda s: s["date"], reverse=True)


@app.get("/session/{session_id}")
def get_session(session_id: str, user=Depends(get_current_user)):
    s = _find_session(session_id)
    if s is None or s not in _visible(user):
        raise HTTPException(status_code=404, detail="Session not found")
    return s


@app.get("/session/{session_id}/progress")
def get_session_progress(session_id: str, user=Depends(get_current_user)):
    """Stage-by-stage progress written by the orchestrator (status.json)."""
    if _find_session(session_id) is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return _read_json(os.path.join(_session_dir(session_id), "status.json")) or {"status": "QUEUED"}


@app.post("/session/{session_id}/reprocess")
def reprocess_session(session_id: str, user=Depends(get_current_user)):
    """Runs the AI pipeline again on a stored lecture (e.g. after fixing the GPU setup)."""
    s = _find_session(session_id)
    if s is None or s not in _visible(user):
        raise HTTPException(status_code=404, detail="Session not found")
    if s["status"] == "PROCESSING":
        raise HTTPException(status_code=409, detail="This lecture is still being analysed")
    sdir = _session_dir(session_id)
    for name in ("status.json", "evaluation_report.json", "transcript.json", "transcript.md",
                 "smartboard_context.md", "normalized_audio.wav"):
        try:
            os.remove(os.path.join(sdir, name))
        except OSError:
            pass
    s["status"], s["score"] = "PROCESSING", None
    s.pop("finishedAt", None)
    _save_db()
    _start_pipeline(session_id)
    return {"success": True, "message": "Analysis restarted"}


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

    def _int(v):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return 0

    has_audio = any(os.path.exists(os.path.join(sdir, n)) for n in ("audio.wav", "audio.m4a", "audio.mp3"))
    _register_session(sid, (meta.get("teacherName") or "").strip() or user["name"],
                      (meta.get("subject") or "").strip() or "General",
                      classRoom=meta.get("classRoom") or "", department=meta.get("department") or "",
                      topic=meta.get("topic") or "", durationSeconds=_int(meta.get("durationSeconds")),
                      source=meta.get("source") or "edge_smartboard", hasAudio=has_audio,
                      uploadedBy=user["email"], imageCount=frames)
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
    _register_session(sid, user["name"], "General", uploadedBy=user["email"])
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

    _register_session(sid, teacher_name, subject, uploadedBy=user["email"], teacherId=teacher_id,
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
    ordered = sorted(_visible(user), key=lambda s: s["date"], reverse=True)
    return [r for r in (_build_report(s["sessionId"]) for s in ordered) if r]


@app.get("/reports/{session_id}")
def get_report(session_id: str, user=Depends(get_current_user)):
    s = _find_session(session_id)
    if s is None or s not in _visible(user):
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
    ordered = sorted(_visible(user), key=lambda s: s["date"], reverse=True)
    chunk = ordered[page * limit:(page + 1) * limit]
    return [{"session": s, "report": _build_report(s["sessionId"])} for s in chunk]


# ── Teachers: one profile per teacher, built from accounts and recorded sessions ──
@app.get("/teachers")
def list_teachers(user=Depends(get_current_user)):
    sessions = _visible(user)
    profiles: dict[str, dict] = {}

    def profile(name: str, acct: Optional[dict] = None) -> dict:
        key = name.strip().lower()
        if key not in profiles:
            profiles[key] = {
                "id": (acct or {}).get("id") or "t-" + hashlib.md5(key.encode()).hexdigest()[:8],
                "name": name.strip(), "email": (acct or {}).get("email", ""),
                "department": (acct or {}).get("department", ""), "subject": (acct or {}).get("subject", ""),
                "recordings": [],
            }
        return profiles[key]

    for acct in USERS.values():
        if acct["role"] == "teacher" and (user.get("role") == "admin" or acct["email"] == user.get("email")):
            profile(acct["name"], acct)
    for s in sessions:
        p = profile(s.get("teacherName") or "Unknown")
        p["subject"] = p["subject"] or s.get("subject", "")
        p["department"] = p["department"] or s.get("department", "")
        p["recordings"].append({
            "sessionId": s["sessionId"], "date": s["date"], "subject": s.get("subject", ""),
            "topic": s.get("topic", ""), "status": s["status"], "score": s.get("score"),
            "durationSeconds": s.get("durationSeconds", 0), "imageCount": s.get("imageCount", 0),
            "hasAudio": s.get("hasAudio", True),
        })

    out = []
    for p in profiles.values():
        p["recordings"].sort(key=lambda r: r["date"], reverse=True)
        scores = [r["score"] for r in p["recordings"] if r["score"] is not None]
        p["sessionCount"] = len(p["recordings"])
        p["avgScore"] = round(sum(scores) / len(scores), 1) if scores else None
        p["latestScore"] = scores[0] if scores else None
        p["trend"] = round(scores[0] - scores[1], 1) if len(scores) > 1 else 0.0
        out.append(p)
    return sorted(out, key=lambda p: p["name"].lower())


# ── Notifications: built from what happened to the sessions ─────
def _load_notif_state() -> dict:
    return _read_json(NOTIF_STATE_FILE) or {}


@app.get("/notifications")
def list_notifications(user=Depends(get_current_user)):
    last_read = _load_notif_state().get(user["email"], 0)
    items = []
    for s in _visible(user):
        sid, who = s["sessionId"], s.get("teacherName", "")
        items.append({"id": f"{sid}-up", "type": "UPLOAD_RECEIVED", "sessionId": sid,
                      "title": "Recording received",
                      "message": f"{who} · {s.get('subject', '')}: {s.get('imageCount', 0)} board frames"
                                 f"{' + audio' if s.get('hasAudio', True) else ''}. Analysis started.",
                      "timestamp": s["date"]})
        if s["status"] == "COMPLETED":
            score = s.get("score")
            items.append({"id": f"{sid}-done", "type": "REPORT_READY", "sessionId": sid,
                          "title": "Report ready",
                          "message": f"{who} · {s.get('subject', '')}: score {score:.0f}/100." if score is not None
                                     else f"{who} · {s.get('subject', '')}: the report is ready.",
                          "timestamp": s.get("finishedAt") or s["date"]})
            if score is not None and score < 50:
                items.append({"id": f"{sid}-low", "type": "LOW_CONFIDENCE", "sessionId": sid,
                              "title": "Low teaching score",
                              "message": f"{who} scored {score:.0f}/100 in {s.get('subject', '')}. Review the report.",
                              "timestamp": s.get("finishedAt") or s["date"]})
        elif s["status"] == "FAILED":
            items.append({"id": f"{sid}-fail", "type": "AI_FAILED", "sessionId": sid,
                          "title": "Analysis failed",
                          "message": f"{who} · {s.get('subject', '')}: the AI pipeline could not finish. "
                                     f"See orchestrator.log in the session folder on the server.",
                          "timestamp": s.get("finishedAt") or s["date"]})
    items.sort(key=lambda n: n["timestamp"], reverse=True)
    for n in items:
        n["isRead"] = n["timestamp"] <= last_read
    return items[:100]


@app.post("/notifications/read")
def mark_notifications_read(user=Depends(get_current_user)):
    state = _load_notif_state()
    state[user["email"]] = _now_ms()
    tmp = NOTIF_STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(tmp, NOTIF_STATE_FILE)
    return {"success": True}


# ── Live view: latest board text and speech the pipeline has produced ──
@app.get("/live/{session_id}")
def get_live_frame(session_id: str, user=Depends(get_current_user)):
    s = _find_session(session_id)
    if s is None or s not in _visible(user):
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


# ── Monitor page: live logs and full evaluation in a browser (http://<this PC>:8000/monitor) ──
LOG_DIR = os.path.abspath(os.getenv("EDGE_LOG_DIR", os.path.join(HERE, "..", "..", "server", "logs")))
MONITOR_HTML = os.path.join(HERE, "monitor.html")


def _tail(path: str, lines: int) -> str:
    """Last `lines` lines of a text file (reads only the end of big files)."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 400_000))
            data = f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(data.splitlines()[-lines:])


@app.get("/monitor")
def monitor_page():
    return FileResponse(MONITOR_HTML, media_type="text/html")


@app.get("/session/{session_id}/log", response_class=PlainTextResponse)
def session_log(session_id: str, lines: int = 400, user=Depends(get_current_user)):
    """The orchestrator's stage log followed by the pipelines' own output for this lecture."""
    s = _find_session(session_id)
    if s is None or s not in _visible(user):
        raise HTTPException(status_code=404, detail="Session not found")
    sdir = _session_dir(session_id)
    lines = max(10, min(lines, 5000))
    orch = _tail(os.path.join(sdir, "orchestrator.log"), 200)
    pipe = _tail(os.path.join(sdir, "pipeline.log"), lines)
    return f"===== stages (orchestrator.log) =====\n{orch}\n\n===== pipeline output (pipeline.log) =====\n{pipe}\n"


@app.get("/session/{session_id}/evaluation")
def session_evaluation(session_id: str, user=Depends(get_current_user)):
    """Everything the AI produced for a lecture: full agent outputs, transcript and board text."""
    s = _find_session(session_id)
    if s is None or s not in _visible(user):
        raise HTTPException(status_code=404, detail="Session not found")
    sdir = _session_dir(session_id)
    tr = _read_json(os.path.join(sdir, "transcript.json")) or {}
    try:
        with open(os.path.join(sdir, "smartboard_context.md"), encoding="utf-8") as f:
            board = f.read()
    except OSError:
        board = ""
    frames_dir = os.path.join(sdir, "frames")
    n_frames = len(_frame_files(session_id))
    utts = tr.get("utterances") or []
    duration = float(s.get("durationSeconds") or tr.get("audio_seconds") or 0)
    speech = tr.get("speech_seconds")
    if speech is None:
        speech = round(sum(max(0.0, float(u.get("end", 0)) - float(u.get("start", 0))) for u in utts), 1)

    def _foreign(text: str) -> bool:      # mostly non-Latin letters: invented lines in another script
        letters = [c for c in text if c.isalpha()]
        return bool(letters) and sum(1 for c in letters if ord(c) > 0x24F) / len(letters) > 0.3
    capture = {
        "frames": n_frames,
        "durationSeconds": duration,
        "framesPerMinute": round(n_frames / (duration / 60), 1) if duration else None,
        "speechSeconds": speech,
        "speechPercent": round(100 * speech / duration, 1) if duration else None,
        "words": len((tr.get("full_text") or "").split()),
        "utterances": len(utts),
        "language": tr.get("language"),
        "droppedLines": tr.get("dropped_lines"),
        "foreignLines": sum(1 for u in utts if _foreign(u.get("text", ""))),
        "hasAudio": bool(s.get("hasAudio")),
    }
    return {
        "capture": capture,
        "session": s,
        "progress": _read_json(os.path.join(sdir, "status.json")) or {},
        "summary": _build_report(session_id),
        "evaluation": _read_json(os.path.join(sdir, "evaluation_report.json")),
        "transcript": tr.get("full_text", ""),
        "words": len((tr.get("full_text") or "").split()),
        "utterances": len(tr.get("utterances") or []),
        "board": board[:20000],
        "frames": len(os.listdir(frames_dir)) if os.path.isdir(frames_dir) else 0,
    }


def _frame_files(session_id: str) -> list:
    d = os.path.join(_session_dir(session_id), "frames")
    try:
        return sorted(n for n in os.listdir(d) if n.lower().endswith((".jpg", ".jpeg", ".png")))
    except OSError:
        return []


@app.get("/session/{session_id}/frames")
def session_frames(session_id: str, user=Depends(get_current_user)):
    """Names of the board frames the device sent for this lecture, in order."""
    s = _find_session(session_id)
    if s is None or s not in _visible(user):
        raise HTTPException(status_code=404, detail="Session not found")
    return {"frames": _frame_files(session_id)}


@app.get("/session/{session_id}/frames/{name}")
def session_frame(session_id: str, name: str, user=Depends(get_current_user)):
    s = _find_session(session_id)
    if s is None or s not in _visible(user):
        raise HTTPException(status_code=404, detail="Session not found")
    if name not in _frame_files(session_id):          # also blocks ../ tricks
        raise HTTPException(status_code=404, detail="No such frame")
    return FileResponse(os.path.join(_session_dir(session_id), "frames", name))


@app.get("/admin/logs")
def list_service_logs(user=Depends(require_admin)):
    try:
        names = sorted(n[:-4] for n in os.listdir(LOG_DIR) if n.endswith(".log"))
    except OSError:
        names = []
    return {"dir": LOG_DIR, "logs": names}


@app.get("/admin/logs/{name}", response_class=PlainTextResponse)
def service_log(name: str, lines: int = 300, user=Depends(require_admin)):
    """Tail of one service log from server/logs (edge-server, pipeline-audio, ...)."""
    if not name.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(status_code=400, detail="Bad log name")
    path = os.path.join(LOG_DIR, name + ".log")
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="No such log")
    return _tail(path, max(10, min(lines, 5000)))


# ── Connected boards and AI services ("nodes") ─────────────────────
# Every request from the Android app (OkHttp) marks that board as seen; the app pings every 10 s while open.
BOARDS: dict = {}
BOARD_ONLINE_SECONDS = 30
SERVICES = [  # (name, host, port, needed for analysis)
    ("AI model (Ollama)", "127.0.0.1", 11434, True),
    ("Audio service", "127.0.0.1", 8100, False),
    ("Vision service", "127.0.0.1", 8101, False),
    ("Reasoning service", "127.0.0.1", 8102, False),
]


@app.middleware("http")
async def _track_boards(request: Request, call_next):
    ua = request.headers.get("user-agent", "")
    if "okhttp" in ua.lower() and request.client:
        ip = request.client.host
        b = BOARDS.setdefault(ip, {"ip": ip, "firstSeen": time.time()})
        b["lastSeen"] = time.time()
        tok = request.headers.get("authorization", "").replace("Bearer ", "").strip()
        if tok in TOKENS:
            b["user"] = TOKENS[tok].get("name") or TOKENS[tok].get("email")
    return await call_next(request)


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


@app.get("/api/v1/nodes")
def nodes(user=Depends(get_current_user)):
    now = time.time()
    boards = [{**b, "online": now - b["lastSeen"] < BOARD_ONLINE_SECONDS, "secondsAgo": int(now - b["lastSeen"])}
              for b in sorted(BOARDS.values(), key=lambda b: -b["lastSeen"])]
    services = [{"name": n, "port": p, "required": req, "online": _port_open(h, p)} for n, h, p, req in SERVICES]
    return {"boards": boards, "services": services, "serverTime": int(now)}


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
    print(f"  Accounts: {USERS_FILE}  (first start: admin@edge.school/admin123, teacher@edge.school/teacher123)")
    print("=" * 55 + "\n")
    uvicorn.run(app, host="0.0.0.0", port=PORT, reload=False)
