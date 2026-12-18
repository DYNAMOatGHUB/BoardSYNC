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

Everything is stored in one SQLite database, sessions/boardsync.db (see store.py): accounts (PBKDF2-hashed
passwords), login tokens, lectures, every version of every report, and an activity log. Board frames, audio and
transcripts stay on disk, one folder per staff member: sessions/staff/<name>__<id>/<date>_<lecture id>/.
Older installs (users.json, sessions_db.json, ...) are imported automatically on the first start; the old files are
copied to sessions/_legacy_json_backup/ and never deleted.

First start of a fresh install creates these development accounts (the monitor and the app tell you to change them):
  admin@edge.school   / admin123
  admin@school.edu    / admin123
  teacher@edge.school / teacher123
Three kinds of login, all created only by an admin:
  teacher  (staff)  signs in to the BoardSYNC app, picks a subject they teach, records or uploads a lecture
  hod      (head of department) signs in on the website (/monitor) and reads their department's staff, reports, evaluations
  admin    signs in on the website (/monitor): the whole dashboard, accounts, departments, subjects, reference material
Admins manage everything in the monitor (http://<this PC>:8000/monitor).
"""

from fastapi import FastAPI, HTTPException, Depends, Header, UploadFile, File as FastAPIFile, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response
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
os.makedirs(SESSIONS_DIR, exist_ok=True)
sys.path.insert(0, HERE)
from store import Store, norm_name, now_ms as _now_ms     # noqa: E402  (store.py sits next to this file)
from catalog import Catalog, CatalogError, YEAR_LABELS                  # noqa: E402
import extract                                             # noqa: E402

STORE = Store(SESSIONS_DIR)
CATALOG = Catalog(STORE)


def _link_lectures(actor: str = "system"):
    """Older lectures (free-text subject / topic) join the catalogue as soon as it can identify them."""
    try:
        n = CATALOG.link_lectures()
    except Exception as exc:
        print(f"[CATALOG] linking lectures failed: {exc}")
        return 0
    if n:
        STORE.log(actor, "lectures.linked", "", f"{n} lecture(s) matched to a subject in the catalogue")
    return n


def _seed_departments():
    """Once: the departments already typed into existing staff accounts become entries of the departments list."""
    if STORE.get_meta("departments_seeded"):
        return
    for u in STORE.list_users(include_inactive=True):
        if u["role"] != "admin" and u["department"].strip() and u["email"] != "teacher@edge.school":   # not the demo login
            try:
                CATALOG.add_department(u["department"])
            except CatalogError:
                pass
    STORE.set_meta("departments_seeded", "1")


CATALOG_YEARS = [{"year": y, "label": l} for y, l in YEAR_LABELS.items()]
REFERENCE_RUNNER = os.getenv(
    "EDGE_REFERENCE_RUNNER",
    os.path.abspath(os.path.join(HERE, "..", "..", "server", "orchestrator", "run_reference.py")))


# ── Passwords ────────────────────────────────────────────────────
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
    return {k: u.get(k) or "" for k in ("id", "name", "email", "school", "role", "department", "subject")}


DEFAULT_LOGINS = {"admin@edge.school": "admin123", "admin@school.edu": "admin123", "teacher@edge.school": "teacher123"}


def _seed_users() -> list:
    seed = [
        ("usr-001", "Admin User", "admin@edge.school", "admin", "", ""),
        ("usr-003", "Admin User", "admin@school.edu", "admin", "", ""),
        ("usr-002", "Dr. Smith", "teacher@edge.school", "teacher", "Science", "Physics"),
    ]
    return [{"id": uid, "name": name, "email": email, "role": role, "school": "Edge Academy", "department": dept,
             "subject": subj, "password_hash": hash_pw(DEFAULT_LOGINS[email])}
            for uid, name, email, role, dept, subj in seed]


# ── First start: import the old JSON files, file lectures under their teacher ──
_imported = STORE.import_legacy(_seed_users)
if _imported.get("imported"):
    print(f"[STORE] imported old data: {_imported['users']} accounts, {_imported['lectures']} lectures, "
          f"{_imported['tokens']} logins; skipped: {_imported['skipped'] or 'none'}")
_moved = STORE.organise_folders()
if _moved:
    print(f"[STORE] filed {_moved} lecture folders under their staff member (sessions/staff/...)")


def _flag_default_passwords():
    """Accounts still using a built-in password are told to change it."""
    for email, pw in DEFAULT_LOGINS.items():
        u = STORE.user_by_email(email)
        if u and u["active"] and not u["must_change_password"] and check_pw(pw, u["password_hash"]):
            STORE.update_user(u["id"], must_change_password=True)


_flag_default_passwords()
_seed_departments()
_link_lectures()
STORE.purge_expired_tokens()


# ── Sign-in throttling: 5 wrong passwords for one email lock it for 5 minutes ──
_LOGIN_FAILS: dict = {}
_LOGIN_LOCK = threading.Lock()


def _login_wait(email: str) -> int:
    now = time.time()
    with _LOGIN_LOCK:
        recent = [t for t in _LOGIN_FAILS.get(email, []) if now - t < 300]
        _LOGIN_FAILS[email] = recent
        return int(300 - (now - recent[0])) + 1 if len(recent) >= 5 else 0


def _login_failed(email: str):
    with _LOGIN_LOCK:
        _LOGIN_FAILS.setdefault(email, []).append(time.time())


def _client_ip(request: Optional[Request]) -> str:
    return request.client.host if request is not None and request.client else ""


# ── Lectures ─────────────────────────────────────────────────────
def _find_session(session_id: str) -> Optional[dict]:
    return STORE.get_lecture(session_id)


def _recover_interrupted():
    """Sessions left PROCESSING by a previous run of this server can no longer finish."""
    for s in STORE.list_lectures():
        if s["status"] == "PROCESSING":
            done = os.path.exists(os.path.join(_session_dir(s["sessionId"]), "evaluation_report.json"))
            STORE.update_lecture(s["sessionId"], status="COMPLETED" if done else "FAILED")


def get_current_user(authorization: str = Header(...)):
    user = STORE.user_for_token(authorization.replace("Bearer ", "").strip())
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user


def require_admin(user=Depends(get_current_user)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admins only")
    return user


def require_admin_or_hod(user=Depends(get_current_user)):
    if user.get("role") not in ("admin", "hod"):
        raise HTTPException(status_code=403, detail="Admins and heads of department only")
    return user


def _in_scope(user: dict, acct: dict) -> bool:
    """May this person open this account's reports? Admins: anyone. HODs: staff of their department. Staff: themselves."""
    if user.get("role") == "admin" or acct["id"] == user["id"]:
        return True
    return (user.get("role") == "hod" and acct["role"] == "teacher" and bool(user.get("department"))
            and acct["department"].strip().lower() == user["department"].strip().lower())


def _visible(user: dict) -> list:
    """Admins see every lecture; a HOD their department's; staff their own (and ones they uploaded that no account owns yet)."""
    return STORE.list_lectures(user)


def _lecture_or_404(user: dict, session_id: str) -> dict:
    s = STORE.visible_lecture(user, session_id)
    if s is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return s


def _resolve_owner(uploader: dict, teacher_name: str = "", teacher_email: str = "", teacher_id: str = "") -> Optional[dict]:
    """Which staff account a new lecture belongs to: the teacher named on the lecture (by email, id or
    name), else the teacher who recorded it. A board signed in as admin with an unknown name leaves it
    unassigned; an admin files it later in the monitor's Staff tab."""
    if teacher_email:
        u = STORE.user_by_email(teacher_email)
        if u and u["active"]:
            return u
    if teacher_id:
        u = STORE.user_by_id(teacher_id)
        if u and u["active"]:
            return u
    key = norm_name(teacher_name)
    if key:
        matches = [u for u in STORE.list_users() if norm_name(u["name"]) == key]
        if any(u["id"] == uploader["id"] for u in matches):
            return uploader
        if len(matches) == 1:
            return matches[0]
    return uploader if uploader.get("role") == "teacher" else None


# ── Pipeline runner ──────────────────────────────────────────────

def _session_dir(session_id: str) -> str:
    """This lecture's folder inside its staff member's folder (sessions/staff/<name>__<id>/<date>_<lecture>/)."""
    return STORE.lecture_folder(session_id) or os.path.join(SESSIONS_DIR, session_id)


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
    try:
        topics = _prepare_reference(s, sdir)
    except Exception as exc:                       # never let the reference stop the analysis
        print(f"[PIPELINE] {session_id}: reference material not prepared: {exc}")
        topics = [s["topic"]] if s.get("topic") else []
    for t in topics:
        cmd += ["--topic", t]
    print(f"[PIPELINE] {session_id}: {' '.join(shlex.quote(c) for c in cmd)}")
    try:
        with open(os.path.join(sdir, "orchestrator.log"), "a", encoding="utf-8") as log:
            rc = subprocess.call(cmd, stdout=log, stderr=subprocess.STDOUT)
    except Exception as exc:
        print(f"[PIPELINE] {session_id}: could not start orchestrator: {exc}")
        rc = -1
    report = _build_report(session_id)
    ok = rc == 0 and bool(report)
    if ok:
        _persist_report(session_id, report)
    STORE.update_lecture(session_id, status="COMPLETED" if ok else "FAILED",
                         score=report["overallScore"] if report else None, finishedAt=_now_ms())
    STORE.log("system", "report.ready" if ok else "analysis.failed", session_id,
              f"score {report['overallScore']}" if ok else f"orchestrator exit code {rc}")
    print(f"[PIPELINE] {session_id}: finished with status {'COMPLETED' if ok else 'FAILED'}")


def _prepare_reference(s: dict, sdir: str) -> list:
    """
    Copies the subject's reference text into this lecture's folder (reference/) so the AI can compare the
    lecture with it, and records which resources were used. Returns the topics the lecture should cover:
    the chosen topic, or every topic of the subject.
    """
    refdir = os.path.join(sdir, "reference")
    shutil.rmtree(refdir, ignore_errors=True)
    sub = CATALOG.get_subject(s["subjectId"]) if s.get("subjectId") else None
    if sub is None and s.get("subject"):
        sub = CATALOG.subject_by_name(s["subject"])
    topic_id = s.get("topicId") or None
    topics = [s["topic"]] if s.get("topic") else []
    if sub is None:
        return topics
    if not topics:
        topics = [t["name"] for t in sub["topics"]]
    os.makedirs(refdir, exist_ok=True)
    used = []
    for r in CATALOG.ready_resources(sub["id"], topic_id):
        files = CATALOG.resource_files(r["id"])
        if files and os.path.exists(files["text"]):
            shutil.copyfile(files["text"], os.path.join(refdir, r["id"] + ".txt"))
            used.append({"id": r["id"], "title": r["title"], "kind": r["kind"], "chars": r["textChars"],
                         "topic": next((t["name"] for t in sub["topics"] if t["id"] == r["topicId"]), "")})
    with open(os.path.join(refdir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"subjectId": sub["id"], "subject": sub["name"], "topic": s.get("topic") or "",
                   "topics": topics, "resources": used}, f, indent=2)
    return topics


def _start_pipeline(session_id: str):
    if not RUN_PIPELINE:
        return
    if not os.path.exists(ORCHESTRATOR):
        print(f"[PIPELINE] Orchestrator not found at {ORCHESTRATOR}; upload stored but not processed.")
        return
    threading.Thread(target=_run_pipeline, args=(session_id,), daemon=True).start()


def _register_session(session_id: str, teacher_name: str, subject: str, folder: str, owner: Optional[dict], **extra) -> dict:
    return STORE.add_lecture(
        session_id, folder, owner["id"] if owner else None,
        teacherName=teacher_name, subject=subject, date=_now_ms(),
        status="PROCESSING" if RUN_PIPELINE else "UPLOADED", **extra)


def _persist_report(session_id: str, report: dict):
    """Saves the finished report (and the AI's full evaluation) in the database as a new version."""
    STORE.save_report(session_id, report, _read_json(os.path.join(_session_dir(session_id), "evaluation_report.json")))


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
        # The file is gone (media cleaned up or moved): the database still has the last saved report.
        s = _find_session(session_id)
        if s and s["status"] == "COMPLETED":
            saved = STORE.latest_report(session_id)
            if saved:
                return saved["report"]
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
for _s in STORE.list_lectures():     # finished while we were down, or reports from before the database existed
    if _s["status"] == "COMPLETED":
        _r = _build_report(_s["sessionId"])
        if _r and _s["score"] is None:
            STORE.update_lecture(_s["sessionId"], score=_r["overallScore"])
        if _r and not STORE.has_report(_s["sessionId"]):
            _persist_report(_s["sessionId"], _r)


# ── Request models ───────────────────────────────────────────────
class LoginRequest(BaseModel):
    email: str
    password: str
    client: Optional[str] = None             # "app" (board) or "web" (monitor); older apps send nothing


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


ROLES = ("teacher", "hod", "admin")


def _check_department(role: str, department: str) -> str:
    """Staff and HODs belong to a department from the admin's list (any text while no list exists yet)."""
    department = (department or "").strip()
    if role == "admin":
        return department
    if CATALOG.department_names():
        try:
            return CATALOG.canonical_department(department)
        except CatalogError as e:
            raise HTTPException(status_code=400, detail=str(e))
    if role == "hod" and not department:
        raise HTTPException(status_code=400, detail="A head of department needs a department")
    return department


class UpdateUserRequest(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    department: Optional[str] = None
    subject: Optional[str] = None
    school: Optional[str] = None


class ResetPasswordRequest(BaseModel):
    new_password: Optional[str] = None       # leave empty to get a generated temporary password


class AssignRequest(BaseModel):
    email: str = ""                          # staff account to file the lecture under; empty = unassigned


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
def login(body: LoginRequest, request: Request):
    email, ip = body.email.strip().lower(), _client_ip(request)
    wait = _login_wait(email)
    if wait:
        raise HTTPException(status_code=429, detail=f"Too many wrong passwords. Try again in {wait} seconds.")
    user = STORE.user_by_email(email)
    if not user or not check_pw(body.password, user["password_hash"]):
        _login_failed(email)
        STORE.log(email, "login.failed", detail="wrong email or password", ip=ip)
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user["active"]:
        STORE.log(email, "login.refused", detail="account deactivated", ip=ip)
        raise HTTPException(status_code=403, detail="This account has been deactivated. Ask an admin.")
    if body.client == "app" and user["role"] != "teacher":
        STORE.log(email, "login.refused", detail=f"{user['role']} tried the app", ip=ip)
        raise HTTPException(status_code=403, detail="The app is for staff. Admins and heads of department sign in "
                            "on the website.")
    if body.client == "web" and user["role"] == "teacher":
        STORE.log(email, "login.refused", detail="staff tried the website", ip=ip)
        raise HTTPException(status_code=403, detail="Staff sign in with the BoardSYNC app. "
                            "The website is for heads of department and admins.")
    if not user["password_hash"].startswith("pbkdf2$"):      # upgrade an old hash on login
        STORE.update_user(user["id"], password_hash=hash_pw(body.password))
    STORE.update_user(user["id"], last_login_at=_now_ms())
    token = STORE.create_token(user["id"], device=request.headers.get("user-agent", ""))
    STORE.log(email, "login", detail=request.headers.get("user-agent", "")[:80], ip=ip)
    return {"access_token": token, "token_type": "bearer", "user": _public_user(user),
            "mustChangePassword": user["must_change_password"]}


@app.post("/api/v1/auth/logout")
def logout(request: Request, authorization: str = Header(...)):
    raw = authorization.replace("Bearer ", "").strip()
    u = STORE.user_for_token(raw)
    STORE.delete_token(raw)
    if u:
        STORE.log(u["email"], "logout", ip=_client_ip(request))
    return {"success": True}


@app.get("/api/v1/auth/me")
def me(user=Depends(get_current_user)):
    return {**_public_user(user), "mustChangePassword": user["must_change_password"]}


@app.post("/api/v1/auth/change-password")
def change_password(body: ChangePasswordRequest, user=Depends(get_current_user)):
    if not check_pw(body.old_password, user["password_hash"]):
        raise HTTPException(status_code=400, detail="Current password is wrong")
    if len(body.new_password) < 6:
        raise HTTPException(status_code=400, detail="New password must be at least 6 characters")
    STORE.update_user(user["id"], password_hash=hash_pw(body.new_password), must_change_password=False)
    STORE.log(user["email"], "password.changed")
    return {"success": True, "message": "Password changed"}


# ── Accounts (admin) ─────────────────────────────────────────────
def _account_or_404(email: str) -> dict:
    u = STORE.user_by_email(email)
    if u is None:
        raise HTTPException(status_code=404, detail="No such account")
    return u


@app.get("/api/v1/users")
def list_users(user=Depends(require_admin)):
    return [_public_user(u) for u in STORE.list_users()]


@app.post("/api/v1/users")
def create_user(body: CreateUserRequest, user=Depends(require_admin)):
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Enter a valid email")
    if body.role not in ROLES:
        raise HTTPException(status_code=400, detail="Role must be teacher (staff), hod or admin")
    department = _check_department(body.role, body.department)
    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
    if not body.name.strip():
        raise HTTPException(status_code=400, detail="Enter a name")
    existing = STORE.user_by_email(email)
    if existing and existing["active"]:
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    if existing:       # a deactivated account comes back with its old lectures and reports
        acct = STORE.update_user(existing["id"], name=body.name.strip(), role=body.role, active=True,
                                 department=department, subject=body.subject or "",
                                 school=body.school or user.get("school", ""), password_hash=hash_pw(body.password),
                                 must_change_password=True, deactivated_at=None)
        STORE.log(user["email"], "account.reactivated", email)
    else:
        acct = STORE.create_user(body.name, email, hash_pw(body.password), body.role,
                                 body.school or user.get("school", ""), department, body.subject or "",
                                 must_change=True)
        STORE.log(user["email"], "account.created", email, f"role {body.role}")
    claimed = STORE.claim_unassigned_for(acct) if acct["role"] == "teacher" else []
    if claimed:
        STORE.log(user["email"], "lectures.claimed", email, f"{len(claimed)} unassigned lectures filed under {acct['name']}")
    return {**_public_user(acct), "claimedLectures": len(claimed)}


@app.patch("/api/v1/users/{email}")
def update_user(email: str, body: UpdateUserRequest, user=Depends(require_admin)):
    acct = _account_or_404(email)
    fields = {k: v.strip() for k, v in (("name", body.name), ("department", body.department),
                                         ("subject", body.subject), ("school", body.school)) if v is not None}
    if "name" in fields and not fields["name"]:
        raise HTTPException(status_code=400, detail="Enter a name")
    new_role = body.role if body.role is not None else acct["role"]
    if body.role is not None or "department" in fields:
        fields["department"] = _check_department(new_role, fields.get("department", acct["department"]))
    if body.role is not None:
        if body.role not in ROLES:
            raise HTTPException(status_code=400, detail="Role must be teacher (staff), hod or admin")
        if acct["role"] == "admin" and body.role != "admin" and acct["active"] and STORE.count_active_admins() <= 1:
            raise HTTPException(status_code=400, detail="Cannot demote the last admin")
        fields["role"] = body.role
    updated = STORE.update_user(acct["id"], **fields)
    STORE.log(user["email"], "account.updated", acct["email"], ", ".join(fields) or "no changes")
    return _public_user(updated)


@app.delete("/api/v1/users/{email}")
def delete_user(email: str, user=Depends(require_admin)):
    """Deactivates the account: it can no longer sign in, but its lectures and reports are kept."""
    acct = _account_or_404(email)
    if acct["email"] == user["email"]:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    if acct["role"] == "admin" and acct["active"] and STORE.count_active_admins() <= 1:
        raise HTTPException(status_code=400, detail="Cannot delete the last admin")
    STORE.update_user(acct["id"], active=False, deactivated_at=_now_ms())
    STORE.delete_user_tokens(acct["id"])
    STORE.log(user["email"], "account.deactivated", acct["email"])
    return {"success": True}


@app.post("/api/v1/users/{email}/activate")
def activate_user(email: str, user=Depends(require_admin)):
    acct = _account_or_404(email)
    STORE.update_user(acct["id"], active=True, deactivated_at=None)
    STORE.log(user["email"], "account.reactivated", acct["email"])
    return {"success": True}


@app.post("/api/v1/users/{email}/reset-password")
def reset_password(email: str, body: ResetPasswordRequest, user=Depends(require_admin)):
    acct = _account_or_404(email)
    generated = not body.new_password
    new_pw = body.new_password or secrets.token_urlsafe(7)
    if len(new_pw) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
    STORE.update_user(acct["id"], password_hash=hash_pw(new_pw), must_change_password=True)
    STORE.delete_user_tokens(acct["id"])          # signs them out everywhere
    STORE.log(user["email"], "password.reset", acct["email"])
    return {"success": True, "temporaryPassword": new_pw if generated else None}


# ── Staff: each person's lectures and reports, kept separately ────
def _staff_stats(acct: dict) -> dict:
    return next((x for x in STORE.staff_summaries() if x["id"] == acct["id"]), {})


def _assignments(acct_id: str) -> list:
    return [{"id": s["id"], "name": s["name"], "department": s["department"], "year": s["year"],
             "yearLabel": s["yearLabel"], "active": s["active"]} for s in CATALOG.staff_assignments(acct_id)]


@app.get("/api/v1/staff")
def staff_overview(user=Depends(require_admin_or_hod)):
    """Every account with its lecture numbers, folder size and the subjects (department + year) it teaches, plus the
    unassigned pile. A HOD gets only their department's staff."""
    rows = STORE.staff_summaries()
    if user["role"] == "hod":
        dept = (user["department"] or "-").strip().lower()
        rows = [r for r in rows if r["role"] == "teacher" and r["department"].strip().lower() == dept]
    for r in rows:
        r["subjects"] = _assignments(r["id"]) if r["role"] == "teacher" else []
    return {"staff": rows, "unassigned": STORE.unassigned_summary() if user["role"] == "admin" else None}


def _staff_for(user: dict, email: str) -> dict:
    acct = _account_or_404(email)
    if not _in_scope(user, acct):
        raise HTTPException(status_code=403, detail="You can only open your own reports" if user["role"] == "teacher"
                            else "That person is not in your department")
    return acct


@app.get("/api/v1/staff/{email}")
def staff_detail(email: str, user=Depends(get_current_user)):
    acct = _staff_for(user, email)
    lectures = STORE.list_lectures(owner_id=acct["id"])
    for s in lectures:
        s["reportCount"] = len(STORE.report_versions(s["sessionId"]))
    series = [{"sessionId": s["sessionId"], "date": s["date"], "score": s["score"], "subject": s["subject"]}
              for s in reversed(lectures) if s["score"] is not None]
    return {"profile": _staff_stats(acct), "lectures": lectures, "scoreSeries": series,
            "subjectIds": CATALOG.staff_subject_ids(acct["id"]), "subjects": _assignments(acct["id"])}


@app.get("/api/v1/staff/{email}/export")
def staff_export(email: str, user=Depends(get_current_user)):
    """A zip with one staff member's reports: summary table, every report, transcripts and board text (no raw media)."""
    import csv, io
    acct = _staff_for(user, email)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("staff.json", json.dumps(_staff_stats(acct), indent=2))
        rows = io.StringIO()
        w = csv.writer(rows)
        w.writerow(["lecture", "date", "subject", "topic", "class", "status", "score", "duration_s", "board_frames"])
        for item in STORE.reports_for_owner(acct["id"]):
            s = item["lecture"]
            day = datetime.datetime.fromtimestamp(s["date"] / 1000).strftime("%Y-%m-%d")
            w.writerow([s["sessionId"], day, s["subject"], s["topic"], s["classRoom"], s["status"],
                        s["score"], s["durationSeconds"], s["imageCount"]])
            base = f"lectures/{day}_{s['sessionId']}/"
            if item["report"]:
                z.writestr(base + "report.json", json.dumps(item["report"]["report"], indent=2))
                if item["report"]["evaluation"] is not None:
                    z.writestr(base + "evaluation_report.json", json.dumps(item["report"]["evaluation"], indent=2))
            folder = _session_dir(s["sessionId"])
            for name in ("transcript.json", "smartboard_context.md", "metadata.json"):
                if os.path.exists(os.path.join(folder, name)):
                    z.write(os.path.join(folder, name), base + name)
        z.writestr("lectures.csv", rows.getvalue())
    STORE.log(user["email"], "staff.exported", acct["email"])
    fname = f"reports-{acct['folder'].split('__')[0]}-{datetime.datetime.now():%Y%m%d}.zip"
    return Response(content=buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@app.post("/api/v1/lectures/{session_id}/assign")
def assign_lecture(session_id: str, body: AssignRequest, user=Depends(require_admin)):
    """Files a lecture under a staff member (moves its folder into theirs); empty email = unassigned."""
    if STORE.get_lecture(session_id) is None:
        raise HTTPException(status_code=404, detail="Session not found")
    owner = None
    if body.email.strip():
        owner = _account_or_404(body.email)
        if not owner["active"]:
            raise HTTPException(status_code=400, detail="That account is deactivated")
    STORE.set_lecture_owner(session_id, owner)
    STORE.log(user["email"], "lecture.assigned", session_id, owner["email"] if owner else "unassigned")
    return {"success": True, "lecture": STORE.get_lecture(session_id)}


MEDIA_NAMES = ("audio.wav", "audio.m4a", "audio.mp3", "normalized_audio.wav", "upload.zip")


def _clear_media(session_id: str) -> int:
    """Deletes the big raw files (board frames, audio, video); the report, transcript and board text stay."""
    sdir, freed = _session_dir(session_id), 0
    targets = [os.path.join(sdir, n) for n in MEDIA_NAMES]
    try:
        targets += [os.path.join(sdir, n) for n in os.listdir(sdir) if n.lower().endswith((".mp4", ".mkv", ".webm", ".mov"))]
    except OSError:
        pass
    for t in targets:
        try:
            freed += os.path.getsize(t)
            os.remove(t)
        except OSError:
            pass
    frames = os.path.join(sdir, "frames")
    if os.path.isdir(frames):
        for f in os.listdir(frames):
            try:
                freed += os.path.getsize(os.path.join(frames, f))
            except OSError:
                pass
        shutil.rmtree(frames, ignore_errors=True)
    STORE.update_lecture(session_id, mediaClearedAt=_now_ms())
    return freed


@app.post("/api/v1/lectures/{session_id}/clear-media")
def clear_media(session_id: str, user=Depends(require_admin)):
    s = STORE.get_lecture(session_id)
    if s is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if s["status"] != "COMPLETED":
        raise HTTPException(status_code=409, detail="Only analysed lectures can be cleaned: the raw files are what the analysis needs")
    freed = _clear_media(session_id)
    STORE.log(user["email"], "media.cleared", session_id, f"{freed} bytes freed")
    return {"success": True, "freedBytes": freed}


KEEP_MEDIA_DAYS = int(os.getenv("EDGE_KEEP_MEDIA_DAYS", "0"))      # 0 = keep raw files forever
if KEEP_MEDIA_DAYS > 0:
    _cutoff = _now_ms() - KEEP_MEDIA_DAYS * 86_400_000
    for _s in STORE.list_lectures():
        if _s["status"] == "COMPLETED" and not _s["mediaCleared"] and _s["date"] < _cutoff:
            _freed = _clear_media(_s["sessionId"])
            STORE.log("system", "media.cleared", _s["sessionId"], f"older than {KEEP_MEDIA_DAYS} days, {_freed} bytes freed")


# ── Data management (admin): database numbers, activity log, backups ──
@app.get("/api/v1/admin/overview")
def admin_overview(user=Depends(require_admin)):
    d = STORE.overview()
    subs = CATALOG.list_subjects(include_inactive=True)
    d["catalog"] = {"subjects": len(subs), "resources": sum(x["resourceCount"] for x in subs),
                    "resourcesReady": sum(x["resourcesReady"] for x in subs)}
    return d


@app.get("/api/v1/admin/audit")
def admin_audit(limit: int = 200, actor: Optional[str] = None, user=Depends(require_admin)):
    return STORE.recent_audit(limit, actor)


@app.post("/api/v1/admin/backup")
def admin_backup(user=Depends(require_admin)):
    b = STORE.backup_now()
    STORE.log(user["email"], "backup.created", b["name"], f"{b['bytes']} bytes")
    return b


@app.get("/api/v1/admin/backups")
def admin_backups(user=Depends(require_admin)):
    return STORE.list_backups()


@app.get("/api/v1/admin/backups/{name}")
def admin_backup_download(name: str, user=Depends(require_admin)):
    if name not in [b["name"] for b in STORE.list_backups()]:
        raise HTTPException(status_code=404, detail="No such backup")
    return FileResponse(os.path.join(STORE.backup_dir, name), media_type="application/octet-stream", filename=name)


def _backup_if_due():
    latest = (STORE.list_backups() or [{"createdAt": 0}])[0]["createdAt"]
    if _now_ms() - latest > 86_400_000:
        b = STORE.backup_now()
        STORE.log("system", "backup.created", b["name"], "daily automatic backup")


def _backup_loop():
    while True:
        try:
            _backup_if_due()
        except Exception as exc:
            print(f"[BACKUP] failed: {exc}")
        time.sleep(3600)


if os.getenv("EDGE_NO_BACKGROUND", "0") != "1":
    threading.Thread(target=_backup_loop, daemon=True).start()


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
    everything = STORE.list_lectures()
    processing = sum(1 for s in everything if s["status"] == "PROCESSING")
    failed = sum(1 for s in everything if s["status"] == "FAILED")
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
    s = _lecture_or_404(user, session_id)
    return s


@app.get("/session/{session_id}/progress")
def get_session_progress(session_id: str, user=Depends(get_current_user)):
    """Stage-by-stage progress written by the orchestrator (status.json)."""
    _lecture_or_404(user, session_id)
    return _read_json(os.path.join(_session_dir(session_id), "status.json")) or {"status": "QUEUED"}


@app.post("/session/{session_id}/reprocess")
def reprocess_session(session_id: str, user=Depends(get_current_user)):
    """Runs the AI pipeline again on a stored lecture (e.g. after fixing the GPU setup)."""
    s = _lecture_or_404(user, session_id)
    if user.get("role") == "hod":
        raise HTTPException(status_code=403, detail="Heads of department can read reports but not change them")
    if s["status"] == "PROCESSING":
        raise HTTPException(status_code=409, detail="This lecture is still being analysed")
    sdir = _session_dir(session_id)
    for name in ("status.json", "evaluation_report.json", "transcript.json", "transcript.md",
                 "smartboard_context.md", "normalized_audio.wav"):
        try:
            os.remove(os.path.join(sdir, name))
        except OSError:
            pass
    shutil.rmtree(os.path.join(sdir, "reference"), ignore_errors=True)    # pick up resources added since
    STORE.update_lecture(session_id, status="PROCESSING", score=None, finishedAt=None)
    STORE.log(user["email"], "lecture.reanalysed", session_id)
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

    # The subject, topic, class and department must come from the admin's lists (see /api/v1/catalog).
    try:
        sel = CATALOG.resolve_selection(user, meta)
    except CatalogError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    meta.update({"subject": sel["subject"], "topic": sel["topic"], "classRoom": sel["classRoom"],
                 "department": sel["department"]})

    # A staff member's recording is filed under themselves; an admin's board names the teacher (by email).
    owner = _resolve_owner(user, (meta.get("teacherName") or "").strip(), (meta.get("teacherEmail") or "").strip())
    fname = os.path.basename(file.filename or "upload.zip")
    ext = os.path.splitext(fname)[1].lower()
    if ext not in (".zip",) + tuple(extract.VIDEO_EXTS) + tuple(extract.AUDIO_EXTS):
        raise HTTPException(status_code=400, detail="Send a recording (.zip from the app) or a video or audio file")
    folder = STORE.new_lecture_folder(owner, sid)
    sdir = STORE.abs_path(folder)

    frames = 0
    if ext != ".zip":                        # a video or audio recording picked from the phone: the AI reads it as is
        _save_upload(file, os.path.join(sdir, "lecture" + ext))
    else:
        zip_path = os.path.join(sdir, "upload.zip")
        _save_upload(file, zip_path)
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

    has_audio = ext != ".zip" or any(os.path.exists(os.path.join(sdir, n)) for n in ("audio.wav", "audio.m4a", "audio.mp3"))
    _register_session(sid, (owner["name"] if owner else (meta.get("teacherName") or "").strip()) or user["name"],
                      sel["subject"] or "General", folder, owner,
                      classRoom=sel["classRoom"], department=sel["department"],
                      topic=sel["topic"], subjectId=sel["subjectId"], topicId=sel["topicId"], year=sel["year"],
                      durationSeconds=_int(meta.get("durationSeconds")),
                      source=meta.get("source") or ("video_upload" if ext != ".zip" else "edge_smartboard"),
                      hasAudio=has_audio, uploadedBy=user["email"], imageCount=frames)
    STORE.log(user["email"], "lecture.uploaded", sid,
              f"{frames} frames, filed under {owner['name'] if owner else 'unassigned'}")
    _start_pipeline(sid)
    print(f"[UPLOAD] {sid}: {frames} frames stored in {sdir}")
    return {"success": True, "sessionId": sid, "message": "Upload received. Processing started."}


@app.post("/capture/upload")             # older single-file upload path, kept for compatibility
async def upload_session(file: UploadFile = FastAPIFile(None), user=Depends(get_current_user)):
    sid = f"SID-{secrets.token_hex(4).upper()}"
    owner = _resolve_owner(user)
    folder = STORE.new_lecture_folder(owner, sid)
    sdir = STORE.abs_path(folder)
    if file and file.filename:
        name = os.path.basename(file.filename)
        dest = os.path.join(sdir, name)
        _save_upload(file, dest)
        if name.lower().endswith(".zip"):
            with zipfile.ZipFile(dest) as zf:
                zf.extractall(sdir)
            os.remove(dest)
    _register_session(sid, user["name"], "General", folder, owner, uploadedBy=user["email"])
    STORE.log(user["email"], "lecture.uploaded", sid, "older upload path")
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
    owner = _resolve_owner(user, teacher_name, teacher_id=teacher_id)
    folder = STORE.new_lecture_folder(owner, sid)
    sdir = STORE.abs_path(folder)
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

    _register_session(sid, teacher_name, subject, folder, owner, uploadedBy=user["email"], teacherId=teacher_id,
                      durationSeconds=int(duration_ms or 0) // 1000, imageCount=len(frames))
    STORE.log(user["email"], "lecture.uploaded", sid,
              f"{len(frames)} frames, filed under {owner['name'] if owner else 'unassigned'}")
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
    s = _lecture_or_404(user, session_id)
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
    accounts = {u["id"]: u for u in STORE.list_users()}

    def profile(key: str, name: str, acct: Optional[dict] = None) -> dict:
        if key not in profiles:
            profiles[key] = {
                "id": (acct or {}).get("id") or "t-" + hashlib.md5(key.encode()).hexdigest()[:8],
                "name": name.strip(), "email": (acct or {}).get("email", ""),
                "department": (acct or {}).get("department", ""), "subject": (acct or {}).get("subject", ""),
                "recordings": [],
            }
        return profiles[key]

    for acct in accounts.values():
        if acct["role"] == "teacher" and _in_scope(user, acct):
            profile(acct["id"], acct["name"], acct)
    for s in sessions:
        acct = accounts.get(s["ownerId"]) if s.get("ownerId") else None
        if user.get("role") == "hod" and (acct is None or not _in_scope(user, acct)):
            continue                      # a HOD's staff list holds their own department's people only
        p = profile(acct["id"], acct["name"], acct) if acct else \
            profile("n:" + norm_name(s.get("teacherName") or "unknown"), s.get("teacherName") or "Unknown")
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
@app.get("/notifications")
def list_notifications(user=Depends(get_current_user)):
    last_read = STORE.last_read(user["id"])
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
    STORE.mark_read(user["id"])
    return {"success": True}


# ── Live view: latest board text and speech the pipeline has produced ──
@app.get("/live/{session_id}")
def get_live_frame(session_id: str, user=Depends(get_current_user)):
    s = _lecture_or_404(user, session_id)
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
    s = _lecture_or_404(user, session_id)
    sdir = _session_dir(session_id)
    lines = max(10, min(lines, 5000))
    orch = _tail(os.path.join(sdir, "orchestrator.log"), 200)
    pipe = _tail(os.path.join(sdir, "pipeline.log"), lines)
    return f"===== stages (orchestrator.log) =====\n{orch}\n\n===== pipeline output (pipeline.log) =====\n{pipe}\n"


@app.get("/session/{session_id}/evaluation")
def session_evaluation(session_id: str, user=Depends(get_current_user)):
    """Everything the AI produced for a lecture: full agent outputs, transcript and board text."""
    s = _lecture_or_404(user, session_id)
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
        "evaluation": _read_json(os.path.join(sdir, "evaluation_report.json")) or _saved_evaluation(session_id, s),
        "reference": _read_json(os.path.join(sdir, "reference", "manifest.json")),
        "versions": STORE.report_versions(session_id),
        "transcript": tr.get("full_text", ""),
        "words": len((tr.get("full_text") or "").split()),
        "utterances": len(tr.get("utterances") or []),
        "board": board[:20000],
        "frames": len(os.listdir(frames_dir)) if os.path.isdir(frames_dir) else 0,
    }


def _saved_evaluation(session_id: str, s: dict):
    """The AI's full evaluation from the database, when the file is gone (e.g. after cleaning up the media)."""
    if s.get("status") != "COMPLETED":
        return None
    saved = STORE.latest_report(session_id)
    return saved["evaluation"] if saved else None


@app.get("/session/{session_id}/report/{version}")
def session_report_version(session_id: str, version: int, user=Depends(get_current_user)):
    """An older (or the current) saved version of a lecture's report; Re-analyse keeps every version."""
    _lecture_or_404(user, session_id)
    saved = STORE.report_version(session_id, version)
    if saved is None:
        raise HTTPException(status_code=404, detail="No such report version")
    return saved


def _frame_files(session_id: str) -> list:
    d = os.path.join(_session_dir(session_id), "frames")
    try:
        return sorted(n for n in os.listdir(d) if n.lower().endswith((".jpg", ".jpeg", ".png")))
    except OSError:
        return []


@app.get("/session/{session_id}/frames")
def session_frames(session_id: str, user=Depends(get_current_user)):
    """Names of the board frames the device sent for this lecture, in order."""
    s = _lecture_or_404(user, session_id)
    return {"frames": _frame_files(session_id)}


@app.get("/session/{session_id}/frames/{name}")
def session_frame(session_id: str, name: str, user=Depends(get_current_user)):
    s = _lecture_or_404(user, session_id)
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
        try:
            who = STORE.user_for_token(tok) if tok else None
        except Exception:
            who = None
        if who:
            b["user"] = who.get("name") or who.get("email")
    return await call_next(request)


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


@app.get("/api/v1/nodes")
def nodes(user=Depends(require_admin)):
    now = time.time()
    boards = [{**b, "online": now - b["lastSeen"] < BOARD_ONLINE_SECONDS, "secondsAgo": int(now - b["lastSeen"])}
              for b in sorted(BOARDS.values(), key=lambda b: -b["lastSeen"])]
    services = [{"name": n, "port": p, "required": req, "online": _port_open(h, p)} for n, h, p, req in SERVICES]
    return {"boards": boards, "services": services, "serverTime": int(now)}


# ── Catalogue: what a teacher can pick, and the reference material per subject ──
MAX_RESOURCE_BYTES = int(os.getenv("EDGE_MAX_RESOURCE_MB", "500")) * 1024 * 1024
_MODEL_JOBS = threading.Lock()          # picture / audio / video resources use the GPU: one at a time


class OptionRequest(BaseModel):
    kind: str
    name: str


class SubjectRequest(BaseModel):
    name: Optional[str] = None
    code: Optional[str] = None
    department: Optional[str] = None
    year: Optional[int] = None               # 1-4: the batch this subject is taught to
    active: Optional[bool] = None


class DepartmentRequest(BaseModel):
    name: Optional[str] = None
    code: Optional[str] = None


class TopicRequest(BaseModel):
    name: Optional[str] = None
    names: Optional[List[str]] = None        # several at once (one per line in the monitor)


class ResourceUpdate(BaseModel):
    title: Optional[str] = None
    topicId: Optional[str] = None            # "" = the whole subject


class StaffSubjectsRequest(BaseModel):
    subjectIds: List[str] = []


def _catalog_error(exc: Exception):
    raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/v1/catalog")
def catalog_for_app(user=Depends(get_current_user)):
    """The drop-downs the app shows: subjects (with their topics), departments and classrooms.
    A staff member gets the subjects assigned to them (all of them if none are assigned)."""
    d = CATALOG.app_catalog(user)
    if user.get("role") == "admin":          # an admin's board also picks whose lecture this is
        d["teachers"] = [{"name": u["name"], "email": u["email"]} for u in STORE.list_users() if u["role"] == "teacher"]
    return d


@app.get("/api/v1/admin/catalog")
def admin_catalog(user=Depends(require_admin)):
    return {"subjects": CATALOG.list_subjects(include_inactive=True), "departments": CATALOG.departments(),
            "classrooms": CATALOG.options("classroom"), "years": CATALOG_YEARS}


@app.post("/api/v1/admin/departments")
def add_department(body: DepartmentRequest, user=Depends(require_admin)):
    try:
        d = CATALOG.add_department(body.name or "", body.code or "")
    except CatalogError as e:
        _catalog_error(e)
    STORE.log(user["email"], "catalog.department_added", d["name"])
    return d


@app.patch("/api/v1/admin/departments/{dept_id}")
def update_department(dept_id: int, body: DepartmentRequest, user=Depends(require_admin)):
    try:
        d = CATALOG.rename_department(dept_id, body.name, body.code)
    except CatalogError as e:
        _catalog_error(e)
    if not d:
        raise HTTPException(status_code=404, detail="No such department")
    if d["name"] != d["old"]:
        STORE.log(user["email"], "catalog.department_renamed", d["old"], d["name"])
    return d


@app.delete("/api/v1/admin/departments/{dept_id}")
def remove_department(dept_id: int, user=Depends(require_admin)):
    try:
        d = CATALOG.remove_department(dept_id)
    except CatalogError as e:
        _catalog_error(e)
    if not d:
        raise HTTPException(status_code=404, detail="No such department")
    STORE.log(user["email"], "catalog.department_removed", d["name"])
    return {"success": True}


@app.get("/api/v1/admin/data-health")
def data_health(user=Depends(require_admin)):
    """What to fix so every lecture maps cleanly to a teacher, subject, year, topic and reference."""
    return {"issues": CATALOG.data_health()}


@app.post("/api/v1/admin/data-health/link")
def link_now(user=Depends(require_admin)):
    n = _link_lectures(user["email"])
    return {"linked": n, "issues": CATALOG.data_health()}


@app.get("/api/v1/department")
def department_overview(name: Optional[str] = None, user=Depends(require_admin_or_hod)):
    """A department at a glance (HOD: their own; admin: any, with ?name=): its staff and what each teaches, and
    lecture numbers and average score per year of the batch."""
    dept = user["department"] if user["role"] == "hod" else (name or "")
    if not dept:
        raise HTTPException(status_code=400, detail="Say which department")
    low = dept.strip().lower()
    staff = [r for r in STORE.staff_summaries() if r["role"] == "teacher" and r["active"]
             and r["department"].strip().lower() == low]
    for r in staff:
        r["subjects"] = _assignments(r["id"])
    lect = [l for l in STORE.list_lectures(user if user["role"] == "hod" else None)
            if (l.get("department") or "").strip().lower() == low or l["ownerId"] in {r["id"] for r in staff}]
    years = []
    for y in (1, 2, 3, 4):
        ls = [l for l in lect if l.get("year") == y]
        sc = [l["score"] for l in ls if l["score"] is not None]
        years.append({"year": y, "label": CATALOG_YEARS[y - 1]["label"], "lectures": len(ls),
                      "avgScore": round(sum(sc) / len(sc), 1) if sc else None,
                      "subjects": [s for s in CATALOG.list_subjects() if s["department"].lower() == low and s["year"] == y]})
    hods = [{"name": u["name"], "email": u["email"]} for u in STORE.list_users() if u["role"] == "hod"
            and u["department"].strip().lower() == low]
    sc = [l["score"] for l in lect if l["score"] is not None]
    return {"department": dept, "hods": hods, "staff": staff, "years": years, "lectures": len(lect),
            "avgScore": round(sum(sc) / len(sc), 1) if sc else None}


@app.post("/api/v1/admin/options")
def add_option(body: OptionRequest, user=Depends(require_admin)):
    try:
        o = CATALOG.add_option(body.kind, body.name)
    except CatalogError as e:
        _catalog_error(e)
    STORE.log(user["email"], "catalog.option_added", body.kind, o["name"])
    return o


@app.delete("/api/v1/admin/options/{option_id}")
def remove_option(option_id: int, user=Depends(require_admin)):
    o = CATALOG.remove_option(option_id)
    if not o:
        raise HTTPException(status_code=404, detail="Not in the list")
    STORE.log(user["email"], "catalog.option_removed", o["kind"], o["name"])
    return {"success": True}


@app.post("/api/v1/admin/subjects")
def create_subject(body: SubjectRequest, user=Depends(require_admin)):
    try:
        sub = CATALOG.create_subject(body.name or "", body.code or "", body.department or "", body.year)
    except CatalogError as e:
        _catalog_error(e)
    STORE.log(user["email"], "catalog.subject_added", sub["name"], sub["id"])
    _link_lectures(user["email"])
    return sub


def _subject_or_404(subject_id: str) -> dict:
    sub = CATALOG.get_subject(subject_id)
    if not sub:
        raise HTTPException(status_code=404, detail="No such subject")
    return sub


@app.get("/api/v1/admin/subjects/{subject_id}")
def subject_detail(subject_id: str, user=Depends(require_admin)):
    sub = _subject_or_404(subject_id)
    sub["resources"] = CATALOG.list_resources(subject_id)
    return sub


@app.patch("/api/v1/admin/subjects/{subject_id}")
def update_subject(subject_id: str, body: SubjectRequest, user=Depends(require_admin)):
    old = _subject_or_404(subject_id)
    try:
        sub = CATALOG.update_subject(subject_id, name=body.name, code=body.code, department=body.department,
                                     year=body.year, active=body.active)
    except CatalogError as e:
        _catalog_error(e)
    if body.active is not False:
        _link_lectures(user["email"])
    what = "catalog.subject_removed" if body.active is False else "catalog.subject_changed"
    STORE.log(user["email"], what, old["name"], sub["name"] if sub["name"] != old["name"] else "")
    sub["resources"] = CATALOG.list_resources(subject_id)
    return sub


@app.post("/api/v1/admin/subjects/{subject_id}/topics")
def add_topics(subject_id: str, body: TopicRequest, user=Depends(require_admin)):
    sub = _subject_or_404(subject_id)
    names = body.names or ([body.name] if body.name else [])
    if not names:
        raise HTTPException(status_code=400, detail="Give a topic name")
    added, skipped = [], []
    for n in names:
        if not (n or "").strip():
            continue
        try:
            added.append(CATALOG.add_topic(subject_id, n))
        except CatalogError as e:
            skipped.append(str(e))
    if not added and skipped:
        raise HTTPException(status_code=400, detail=skipped[0])
    STORE.log(user["email"], "catalog.topics_added", sub["name"], ", ".join(t["name"] for t in added)[:200])
    _link_lectures(user["email"])
    return {"added": added, "skipped": skipped}


@app.patch("/api/v1/admin/topics/{topic_id}")
def rename_topic(topic_id: str, body: TopicRequest, user=Depends(require_admin)):
    if not CATALOG.get_topic(topic_id):
        raise HTTPException(status_code=404, detail="No such topic")
    try:
        CATALOG.rename_topic(topic_id, body.name or "")
    except CatalogError as e:
        _catalog_error(e)
    except Exception:
        raise HTTPException(status_code=400, detail="That subject already has a topic with this name")
    return {"success": True}


@app.delete("/api/v1/admin/topics/{topic_id}")
def delete_topic(topic_id: str, user=Depends(require_admin)):
    t = CATALOG.get_topic(topic_id)
    if not t:
        raise HTTPException(status_code=404, detail="No such topic")
    CATALOG.delete_topic(topic_id)
    STORE.log(user["email"], "catalog.topic_removed", t["name"], t["subject_id"])
    return {"success": True}


def _process_resource(rid: str):
    """Reads a resource's text in the background: directly for documents, through the AI models for
    pictures, sound, video and scanned PDFs."""
    files = CATALOG.resource_files(rid)
    if not files:
        return
    CATALOG.update_resource(rid, status="PROCESSING", note="")
    try:
        try:
            text = extract.extract_text(files["original"])
        except extract.NeedsModels:
            if not os.path.exists(REFERENCE_RUNNER):
                raise RuntimeError("Reading pictures, sound, video and scanned PDFs needs the AI pipeline "
                                   "(server/orchestrator/run_reference.py was not found)")
            with _MODEL_JOBS:
                with open(os.path.join(files["dir"], "extract.log"), "w", encoding="utf-8") as log:
                    rc = subprocess.call([sys.executable, REFERENCE_RUNNER, "--file", files["original"],
                                          "--out", files["text"]], stdout=log, stderr=subprocess.STDOUT)
            text = ""
            if os.path.exists(files["text"]):
                text = extract.clean(open(files["text"], encoding="utf-8", errors="replace").read())
            if rc != 0 or not text:
                raise RuntimeError("The AI could not read any text from this file (see extract.log in its folder)")
        if len(text.strip()) < 20:
            raise RuntimeError("No readable text was found in this file")
        with open(files["text"], "w", encoding="utf-8") as f:
            f.write(text)
        CATALOG.update_resource(rid, status="READY", textChars=len(text), note="")
    except Exception as exc:
        CATALOG.update_resource(rid, status="FAILED", note=str(exc)[:300])


def _recover_resources():
    for sub in CATALOG.list_subjects(include_inactive=True):
        for r in CATALOG.list_resources(sub["id"]):
            if r["status"] in ("PENDING", "PROCESSING"):
                threading.Thread(target=_process_resource, args=(r["id"],), daemon=True).start()


@app.post("/api/v1/admin/subjects/{subject_id}/resources")
async def upload_resource(
    subject_id: str,
    file: UploadFile = FastAPIFile(...),
    title: str = Form(""),
    topic_id: str = Form(""),
    user=Depends(require_admin),
):
    """Adds a book, paper, slides, syllabus, picture or video to a subject. Lectures on that subject are
    compared with it. Documents are readable straight away; pictures, sound and video take a few minutes."""
    sub = _subject_or_404(subject_id)
    fname = os.path.basename(file.filename or "resource")
    ext = os.path.splitext(fname)[1].lower()
    if ext not in extract.ACCEPTED_EXTS:
        raise HTTPException(status_code=400, detail=f"Files of type '{ext or 'unknown'}' are not supported. "
                            "Use PDF, Word, PowerPoint, Excel, text, a picture, audio or video.")
    if topic_id and not (CATALOG.get_topic(topic_id) or {}).get("subject_id") == subject_id:
        raise HTTPException(status_code=400, detail="That topic does not belong to this subject")
    rid, rel = CATALOG.new_resource_folder(subject_id)
    dest = os.path.join(CATALOG.abs_folder(rel), fname)
    _save_upload(file, dest)
    size = os.path.getsize(dest)
    if size > MAX_RESOURCE_BYTES:
        shutil.rmtree(CATALOG.abs_folder(rel), ignore_errors=True)
        raise HTTPException(status_code=413, detail=f"File is larger than {MAX_RESOURCE_BYTES // 1048576} MB")
    try:
        res = CATALOG.add_resource(rid, subject_id, topic_id or None,
                                   title.strip() or os.path.splitext(fname)[0], extract.kind_of(fname),
                                   fname, rel, size, user["email"])
    except CatalogError as e:
        shutil.rmtree(CATALOG.abs_folder(rel), ignore_errors=True)
        _catalog_error(e)
    STORE.log(user["email"], "catalog.resource_added", sub["name"], f"{res['title']} ({fname}, {size // 1024} KB)")
    threading.Thread(target=_process_resource, args=(rid,), daemon=True).start()
    return res


def _resource_or_404(rid: str) -> dict:
    r = CATALOG.get_resource(rid)
    if not r:
        raise HTTPException(status_code=404, detail="No such resource")
    return r


@app.patch("/api/v1/admin/resources/{rid}")
def update_resource(rid: str, body: ResourceUpdate, user=Depends(require_admin)):
    r = _resource_or_404(rid)
    if body.topicId:
        t = CATALOG.get_topic(body.topicId)
        if not t or t["subject_id"] != r["subjectId"]:
            raise HTTPException(status_code=400, detail="That topic does not belong to this subject")
    fields = {}
    if body.title is not None:
        fields["title"] = body.title.strip() or r["title"]
    if body.topicId is not None:
        fields["topicId"] = body.topicId or None
    CATALOG.update_resource(rid, **fields)
    return CATALOG.get_resource(rid)


@app.delete("/api/v1/admin/resources/{rid}")
def delete_resource(rid: str, user=Depends(require_admin)):
    r = CATALOG.delete_resource(rid)
    if not r:
        raise HTTPException(status_code=404, detail="No such resource")
    STORE.log(user["email"], "catalog.resource_removed", r["title"], r["filename"])
    return {"success": True}


@app.post("/api/v1/admin/resources/{rid}/retry")
def retry_resource(rid: str, user=Depends(require_admin)):
    r = _resource_or_404(rid)
    if r["status"] == "PROCESSING":
        raise HTTPException(status_code=409, detail="Still being read")
    threading.Thread(target=_process_resource, args=(rid,), daemon=True).start()
    return {"success": True}


@app.get("/api/v1/admin/resources/{rid}/file")
def resource_file(rid: str, user=Depends(require_admin)):
    r = _resource_or_404(rid)
    return FileResponse(CATALOG.resource_files(rid)["original"], filename=r["filename"])


@app.get("/api/v1/admin/resources/{rid}/text", response_class=PlainTextResponse)
def resource_text(rid: str, chars: int = 6000, user=Depends(require_admin)):
    """The beginning of the text the AI reads from this resource (to check it was read properly)."""
    _resource_or_404(rid)
    try:
        with open(CATALOG.resource_files(rid)["text"], encoding="utf-8", errors="replace") as f:
            return f.read(max(200, min(chars, 50000)))
    except OSError:
        return ""


@app.get("/api/v1/users/{email}/subjects")
def staff_subjects(email: str, user=Depends(require_admin_or_hod)):
    acct = _account_or_404(email)
    if not _in_scope(user, acct):
        raise HTTPException(status_code=403, detail="That person is not in your department")
    return {"subjectIds": CATALOG.staff_subject_ids(acct["id"]), "subjects": _assignments(acct["id"])}


@app.put("/api/v1/users/{email}/subjects")
def set_staff_subjects(email: str, body: StaffSubjectsRequest, user=Depends(require_admin)):
    """Sets the subjects (each one a department + year) this staff member teaches. They can record only these."""
    acct = _account_or_404(email)
    if acct["role"] != "teacher":
        raise HTTPException(status_code=400, detail="Only staff teach subjects")
    CATALOG.set_staff_subjects(acct["id"], body.subjectIds)
    now = _assignments(acct["id"])
    STORE.log(user["email"], "staff.subjects_set", acct["email"],
              ", ".join(f"{a['name']} ({a['department']}, {a['yearLabel']})" for a in now)[:200] or "none")
    return {"subjectIds": CATALOG.staff_subject_ids(acct["id"]), "subjects": now}


_recover_resources()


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
    print(f"  Database: {STORE.db_path}  (backups in {STORE.backup_dir})")
    print("  First start of a fresh install: admin@edge.school/admin123, teacher@edge.school/teacher123 (change them)")
    print("=" * 55 + "\n")
    uvicorn.run(app, host="0.0.0.0", port=PORT, reload=False)
