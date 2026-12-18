"""
The admin-managed catalogue: the lists a teacher picks from before recording, and the reference
material each subject is checked against.

    departments               the college's departments (CSE, ECE ...); staff and HODs belong to one
    classrooms                a plain list (options)
    subjects                  name, code, department and year of the batch (1st-4th); each has topics and
                              reference resources. "Operating Systems, CSE, 3rd year" is one subject.
    resources                 a book, paper, slides, syllabus, image, video... stored per subject;
                              its extracted text is what a lecture on that subject is compared with
    staff_subjects            which subjects a staff member teaches (and so can record). Nothing assigned = nothing to record.

Lives in the same SQLite file as the rest (see store.py). Files are under sessions/resources/<subject>/<resource>/.
"""

import os
import re
import shutil
import secrets
from typing import Optional

from store import now_ms, norm_name

SCHEMA = """
CREATE TABLE IF NOT EXISTS options(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL CHECK(kind IN ('classroom')),
  name TEXT NOT NULL COLLATE NOCASE,
  UNIQUE(kind, name)
);

CREATE TABLE IF NOT EXISTS departments(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  code TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS subjects(
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL COLLATE NOCASE,
  code TEXT NOT NULL DEFAULT '',
  department TEXT NOT NULL COLLATE NOCASE,
  year INTEGER NOT NULL CHECK(year BETWEEN 1 AND 4),
  active INTEGER NOT NULL DEFAULT 1,
  created_at INTEGER NOT NULL,
  UNIQUE(name, department, year)
);

CREATE TABLE IF NOT EXISTS topics(
  id TEXT PRIMARY KEY,
  subject_id TEXT NOT NULL REFERENCES subjects(id),
  name TEXT NOT NULL,
  sort INTEGER NOT NULL DEFAULT 0,
  UNIQUE(subject_id, name COLLATE NOCASE)
);

CREATE TABLE IF NOT EXISTS resources(
  id TEXT PRIMARY KEY,
  subject_id TEXT NOT NULL REFERENCES subjects(id),
  topic_id TEXT REFERENCES topics(id),
  title TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'document',
  filename TEXT NOT NULL,
  folder TEXT NOT NULL,
  size INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'PENDING',
  note TEXT NOT NULL DEFAULT '',
  text_chars INTEGER NOT NULL DEFAULT 0,
  uploaded_by TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_resources_subject ON resources(subject_id);

CREATE TABLE IF NOT EXISTS staff_subjects(
  user_id TEXT NOT NULL REFERENCES users(id),
  subject_id TEXT NOT NULL REFERENCES subjects(id),
  PRIMARY KEY(user_id, subject_id)
);
"""

OPTION_KINDS = ("classroom",)
YEAR_LABELS = {1: "1st year", 2: "2nd year", 3: "3rd year", 4: "4th year"}


class CatalogError(ValueError):
    """A request the catalogue refuses; the message is meant for the person."""


def _clean(name: str, what: str, limit: int = 120) -> str:
    name = re.sub(r"\s+", " ", (name or "").strip())
    if not name:
        raise CatalogError(f"{what} cannot be empty")
    if len(name) > limit:
        raise CatalogError(f"{what} is too long (max {limit} characters)")
    return name


class Catalog:
    def __init__(self, store):
        self.store = store
        self.root = os.path.join(store.dir, "resources")
        os.makedirs(self.root, exist_ok=True)
        with store.conn() as c:
            c.executescript(SCHEMA)

    def conn(self):
        return self.store.conn()

    # ── departments ──────────────────────────────────────────────
    def departments(self) -> list:
        with self.conn() as c:
            rows = c.execute("SELECT * FROM departments ORDER BY name COLLATE NOCASE").fetchall()
            out = []
            for r in rows:
                out.append({
                    "id": r["id"], "name": r["name"], "code": r["code"],
                    "staff": c.execute("SELECT COUNT(*) FROM users WHERE role='teacher' AND active=1 AND department=?",
                                       (r["name"],)).fetchone()[0],
                    "hods": [{"name": u["name"], "email": u["email"]} for u in c.execute(
                        "SELECT name,email FROM users WHERE role='hod' AND active=1 AND department=?", (r["name"],))],
                    "subjects": c.execute("SELECT COUNT(*) FROM subjects WHERE active=1 AND department=?",
                                          (r["name"],)).fetchone()[0],
                })
        return out

    def department_names(self) -> list:
        with self.conn() as c:
            return [r["name"] for r in c.execute("SELECT name FROM departments ORDER BY name COLLATE NOCASE")]

    def canonical_department(self, name: str) -> str:
        """The department's name as stored (any capitalisation accepted); CatalogError when it is not in the list."""
        name = (name or "").strip()
        with self.conn() as c:
            r = c.execute("SELECT name FROM departments WHERE name=?", (name,)).fetchone()
        if not r:
            raise CatalogError(f"'{name}' is not a department. Add it under Departments first." if name
                               else "Choose a department")
        return r["name"]

    def add_department(self, name: str, code: str = "") -> dict:
        name = _clean(name, "Department name", 80)
        with self.conn() as c:
            if c.execute("SELECT 1 FROM departments WHERE name=?", (name,)).fetchone():
                raise CatalogError(f"'{name}' already exists")
            cur = c.execute("INSERT INTO departments(name,code) VALUES(?,?)", (name, (code or "").strip()))
        return {"id": cur.lastrowid, "name": name, "code": (code or "").strip()}

    def rename_department(self, dept_id: int, name: str = None, code: str = None) -> Optional[dict]:
        """Renames a department everywhere it is used (staff, HODs, subjects, lectures)."""
        with self.conn() as c:
            r = c.execute("SELECT * FROM departments WHERE id=?", (dept_id,)).fetchone()
            if not r:
                return None
            new = _clean(name, "Department name", 80) if name is not None else r["name"]
            if new.lower() != r["name"].lower() and c.execute("SELECT 1 FROM departments WHERE name=?", (new,)).fetchone():
                raise CatalogError(f"'{new}' already exists")
            c.execute("UPDATE departments SET name=?, code=? WHERE id=?",
                      (new, (code if code is not None else r["code"]).strip(), dept_id))
            if new != r["name"]:
                for table in ("users", "subjects", "lectures"):
                    c.execute(f"UPDATE {table} SET department=? WHERE department=?", (new, r["name"]))
        return {"id": dept_id, "name": new, "old": r["name"]}

    def remove_department(self, dept_id: int) -> Optional[dict]:
        with self.conn() as c:
            r = c.execute("SELECT * FROM departments WHERE id=?", (dept_id,)).fetchone()
            if not r:
                return None
            used_u = c.execute("SELECT COUNT(*) FROM users WHERE active=1 AND department=?", (r["name"],)).fetchone()[0]
            used_s = c.execute("SELECT COUNT(*) FROM subjects WHERE active=1 AND department=?", (r["name"],)).fetchone()[0]
            if used_u or used_s:
                raise CatalogError(f"{r['name']} still has {used_u} account(s) and {used_s} subject(s). "
                                   "Move or remove them first.")
            c.execute("DELETE FROM departments WHERE id=?", (dept_id,))
        return dict(r)

    # ── classrooms ───────────────────────────────────────────────
    def options(self, kind: str) -> list:
        with self.conn() as c:
            rows = c.execute("SELECT id,name FROM options WHERE kind=? ORDER BY name COLLATE NOCASE", (kind,)).fetchall()
        return [{"id": r["id"], "name": r["name"]} for r in rows]

    def add_option(self, kind: str, name: str) -> dict:
        if kind not in OPTION_KINDS:
            raise CatalogError("Unknown list")
        name = _clean(name, "Name", 60)
        with self.conn() as c:
            if c.execute("SELECT 1 FROM options WHERE kind=? AND name=?", (kind, name)).fetchone():
                raise CatalogError(f"'{name}' is already in the list")
            cur = c.execute("INSERT INTO options(kind,name) VALUES(?,?)", (kind, name))
            return {"id": cur.lastrowid, "name": name}

    def remove_option(self, option_id: int) -> Optional[dict]:
        with self.conn() as c:
            r = c.execute("SELECT id,kind,name FROM options WHERE id=?", (option_id,)).fetchone()
            if r:
                c.execute("DELETE FROM options WHERE id=?", (option_id,))
        return dict(r) if r else None

    # ── subjects and topics ──────────────────────────────────────
    def _topics(self, c, subject_id: str) -> list:
        rows = c.execute("SELECT id,name FROM topics WHERE subject_id=? ORDER BY sort, name COLLATE NOCASE",
                         (subject_id,)).fetchall()
        return [{"id": r["id"], "name": r["name"]} for r in rows]

    def _subject(self, c, r) -> dict:
        res = c.execute("SELECT status, COUNT(*) n FROM resources WHERE subject_id=? GROUP BY status", (r["id"],)).fetchall()
        counts = {x["status"]: x["n"] for x in res}
        return {
            "id": r["id"], "name": r["name"], "code": r["code"], "department": r["department"],
            "year": r["year"], "yearLabel": YEAR_LABELS.get(r["year"], ""),
            "active": bool(r["active"]), "topics": self._topics(c, r["id"]),
            "resourceCount": sum(counts.values()), "resourcesReady": counts.get("READY", 0),
        }

    def list_subjects(self, include_inactive: bool = False, only_ids: Optional[set] = None) -> list:
        with self.conn() as c:
            rows = c.execute("SELECT * FROM subjects " + ("" if include_inactive else "WHERE active=1 ") +
                             "ORDER BY department COLLATE NOCASE, year, name COLLATE NOCASE").fetchall()
            return [self._subject(c, r) for r in rows if only_ids is None or r["id"] in only_ids]

    def get_subject(self, subject_id: str) -> Optional[dict]:
        with self.conn() as c:
            r = c.execute("SELECT * FROM subjects WHERE id=?", (subject_id,)).fetchone()
            return self._subject(c, r) if r else None

    def subject_by_name(self, name: str) -> Optional[dict]:
        """A subject by name, only when the name identifies exactly one (names repeat across years/departments)."""
        with self.conn() as c:
            rows = c.execute("SELECT * FROM subjects WHERE name=? AND active=1", ((name or "").strip(),)).fetchall()
            return self._subject(c, rows[0]) if len(rows) == 1 else None

    @staticmethod
    def _year(year) -> int:
        try:
            y = int(year)
        except (TypeError, ValueError):
            y = 0
        if y not in YEAR_LABELS:
            raise CatalogError("Choose the year of the batch (1st to 4th year)")
        return y

    def create_subject(self, name: str, code: str = "", department: str = "", year=None) -> dict:
        name = _clean(name, "Subject name")
        dept = self.canonical_department(department)
        year = self._year(year)
        with self.conn() as c:
            old = c.execute("SELECT * FROM subjects WHERE name=? AND department=? AND year=?", (name, dept, year)).fetchone()
            if old and old["active"]:
                raise CatalogError(f"'{name}' already exists for {dept}, {YEAR_LABELS[year]}")
            if old:                                   # a removed subject is brought back with its material
                c.execute("UPDATE subjects SET active=1, code=? WHERE id=?", ((code or "").strip(), old["id"]))
                sid = old["id"]
            else:
                sid = "sub-" + secrets.token_hex(3)
                c.execute("INSERT INTO subjects(id,name,code,department,year,created_at) VALUES(?,?,?,?,?,?)",
                          (sid, name, (code or "").strip(), dept, year, now_ms()))
        return self.get_subject(sid)

    def update_subject(self, subject_id: str, **f) -> Optional[dict]:
        sets, vals = [], []
        if f.get("name") is not None:
            sets.append("name=?")
            vals.append(_clean(f["name"], "Subject name"))
        if f.get("code") is not None:
            sets.append("code=?")
            vals.append(str(f["code"]).strip())
        if f.get("department") is not None:
            sets.append("department=?")
            vals.append(self.canonical_department(f["department"]))
        if f.get("year") is not None:
            sets.append("year=?")
            vals.append(self._year(f["year"]))
        if f.get("active") is not None:
            sets.append("active=?")
            vals.append(int(bool(f["active"])))
        if sets:
            try:
                with self.conn() as c:
                    c.execute(f"UPDATE subjects SET {','.join(sets)} WHERE id=?", (*vals, subject_id))
            except Exception as e:
                if "UNIQUE" in str(e):
                    raise CatalogError("That department and year already has a subject with this name")
                raise
        return self.get_subject(subject_id)

    def add_topic(self, subject_id: str, name: str) -> dict:
        name = _clean(name, "Topic name")
        with self.conn() as c:
            if c.execute("SELECT 1 FROM topics WHERE subject_id=? AND name=?", (subject_id, name)).fetchone():
                raise CatalogError(f"'{name}' is already a topic of this subject")
            n = c.execute("SELECT COALESCE(MAX(sort),0)+1 FROM topics WHERE subject_id=?", (subject_id,)).fetchone()[0]
            tid = "top-" + secrets.token_hex(3)
            c.execute("INSERT INTO topics(id,subject_id,name,sort) VALUES(?,?,?,?)", (tid, subject_id, name, n))
        return {"id": tid, "name": name}

    def get_topic(self, topic_id: str) -> Optional[dict]:
        with self.conn() as c:
            r = c.execute("SELECT * FROM topics WHERE id=?", (topic_id,)).fetchone()
        return dict(r) if r else None

    def rename_topic(self, topic_id: str, name: str):
        with self.conn() as c:
            c.execute("UPDATE topics SET name=? WHERE id=?", (_clean(name, "Topic name"), topic_id))

    def delete_topic(self, topic_id: str):
        with self.conn() as c:
            c.execute("UPDATE resources SET topic_id=NULL WHERE topic_id=?", (topic_id,))
            c.execute("DELETE FROM topics WHERE id=?", (topic_id,))

    # ── who may record which subject ─────────────────────────────
    def staff_subject_ids(self, user_id: str) -> list:
        with self.conn() as c:
            return [r["subject_id"] for r in c.execute("SELECT subject_id FROM staff_subjects WHERE user_id=?", (user_id,))]

    def set_staff_subjects(self, user_id: str, subject_ids: list):
        with self.conn() as c:
            c.execute("DELETE FROM staff_subjects WHERE user_id=?", (user_id,))
            for sid in set(subject_ids):
                if c.execute("SELECT 1 FROM subjects WHERE id=?", (sid,)).fetchone():
                    c.execute("INSERT INTO staff_subjects(user_id,subject_id) VALUES(?,?)", (user_id, sid))

    def staff_assignments(self, user_id: str) -> list:
        """The subjects (each one a department + year) a staff member teaches."""
        ids = set(self.staff_subject_ids(user_id))
        return [x for x in self.list_subjects(include_inactive=True) if x["id"] in ids]

    def subjects_for(self, user: dict) -> list:
        """What a person can record: admins any subject, staff only the subjects assigned to them."""
        if user.get("role") == "admin":
            return self.list_subjects()
        if user.get("role") != "teacher":
            return []
        mine = set(self.staff_subject_ids(user["id"]))
        return [s for s in self.list_subjects() if s["id"] in mine]

    # ── resources ────────────────────────────────────────────────
    @staticmethod
    def _resource(r) -> dict:
        return {
            "id": r["id"], "subjectId": r["subject_id"], "topicId": r["topic_id"], "title": r["title"],
            "kind": r["kind"], "filename": r["filename"], "size": r["size"], "status": r["status"],
            "note": r["note"], "textChars": r["text_chars"], "uploadedBy": r["uploaded_by"],
            "createdAt": r["created_at"],
        }

    def new_resource_folder(self, subject_id: str) -> tuple:
        rid = "res-" + secrets.token_hex(4)
        rel = os.path.join(subject_id, rid)
        os.makedirs(os.path.join(self.root, rel), exist_ok=True)
        return rid, rel

    def abs_folder(self, rel: str) -> str:
        p = os.path.abspath(os.path.join(self.root, rel))
        if not p.startswith(self.root + os.sep):
            raise CatalogError("bad path")
        return p

    def add_resource(self, rid: str, subject_id: str, topic_id: Optional[str], title: str, kind: str,
                     filename: str, folder: str, size: int, uploaded_by: str, status: str = "PENDING") -> dict:
        with self.conn() as c:
            c.execute("INSERT INTO resources(id,subject_id,topic_id,title,kind,filename,folder,size,status,uploaded_by,created_at)"
                      " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (rid, subject_id, topic_id, _clean(title, "Title", 200), kind, filename, folder, size, status,
                       uploaded_by, now_ms()))
        return self.get_resource(rid)

    def get_resource(self, rid: str) -> Optional[dict]:
        with self.conn() as c:
            r = c.execute("SELECT * FROM resources WHERE id=?", (rid,)).fetchone()
        return self._resource(r) if r else None

    def resource_files(self, rid: str) -> Optional[dict]:
        """Paths of a resource's original file and its extracted text."""
        with self.conn() as c:
            r = c.execute("SELECT folder, filename FROM resources WHERE id=?", (rid,)).fetchone()
        if not r:
            return None
        d = self.abs_folder(r["folder"])
        return {"dir": d, "original": os.path.join(d, r["filename"]), "text": os.path.join(d, "text.txt")}

    def update_resource(self, rid: str, **f):
        cols = {"status": "status", "note": "note", "textChars": "text_chars", "title": "title", "topicId": "topic_id"}
        sets = [f"{cols[k]}=?" for k in f if k in cols]
        if sets:
            with self.conn() as c:
                c.execute(f"UPDATE resources SET {','.join(sets)} WHERE id=?",
                          (*[v for k, v in f.items() if k in cols], rid))

    def list_resources(self, subject_id: str) -> list:
        with self.conn() as c:
            rows = c.execute("SELECT * FROM resources WHERE subject_id=? ORDER BY created_at DESC", (subject_id,)).fetchall()
        return [self._resource(r) for r in rows]

    def delete_resource(self, rid: str) -> Optional[dict]:
        res = self.get_resource(rid)
        if not res:
            return None
        files = self.resource_files(rid)
        with self.conn() as c:
            c.execute("DELETE FROM resources WHERE id=?", (rid,))
        if files:
            shutil.rmtree(files["dir"], ignore_errors=True)
        return res

    def ready_resources(self, subject_id: str, topic_id: Optional[str] = None) -> list:
        """Resources the AI can use for a lecture: those for the chosen topic first, then subject-wide ones."""
        out = [r for r in self.list_resources(subject_id) if r["status"] == "READY"]
        out.sort(key=lambda r: (0 if topic_id and r["topicId"] == topic_id else 1 if not r["topicId"] else 2, r["createdAt"]))
        if topic_id:
            out = [r for r in out if not r["topicId"] or r["topicId"] == topic_id]
        return out

    # ── what the app receives ────────────────────────────────────
    def app_catalog(self, user: dict) -> dict:
        subjects = self.subjects_for(user)
        return {
            "subjects": [{"id": s["id"], "name": s["name"], "code": s["code"], "department": s["department"],
                          "year": s["year"], "yearLabel": s["yearLabel"],
                          "topics": s["topics"], "hasReference": s["resourcesReady"] > 0} for s in subjects],
            "classrooms": [o["name"] for o in self.options("classroom")],
        }

    # ── checking a recording's details against the lists ─────────
    def resolve_selection(self, user: dict, meta: dict) -> dict:
        """
        Turns what the app sent into a validated choice. When the admin has defined subjects, the lecture
        must name a subject this person teaches (by id), a topic if that subject has topics, and a class/room
        if that list exists. Department and year come from the subject. With no subjects defined at all yet it
        falls back to the free text older apps send. Raises CatalogError with a message for the person.
        """
        allowed = {s["id"]: s for s in self.subjects_for(user)}
        out = {"subjectId": None, "topicId": None, "subject": (meta.get("subject") or "").strip(),
               "topic": (meta.get("topic") or "").strip(), "classRoom": (meta.get("classRoom") or "").strip(),
               "department": (meta.get("department") or "").strip(), "year": 0}
        if not allowed and not self.list_subjects():
            return out                                  # nothing set up yet: keep the old free-text behaviour

        sub = allowed.get(meta.get("subjectId") or "")
        if sub is None and not meta.get("subjectId") and out["subject"]:      # older app: by name, if unambiguous
            same = [s for s in allowed.values() if norm_name(s["name"]) == norm_name(out["subject"])]
            sub = same[0] if len(same) == 1 else None
        if sub is None:
            raise CatalogError("Choose a subject from the list." if allowed else
                               "No subjects are assigned to you yet. Ask your administrator.")
        out.update(subjectId=sub["id"], subject=sub["name"], department=sub["department"], year=sub["year"])

        topics = {t["id"]: t for t in sub["topics"]}
        if topics:
            top = topics.get(meta.get("topicId") or "")
            if top is None and not meta.get("topicId") and out["topic"]:
                top = next((t for t in topics.values() if norm_name(t["name"]) == norm_name(out["topic"])), None)
            if top is None:
                raise CatalogError("Choose the topic of this lecture from the list.")
            out["topicId"], out["topic"] = top["id"], top["name"]
        else:
            out["topic"] = ""

        rooms = [o["name"] for o in self.options("classroom")]
        if rooms and out["classRoom"] not in rooms:
            raise CatalogError("Choose the class or room from the list.")
        return out

    # ── linking lectures to the catalogue ────────────────────────
    def link_lectures(self) -> int:
        """
        Lectures recorded before the catalogue (free-text subject and topic) get their subject, department, year and
        topic filled in when the text identifies exactly one subject: by name, and when several subjects share the
        name, by the lecture's department or its teacher's department. Anything ambiguous is left alone and shows
        up in the data-health check. Returns how many lectures were linked.
        """
        n = 0
        with self.conn() as c:
            subs = [dict(r) for r in c.execute("SELECT * FROM subjects WHERE active=1")]
            if not subs:
                return 0
            topics = {}
            for t in c.execute("SELECT * FROM topics"):
                topics.setdefault(t["subject_id"], []).append(dict(t))
            rows = c.execute("SELECT l.session_id, l.subject, l.department, l.topic, l.subject_id, l.topic_id, "
                             "u.department AS owner_dept FROM lectures l LEFT JOIN users u ON u.id=l.owner_id").fetchall()
            for r in rows:
                sub_id = r["subject_id"]
                if not sub_id:
                    same = [x for x in subs if norm_name(x["name"]) == norm_name(r["subject"])]
                    if len(same) > 1:
                        for dept in (r["department"], r["owner_dept"]):
                            by = [x for x in same if dept and norm_name(x["department"]) == norm_name(dept)]
                            if len(by) == 1:
                                same = by
                                break
                    if len(same) != 1:
                        continue
                    sub = same[0]
                    c.execute("UPDATE lectures SET subject_id=?, subject=?, department=?, year=? WHERE session_id=?",
                              (sub["id"], sub["name"], sub["department"], sub["year"], r["session_id"]))
                    sub_id = sub["id"]
                    n += 1
                if not r["topic_id"] and r["topic"]:
                    t = next((x for x in topics.get(sub_id, []) if norm_name(x["name"]) == norm_name(r["topic"])), None)
                    if t:
                        c.execute("UPDATE lectures SET topic_id=?, topic=? WHERE session_id=?",
                                  (t["id"], t["name"], r["session_id"]))
        return n

    # ── is the data consistent? ──────────────────────────────────
    def data_health(self) -> list:
        """Things an admin should look at so every lecture maps cleanly to a teacher, subject, year and reference."""
        issues = []

        def add(kind, level, message, items):
            if items:
                issues.append({"kind": kind, "level": level, "count": len(items), "message": message,
                               "items": items[:8]})

        with self.conn() as c:
            add("lectures_unassigned", "warn", "Lectures no staff account owns yet",
                [r["session_id"] for r in c.execute("SELECT session_id FROM lectures WHERE owner_id IS NULL")])
            add("lectures_unlinked", "warn", "Lectures not linked to a subject in the catalogue (recorded before it existed, or the name matches several subjects)",
                [f"{r['session_id']}: {r['subject'] or '–'}" for r in c.execute(
                    "SELECT session_id, subject FROM lectures WHERE subject_id IS NULL")])
            add("lectures_no_topic", "info", "Lectures whose subject has topics but no topic was recorded",
                [f"{r['session_id']}: {r['subject']}" for r in c.execute(
                    "SELECT l.session_id, l.subject FROM lectures l WHERE l.subject_id IS NOT NULL AND l.topic_id IS NULL "
                    "AND EXISTS(SELECT 1 FROM topics t WHERE t.subject_id=l.subject_id)")])
            add("subjects_no_reference", "warn", "Subjects with no reference material that is ready (lectures are scored on their own content)",
                [f"{r['name']} · {r['department']} · year {r['year']}" for r in c.execute(
                    "SELECT name, department, year FROM subjects s WHERE active=1 AND NOT EXISTS("
                    "SELECT 1 FROM resources r WHERE r.subject_id=s.id AND r.status='READY')")])
            add("resources_failed", "bad", "Reference files that could not be read",
                [f"{r['title']} ({r['filename']}): {r['note']}" for r in c.execute(
                    "SELECT title, filename, note FROM resources WHERE status='FAILED'")])
            add("subjects_no_teacher", "info", "Subjects nobody teaches yet",
                [f"{r['name']} · {r['department']} · year {r['year']}" for r in c.execute(
                    "SELECT name, department, year FROM subjects s WHERE active=1 AND NOT EXISTS("
                    "SELECT 1 FROM staff_subjects x JOIN users u ON u.id=x.user_id AND u.active=1 WHERE x.subject_id=s.id)")])
            add("subjects_no_topics", "info", "Subjects with no topics (staff are not asked for a topic)",
                [f"{r['name']} · {r['department']} · year {r['year']}" for r in c.execute(
                    "SELECT name, department, year FROM subjects s WHERE active=1 AND NOT EXISTS("
                    "SELECT 1 FROM topics t WHERE t.subject_id=s.id)")])
            add("staff_no_subjects", "warn", "Staff with no subjects: they cannot record until some are assigned",
                [f"{r['name']} ({r['email']})" for r in c.execute(
                    "SELECT name, email FROM users u WHERE role='teacher' AND active=1 AND NOT EXISTS("
                    "SELECT 1 FROM staff_subjects x WHERE x.user_id=u.id)")])
            add("staff_no_department", "warn", "Staff or heads of department with no department",
                [f"{r['name']} ({r['email']})" for r in c.execute(
                    "SELECT name, email FROM users WHERE role IN ('teacher','hod') AND active=1 AND department=''")])
            add("departments_no_hod", "info", "Departments with no head of department (nobody can read their reports on the website)",
                [r["name"] for r in c.execute(
                    "SELECT name FROM departments d WHERE NOT EXISTS(SELECT 1 FROM users u WHERE u.role='hod' AND u.active=1 AND u.department=d.name)")])
            add("hod_department_missing", "bad", "Heads of department whose department is not in the list",
                [f"{r['name']} ({r['department']})" for r in c.execute(
                    "SELECT name, department FROM users u WHERE role='hod' AND active=1 AND NOT EXISTS("
                    "SELECT 1 FROM departments d WHERE d.name=u.department)")])
            add("taught_outside_department", "info", "Staff teaching a subject of another department (their HOD sees those lectures only through the subject's department)",
                [f"{r['name']} teaches {r['sname']} ({r['sdept']})" for r in c.execute(
                    "SELECT u.name, s.name sname, s.department sdept FROM staff_subjects x JOIN users u ON u.id=x.user_id "
                    "JOIN subjects s ON s.id=x.subject_id WHERE u.active=1 AND s.active=1 AND u.department<>s.department")])
        return issues
