"""
BoardSYNC data store
====================
One SQLite file (sessions/boardsync.db) holds everything that used to live in four JSON files:

  users              staff accounts (PBKDF2 password hashes, role, active flag, last login)
  tokens             login sessions (only a SHA-256 of each token is stored, with an expiry date)
  lectures           one row per recorded lecture, owned by one staff member
  reports            every report ever produced for a lecture (Re-analyse adds a new version)
  notification_reads when each person last opened their notifications
  audit_log          who did what (sign-ins, account changes, uploads, backups...)

Files that are too big for a database (board frames, audio, transcripts) stay on disk, one folder
per staff member:

  sessions/staff/<name>__<user id>/<date>_<session id>/ ...
  sessions/staff/_unassigned/...             lectures whose teacher could not be matched to an account
  sessions/backups/boardsync-<time>.db       automatic and manual database backups

Nothing here deletes a report: accounts are deactivated rather than removed, and old report versions
are kept.
"""

import contextlib
import datetime
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
from typing import Callable, Optional

TOKEN_DAYS = 90               # a board stays signed in this long without being used
UNASSIGNED = "_unassigned"

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  name TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'teacher' CHECK(role IN ('admin','hod','teacher')),
  school TEXT NOT NULL DEFAULT '',
  department TEXT NOT NULL DEFAULT '',
  subject TEXT NOT NULL DEFAULT '',
  password_hash TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  must_change_password INTEGER NOT NULL DEFAULT 0,
  folder TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  last_login_at INTEGER,
  deactivated_at INTEGER
);

CREATE TABLE IF NOT EXISTS tokens(
  token_hash TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  created_at INTEGER NOT NULL,
  last_used_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  device TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_tokens_user ON tokens(user_id);

CREATE TABLE IF NOT EXISTS lectures(
  session_id TEXT PRIMARY KEY,
  owner_id TEXT REFERENCES users(id),
  uploaded_by TEXT NOT NULL DEFAULT '',
  teacher_name TEXT NOT NULL DEFAULT '',
  subject TEXT NOT NULL DEFAULT '',
  class_room TEXT NOT NULL DEFAULT '',
  department TEXT NOT NULL DEFAULT '',
  topic TEXT NOT NULL DEFAULT '',
  date_ms INTEGER NOT NULL,
  duration_s INTEGER NOT NULL DEFAULT 0,
  image_count INTEGER NOT NULL DEFAULT 0,
  has_audio INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL,
  score REAL,
  finished_at INTEGER,
  source TEXT NOT NULL DEFAULT '',
  teacher_id TEXT NOT NULL DEFAULT '',
  folder TEXT NOT NULL,
  media_cleared_at INTEGER
);
CREATE INDEX IF NOT EXISTS ix_lectures_owner ON lectures(owner_id, date_ms DESC);
CREATE INDEX IF NOT EXISTS ix_lectures_date ON lectures(date_ms DESC);

CREATE TABLE IF NOT EXISTS reports(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL REFERENCES lectures(session_id),
  version INTEGER NOT NULL,
  created_at INTEGER NOT NULL,
  overall_score REAL,
  report_json TEXT NOT NULL,
  evaluation_json TEXT,
  UNIQUE(session_id, version)
);

CREATE TABLE IF NOT EXISTS notification_reads(
  user_id TEXT PRIMARY KEY REFERENCES users(id),
  last_read_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts INTEGER NOT NULL,
  actor TEXT NOT NULL DEFAULT '',
  action TEXT NOT NULL,
  target TEXT NOT NULL DEFAULT '',
  detail TEXT NOT NULL DEFAULT '',
  ip TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_audit_ts ON audit_log(ts DESC);
"""

# API field name -> lectures column (used by update_lecture)
_LECTURE_COLS = {
    "teacherName": "teacher_name", "subject": "subject", "classRoom": "class_room", "department": "department",
    "topic": "topic", "date": "date_ms", "durationSeconds": "duration_s", "imageCount": "image_count",
    "hasAudio": "has_audio", "status": "status", "score": "score", "finishedAt": "finished_at",
    "source": "source", "teacherId": "teacher_id", "uploadedBy": "uploaded_by", "ownerId": "owner_id",
    "folder": "folder", "mediaClearedAt": "media_cleared_at", "subjectId": "subject_id", "topicId": "topic_id",
    "year": "year",
}


def now_ms() -> int:
    return int(time.time() * 1000)


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:40] or "staff"


def norm_name(text: str) -> str:
    """'Dr. A. Kumar ' and 'dr a kumar' compare equal."""
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _folder_size(path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


class Store:
    def __init__(self, sessions_dir: str):
        self.dir = os.path.abspath(sessions_dir)
        self.db_path = os.path.join(self.dir, "boardsync.db")
        self.backup_dir = os.path.join(self.dir, "backups")
        self.staff_root = os.path.join(self.dir, "staff")
        os.makedirs(self.backup_dir, exist_ok=True)
        os.makedirs(self.staff_root, exist_ok=True)
        os.makedirs(os.path.join(self.staff_root, UNASSIGNED), exist_ok=True)
        self._move_lock = threading.Lock()
        with self.conn() as c:
            c.executescript(SCHEMA)
            c.execute("PRAGMA journal_mode=WAL")
            have = {r["name"] for r in c.execute("PRAGMA table_info(lectures)")}
            for col, typ in (("subject_id", "TEXT"), ("topic_id", "TEXT"), ("year", "INTEGER NOT NULL DEFAULT 0")):
                if col not in have:                          # added with the catalogue
                    c.execute(f"ALTER TABLE lectures ADD COLUMN {col} {typ}")

    # ── connection ───────────────────────────────────────────────
    @contextlib.contextmanager
    def conn(self):
        c = sqlite3.connect(self.db_path, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    def get_meta(self, key: str) -> Optional[str]:
        with self.conn() as c:
            r = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return r["value"] if r else None

    def set_meta(self, key: str, value: str):
        with self.conn() as c:
            c.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      (key, value))

    # ── paths ────────────────────────────────────────────────────
    def abs_path(self, rel: str) -> str:
        p = os.path.abspath(os.path.join(self.dir, rel))
        if not (p == self.dir or p.startswith(self.dir + os.sep)):
            raise ValueError("path escapes the sessions folder")
        return p

    def staff_folder_rel(self, user: Optional[dict]) -> str:
        return os.path.join("staff", user["folder"] if user else UNASSIGNED)

    def new_lecture_folder(self, owner: Optional[dict], session_id: str, date_ms: Optional[int] = None) -> str:
        """Creates and returns (relative path of) the folder for a new lecture."""
        day = datetime.datetime.fromtimestamp((date_ms or now_ms()) / 1000).strftime("%Y-%m-%d")
        base = os.path.join(self.staff_folder_rel(owner), f"{day}_{session_id}")
        rel, n = base, 1
        while os.path.exists(self.abs_path(rel)):
            n += 1
            rel = f"{base}-{n}"
        os.makedirs(self.abs_path(rel), exist_ok=True)
        return rel

    # ── users ────────────────────────────────────────────────────
    @staticmethod
    def _user(r) -> Optional[dict]:
        if r is None:
            return None
        d = dict(r)
        d["active"] = bool(d["active"])
        d["must_change_password"] = bool(d["must_change_password"])
        return d

    def user_by_email(self, email: str) -> Optional[dict]:
        with self.conn() as c:
            return self._user(c.execute("SELECT * FROM users WHERE email=?", ((email or "").strip().lower(),)).fetchone())

    def user_by_id(self, uid: str) -> Optional[dict]:
        with self.conn() as c:
            return self._user(c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())

    def list_users(self, include_inactive: bool = False) -> list:
        q = "SELECT * FROM users" + ("" if include_inactive else " WHERE active=1") + " ORDER BY role, name COLLATE NOCASE"
        with self.conn() as c:
            return [self._user(r) for r in c.execute(q).fetchall()]

    def count_active_admins(self) -> int:
        with self.conn() as c:
            return c.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND active=1").fetchone()[0]

    def create_user(self, name: str, email: str, password_hash: str, role: str = "teacher", school: str = "",
                    department: str = "", subject: str = "", must_change: bool = False,
                    user_id: Optional[str] = None) -> dict:
        uid = user_id or f"usr-{secrets.token_hex(3)}"
        folder = f"{slugify(name)}__{uid}"
        with self.conn() as c:
            c.execute(
                "INSERT INTO users(id,email,name,role,school,department,subject,password_hash,active,"
                "must_change_password,folder,created_at) VALUES(?,?,?,?,?,?,?,?,1,?,?,?)",
                (uid, email.strip().lower(), name.strip(), role, school, department, subject, password_hash,
                 int(must_change), folder, now_ms()))
        os.makedirs(os.path.join(self.staff_root, folder), exist_ok=True)
        return self.user_by_id(uid)

    def update_user(self, uid: str, **fields) -> Optional[dict]:
        allowed = {"name", "role", "school", "department", "subject", "active", "must_change_password",
                   "password_hash", "last_login_at", "deactivated_at"}
        sets, vals = [], []
        for k, v in fields.items():
            if k not in allowed:
                raise ValueError(f"cannot update {k}")
            sets.append(f"{k}=?")
            vals.append(int(v) if isinstance(v, bool) else v)
        if sets:
            with self.conn() as c:
                c.execute(f"UPDATE users SET {','.join(sets)} WHERE id=?", (*vals, uid))
        return self.user_by_id(uid)

    # ── login tokens ─────────────────────────────────────────────
    @staticmethod
    def _hash_token(raw: str) -> str:
        return hashlib.sha256(raw.encode()).hexdigest()

    def create_token(self, uid: str, device: str = "", raw: Optional[str] = None) -> str:
        raw = raw or secrets.token_hex(32)
        now = now_ms()
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO tokens(token_hash,user_id,created_at,last_used_at,expires_at,device) "
                      "VALUES(?,?,?,?,?,?)",
                      (self._hash_token(raw), uid, now, now, now + TOKEN_DAYS * 86_400_000, device[:120]))
        return raw

    def user_for_token(self, raw: str) -> Optional[dict]:
        if not raw:
            return None
        h, now = self._hash_token(raw), now_ms()
        with self.conn() as c:
            r = c.execute("SELECT u.*, t.last_used_at AS _lu FROM tokens t JOIN users u ON u.id=t.user_id "
                          "WHERE t.token_hash=? AND t.expires_at>? AND u.active=1", (h, now)).fetchone()
            if r is None:
                return None
            if now - r["_lu"] > 300_000:        # refresh "last used" and the expiry at most every 5 minutes
                c.execute("UPDATE tokens SET last_used_at=?, expires_at=? WHERE token_hash=?",
                          (now, now + TOKEN_DAYS * 86_400_000, h))
        d = self._user(r)
        d.pop("_lu", None)
        return d

    def delete_token(self, raw: str):
        with self.conn() as c:
            c.execute("DELETE FROM tokens WHERE token_hash=?", (self._hash_token(raw),))

    def delete_user_tokens(self, uid: str):
        with self.conn() as c:
            c.execute("DELETE FROM tokens WHERE user_id=?", (uid,))

    def purge_expired_tokens(self):
        with self.conn() as c:
            c.execute("DELETE FROM tokens WHERE expires_at<?", (now_ms(),))

    # ── lectures ─────────────────────────────────────────────────
    _LECTURE_SELECT = ("SELECT l.*, u.email AS owner_email, u.name AS owner_name FROM lectures l "
                       "LEFT JOIN users u ON u.id=l.owner_id")

    @staticmethod
    def lecture_dict(r) -> Optional[dict]:
        """A lecture in the shape the Android app and the monitor have always received."""
        if r is None:
            return None
        d = {
            "sessionId": r["session_id"], "teacherName": r["teacher_name"], "subject": r["subject"],
            "classRoom": r["class_room"], "department": r["department"], "date": r["date_ms"],
            "durationSeconds": r["duration_s"], "imageCount": r["image_count"], "status": r["status"],
            "score": r["score"], "topic": r["topic"], "source": r["source"], "hasAudio": bool(r["has_audio"]),
            "uploadedBy": r["uploaded_by"], "ownerId": r["owner_id"], "ownerEmail": r["owner_email"] or "",
            "ownerName": r["owner_name"] or "", "mediaCleared": r["media_cleared_at"] is not None,
            "subjectId": r["subject_id"] or "", "topicId": r["topic_id"] or "", "year": r["year"] or 0,
        }
        if r["teacher_id"]:
            d["teacherId"] = r["teacher_id"]
        if r["finished_at"]:
            d["finishedAt"] = r["finished_at"]
        return d

    def add_lecture(self, session_id: str, folder: str, owner_id: Optional[str], **f) -> dict:
        row = {
            "teacher_name": f.get("teacherName", ""), "subject": f.get("subject", ""),
            "class_room": f.get("classRoom", ""), "department": f.get("department", ""),
            "topic": f.get("topic", ""), "date_ms": f.get("date") or now_ms(),
            "duration_s": int(f.get("durationSeconds") or 0), "image_count": int(f.get("imageCount") or 0),
            "has_audio": int(bool(f.get("hasAudio", True))), "status": f.get("status", "UPLOADED"),
            "score": f.get("score"), "finished_at": f.get("finishedAt"), "source": f.get("source", ""),
            "teacher_id": f.get("teacherId", ""), "uploaded_by": f.get("uploadedBy", ""),
            "subject_id": f.get("subjectId") or None, "topic_id": f.get("topicId") or None,
            "year": int(f.get("year") or 0),
        }
        with self.conn() as c:
            c.execute(
                "INSERT INTO lectures(session_id,owner_id,folder," + ",".join(row) + ") VALUES(?,?,?," +
                ",".join("?" * len(row)) + ")", (session_id, owner_id, folder, *row.values()))
        return self.get_lecture(session_id)

    def get_lecture(self, session_id: str) -> Optional[dict]:
        with self.conn() as c:
            return self.lecture_dict(c.execute(self._LECTURE_SELECT + " WHERE l.session_id=?", (session_id,)).fetchone())

    def lecture_folder(self, session_id: str) -> Optional[str]:
        with self.conn() as c:
            r = c.execute("SELECT folder FROM lectures WHERE session_id=?", (session_id,)).fetchone()
        return self.abs_path(r["folder"]) if r else None

    def update_lecture(self, session_id: str, **fields):
        sets, vals = [], []
        for k, v in fields.items():
            sets.append(f"{_LECTURE_COLS[k]}=?")
            vals.append(int(v) if isinstance(v, bool) else v)
        if sets:
            with self.conn() as c:
                c.execute(f"UPDATE lectures SET {','.join(sets)} WHERE session_id=?", (*vals, session_id))

    def list_lectures(self, user: Optional[dict] = None, owner_id: Optional[str] = None,
                      unassigned_only: bool = False) -> list:
        """What `user` may see, newest first. Admins see everything; staff see their own lectures
        (and lectures they uploaded that no account owns yet)."""
        where, args = [], []
        if owner_id:
            where.append("l.owner_id=?")
            args.append(owner_id)
        if unassigned_only:
            where.append("l.owner_id IS NULL")
        if user is not None and user.get("role") == "hod":
            # a head of department sees their department's staff and the lectures given to its classes
            where.append("(u.department = ? COLLATE NOCASE OR l.department = ? COLLATE NOCASE)")
            args += [user["department"] or "-", user["department"] or "-"]
        elif user is not None and user.get("role") != "admin":
            where.append("(l.owner_id=? OR (l.owner_id IS NULL AND l.uploaded_by=?))")
            args += [user["id"], user["email"]]
        q = self._LECTURE_SELECT + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY l.date_ms DESC"
        with self.conn() as c:
            return [self.lecture_dict(r) for r in c.execute(q, args).fetchall()]

    def visible_lecture(self, user: dict, session_id: str) -> Optional[dict]:
        s = self.get_lecture(session_id)
        if s is None:
            return None
        if user.get("role") == "admin":
            return s
        if user.get("role") == "hod":
            dept = (user.get("department") or "").strip().lower()
            owner = self.user_by_id(s["ownerId"]) if s["ownerId"] else None
            if dept and (s["department"].strip().lower() == dept or (owner and owner["department"].strip().lower() == dept)):
                return s
            return None
        if s["ownerId"] == user["id"] or (s["ownerId"] is None and s["uploadedBy"] == user["email"]):
            return s
        return None

    def set_lecture_owner(self, session_id: str, owner: Optional[dict]) -> str:
        """Gives a lecture to a staff member and moves its folder into theirs. Returns the new folder."""
        with self._move_lock:
            with self.conn() as c:
                r = c.execute("SELECT folder, date_ms FROM lectures WHERE session_id=?", (session_id,)).fetchone()
            if r is None:
                raise KeyError(session_id)
            old_rel = r["folder"]
            target_parent = self.staff_folder_rel(owner)
            if os.path.dirname(old_rel) != target_parent:
                leaf = os.path.basename(old_rel)
                if not re.match(r"^\d{4}-\d{2}-\d{2}_", leaf):           # old layout: sessions/<id>/
                    day = datetime.datetime.fromtimestamp(r["date_ms"] / 1000).strftime("%Y-%m-%d")
                    leaf = f"{day}_{leaf}"
                new_rel = os.path.join(target_parent, leaf)
                n = 1
                while os.path.exists(self.abs_path(new_rel)):
                    n += 1
                    new_rel = os.path.join(target_parent, f"{leaf}-{n}")
                os.makedirs(self.abs_path(target_parent), exist_ok=True)
                if os.path.isdir(self.abs_path(old_rel)):
                    shutil.move(self.abs_path(old_rel), self.abs_path(new_rel))
                old_rel = new_rel
            with self.conn() as c:
                c.execute("UPDATE lectures SET owner_id=?, folder=? WHERE session_id=?",
                          (owner["id"] if owner else None, old_rel, session_id))
            return old_rel

    # ── reports (every version kept) ─────────────────────────────
    def save_report(self, session_id: str, report: dict, evaluation: Optional[dict]) -> int:
        with self.conn() as c:
            v = c.execute("SELECT COALESCE(MAX(version),0)+1 FROM reports WHERE session_id=?", (session_id,)).fetchone()[0]
            c.execute("INSERT INTO reports(session_id,version,created_at,overall_score,report_json,evaluation_json) "
                      "VALUES(?,?,?,?,?,?)",
                      (session_id, v, now_ms(), report.get("overallScore"), json.dumps(report),
                       json.dumps(evaluation) if evaluation is not None else None))
        return v

    def latest_report(self, session_id: str) -> Optional[dict]:
        with self.conn() as c:
            r = c.execute("SELECT * FROM reports WHERE session_id=? ORDER BY version DESC LIMIT 1", (session_id,)).fetchone()
        if r is None:
            return None
        return {"version": r["version"], "createdAt": r["created_at"], "report": json.loads(r["report_json"]),
                "evaluation": json.loads(r["evaluation_json"]) if r["evaluation_json"] else None}

    def report_versions(self, session_id: str) -> list:
        with self.conn() as c:
            return [{"version": r["version"], "createdAt": r["created_at"], "score": r["overall_score"]}
                    for r in c.execute("SELECT version,created_at,overall_score FROM reports WHERE session_id=? "
                                       "ORDER BY version", (session_id,)).fetchall()]

    def report_version(self, session_id: str, version: int) -> Optional[dict]:
        with self.conn() as c:
            r = c.execute("SELECT * FROM reports WHERE session_id=? AND version=?", (session_id, version)).fetchone()
        if r is None:
            return None
        return {"version": r["version"], "createdAt": r["created_at"], "report": json.loads(r["report_json"]),
                "evaluation": json.loads(r["evaluation_json"]) if r["evaluation_json"] else None}

    def has_report(self, session_id: str) -> bool:
        with self.conn() as c:
            return c.execute("SELECT 1 FROM reports WHERE session_id=? LIMIT 1", (session_id,)).fetchone() is not None

    def reports_for_owner(self, owner_id: str) -> list:
        """Latest report of each of one staff member's lectures (used by the export)."""
        out = []
        for s in self.list_lectures(owner_id=owner_id):
            lr = self.latest_report(s["sessionId"])
            out.append({"lecture": s, "report": lr})
        return out

    # ── notifications ────────────────────────────────────────────
    def last_read(self, uid: str) -> int:
        with self.conn() as c:
            r = c.execute("SELECT last_read_ms FROM notification_reads WHERE user_id=?", (uid,)).fetchone()
        return r["last_read_ms"] if r else 0

    def mark_read(self, uid: str):
        with self.conn() as c:
            c.execute("INSERT INTO notification_reads(user_id,last_read_ms) VALUES(?,?) "
                      "ON CONFLICT(user_id) DO UPDATE SET last_read_ms=excluded.last_read_ms", (uid, now_ms()))

    # ── activity log ─────────────────────────────────────────────
    def log(self, actor: str, action: str, target: str = "", detail: str = "", ip: str = ""):
        try:
            with self.conn() as c:
                c.execute("INSERT INTO audit_log(ts,actor,action,target,detail,ip) VALUES(?,?,?,?,?,?)",
                          (now_ms(), actor or "", action, target or "", (detail or "")[:500], ip or ""))
        except Exception as exc:              # logging must never break a request
            print(f"[AUDIT] could not write: {exc}")

    def recent_audit(self, limit: int = 200, actor: Optional[str] = None) -> list:
        q, args = "SELECT * FROM audit_log", []
        if actor:
            q += " WHERE actor=?"
            args.append(actor)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(max(1, min(limit, 1000)))
        with self.conn() as c:
            return [dict(r) for r in c.execute(q, args).fetchall()]

    # ── numbers for the Staff / Data pages ───────────────────────
    def staff_summaries(self) -> list:
        """One row per account with its lecture numbers (admin view)."""
        out = []
        with self.conn() as c:
            lec = {}
            for r in c.execute("SELECT owner_id, COUNT(*) n, "
                               "SUM(status='COMPLETED') done, SUM(status='FAILED') failed, "
                               "SUM(status='PROCESSING') running, MAX(date_ms) last FROM lectures "
                               "WHERE owner_id IS NOT NULL GROUP BY owner_id").fetchall():
                lec[r["owner_id"]] = dict(r)
            scores = {}
            for r in c.execute("SELECT owner_id, score FROM lectures WHERE owner_id IS NOT NULL AND score IS NOT NULL "
                               "ORDER BY date_ms DESC").fetchall():
                scores.setdefault(r["owner_id"], []).append(r["score"])
        for u in self.list_users(include_inactive=True):
            l = lec.get(u["id"], {})
            sc = scores.get(u["id"], [])
            out.append({
                "id": u["id"], "name": u["name"], "email": u["email"], "role": u["role"], "school": u["school"],
                "department": u["department"], "subject": u["subject"], "active": u["active"],
                "mustChangePassword": u["must_change_password"], "createdAt": u["created_at"],
                "lastLoginAt": u["last_login_at"], "lectures": l.get("n", 0), "completed": l.get("done") or 0,
                "failed": l.get("failed") or 0, "processing": l.get("running") or 0, "lastLectureAt": l.get("last"),
                "avgScore": round(sum(sc) / len(sc), 1) if sc else None,
                "latestScore": sc[0] if sc else None,
                "trend": round(sc[0] - sc[1], 1) if len(sc) > 1 else 0.0,
                "storageBytes": _folder_size(os.path.join(self.staff_root, u["folder"])),
                "folder": os.path.join("staff", u["folder"]),
            })
        return out

    def unassigned_summary(self) -> dict:
        with self.conn() as c:
            n = c.execute("SELECT COUNT(*) FROM lectures WHERE owner_id IS NULL").fetchone()[0]
        return {"lectures": n, "storageBytes": _folder_size(os.path.join(self.staff_root, UNASSIGNED)),
                "folder": os.path.join("staff", UNASSIGNED)}

    def overview(self) -> dict:
        with self.conn() as c:
            counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                      for t in ("users", "lectures", "reports", "tokens", "audit_log")}
        backups = self.list_backups()
        return {
            "database": {"file": self.db_path, "bytes": os.path.getsize(self.db_path) if os.path.exists(self.db_path) else 0,
                         "counts": counts},
            "storage": {"staffBytes": _folder_size(self.staff_root), "root": self.dir},
            "backups": {"dir": self.backup_dir, "count": len(backups), "latest": backups[0] if backups else None},
        }

    # ── backups ──────────────────────────────────────────────────
    def backup_now(self, keep: int = 14) -> dict:
        name = datetime.datetime.now().strftime("boardsync-%Y%m%d-%H%M%S.db")
        dest = os.path.join(self.backup_dir, name)
        src = sqlite3.connect(self.db_path, timeout=30)
        try:
            dst = sqlite3.connect(dest)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        for old in self.list_backups()[keep:]:
            try:
                os.remove(os.path.join(self.backup_dir, old["name"]))
            except OSError:
                pass
        return {"name": name, "bytes": os.path.getsize(dest), "createdAt": int(os.path.getmtime(dest) * 1000)}

    def list_backups(self) -> list:
        items = []
        try:
            for n in os.listdir(self.backup_dir):
                if n.startswith("boardsync-") and n.endswith(".db"):
                    p = os.path.join(self.backup_dir, n)
                    items.append({"name": n, "bytes": os.path.getsize(p), "createdAt": int(os.path.getmtime(p) * 1000)})
        except OSError:
            pass
        return sorted(items, key=lambda b: -b["createdAt"])

    # ── one-time import of the old JSON files ────────────────────
    def import_legacy(self, seed_users: Callable[[], list]) -> dict:
        """Moves users.json / tokens.json / sessions_db.json / notifications_read.json into the database.
        The old files are copied to sessions/_legacy_json_backup/ first and are never deleted."""
        if self.get_meta("legacy_imported"):
            return {"imported": False}
        names = ("users.json", "tokens.json", "sessions_db.json", "notifications_read.json")
        legacy = {n: os.path.join(self.dir, n) for n in names if os.path.exists(os.path.join(self.dir, n))}
        if legacy:
            bk = os.path.join(self.dir, "_legacy_json_backup")
            os.makedirs(bk, exist_ok=True)
            for n, p in legacy.items():
                shutil.copy2(p, os.path.join(bk, n))

        def read(n):
            try:
                with open(legacy[n], encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return None

        report = {"imported": True, "users": 0, "lectures": 0, "tokens": 0, "skipped": []}
        users_json = read("users.json") if "users.json" in legacy else None
        if users_json:
            for email, u in users_json.items():
                try:
                    self.create_user(u.get("name") or email, email, u["hashed_password"], u.get("role", "teacher"),
                                     u.get("school", ""), u.get("department", ""), u.get("subject", ""),
                                     user_id=u.get("id"))
                    report["users"] += 1
                except Exception as exc:
                    report["skipped"].append(f"user {email}: {exc}")
        elif self.count_active_admins() == 0:
            for u in seed_users():
                self.create_user(u["name"], u["email"], u["password_hash"], u["role"], u.get("school", ""),
                                 u.get("department", ""), u.get("subject", ""), must_change=True, user_id=u["id"])
                report["users"] += 1

        tokens_json = read("tokens.json") if "tokens.json" in legacy else None
        for raw, pub in (tokens_json or {}).items():
            u = self.user_by_email(pub.get("email", ""))
            if u:
                self.create_token(u["id"], device="migrated", raw=raw)
                report["tokens"] += 1

        sessions_json = read("sessions_db.json") if "sessions_db.json" in legacy else None
        by_name = {}
        for u in self.list_users():
            by_name.setdefault(norm_name(u["name"]), []).append(u)
        for s in sessions_json or []:
            try:
                owner = self.user_by_email(s.get("uploadedBy", ""))
                if owner and owner["role"] != "teacher":
                    owner = None                # a board signed in as admin recorded it for someone else
                tn = by_name.get(norm_name(s.get("teacherName", "")), [])
                if len(tn) == 1:
                    owner = tn[0]               # the teacher named on the lecture owns it
                legacy_dir = os.path.join(self.dir, s["sessionId"])
                self.add_lecture(
                    s["sessionId"], s["sessionId"], owner["id"] if owner else None,
                    teacherName=s.get("teacherName", ""), subject=s.get("subject", ""),
                    classRoom=s.get("classRoom", ""), department=s.get("department", ""), topic=s.get("topic", ""),
                    date=s.get("date"), durationSeconds=s.get("durationSeconds"), imageCount=s.get("imageCount"),
                    hasAudio=s.get("hasAudio", True), status=s.get("status", "UPLOADED"), score=s.get("score"),
                    finishedAt=s.get("finishedAt"), source=s.get("source", ""), teacherId=s.get("teacherId", ""),
                    uploadedBy=s.get("uploadedBy", ""))
                if not os.path.isdir(legacy_dir):
                    os.makedirs(legacy_dir, exist_ok=True)
                report["lectures"] += 1
            except Exception as exc:
                report["skipped"].append(f"lecture {s.get('sessionId')}: {exc}")

        reads = read("notifications_read.json") if "notifications_read.json" in legacy else None
        for email, ts in (reads or {}).items():
            u = self.user_by_email(email)
            if u:
                with self.conn() as c:
                    c.execute("INSERT OR REPLACE INTO notification_reads(user_id,last_read_ms) VALUES(?,?)", (u["id"], int(ts)))

        self.set_meta("legacy_imported", str(now_ms()))
        return report

    def claim_unassigned_for(self, user: dict) -> list:
        """After an account is created: lectures nobody owns whose teacher name is this person's move to them."""
        key, claimed = norm_name(user["name"]), []
        for s in self.list_lectures(unassigned_only=True):
            if norm_name(s["teacherName"]) == key:
                self.set_lecture_owner(s["sessionId"], user)
                claimed.append(s["sessionId"])
        return claimed

    def organise_folders(self) -> int:
        """Moves any lecture folder that is not yet inside its owner's staff folder (old layout: sessions/<id>/).
        Folders are only ever renamed, never copied or deleted; a lecture whose folder is missing is left alone."""
        moved = 0
        with self.conn() as c:
            rows = c.execute("SELECT session_id, owner_id, folder, date_ms FROM lectures").fetchall()
        for r in rows:
            owner = self.user_by_id(r["owner_id"]) if r["owner_id"] else None
            parent = self.staff_folder_rel(owner)
            if os.path.dirname(r["folder"]) == parent:
                continue
            src = self.abs_path(r["folder"])
            if not os.path.isdir(src):
                continue
            try:
                self.set_lecture_owner(r["session_id"], owner)
                moved += 1
            except Exception as exc:
                print(f"[STORE] could not move {r['session_id']}: {exc}")
        return moved

    def folder_size(self, rel: str) -> int:
        return _folder_size(self.abs_path(rel))
