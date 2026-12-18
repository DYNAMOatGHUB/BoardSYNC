# edge-apk

> **Status: ✅ Active**

The Android app that lecture-room boards use to record a lecture, and the bridge server that
feeds those recordings into the BoardSYNC AI pipeline and keeps all the data.

## Who uses what

| Who | Where | What they can do |
|-----|-------|------------------|
| **Staff** | The smart-board app | Sign in, pick subject / topic / class from drop-downs, record or upload a video. Nothing else. |
| **HOD** | The website `http://<server>:8000/monitor` | Read-only: their department's lectures, reports and staff. |
| **Admin** | The same website | Everything: logins, departments, subjects, topics, reference material, data. |

Only an admin creates, edits or deactivates logins. Staff cannot sign in on the website and HODs
and admins cannot sign in on the app (the server refuses with a plain message).

### The app

After login the app has one screen. The staff member picks **Subject**, **Topic** and **Class**
(every choice is a list set by the admin) and then either:

- **Start recording**: records the board screen (changed frames only) and the voice, or
- **Upload a recorded video**: any video or audio file from the device.

The lecture is filed under the person's own account, with the subject's department and year
filled in by the server. A staff member sees only the subjects an admin assigned to them. The menu
has *Change password* and *Sign out*.

### The catalogue (admin, monitor → Catalogue)

- **Departments** and **classes / rooms** are plain lists.
- A **subject** belongs to one department and one year (1st to 4th), e.g. *Operating Systems · CSE · 3rd year*.
- A subject has **topics** (the list the staff picks from) and **reference material**: a book,
  paper, slides, syllabus, PDF, Word or Excel file, picture, audio or video. Uploaded files are
  read into text once and kept at `sessions/resources/<subject>/<id>/`.
- Staff are linked to subjects in monitor → Logins → *Subjects taught*.

### How a lecture is compared with the reference

When a lecture is analysed, the server copies the reference text for that subject (and the chosen
topic) into the lecture's own folder, `reference/`. The reasoning pipeline then sets the teacher's
transcript and board text against the most relevant passages, and the curriculum agent reports what
is covered, what is missing, and anything the teacher said that **differs from the reference**.
*Re-analyse* picks up reference files added later; every report version is kept.
Images, scanned PDFs, audio and video references are read by the vision and speech models, which
needs the GPU pipelines to be running (normal text, Word, PowerPoint, Excel and PDF files do not).

### Linking and data health

The server links lectures to their teacher, subject, topic, department and year automatically.
Older lectures with only typed names are matched at start-up and after catalogue changes; anything
ambiguous is left alone and listed in monitor → Data → *Data health*, with a *Link older lectures* button.

## Bridge server (`edge_server.py`)

Runs on the GPU machine, port **8000** (the AI pipelines use 8100–8102).

```bash
pip install fastapi uvicorn python-multipart
pip install pypdf            # optional, better PDF reading (pdftotext / pdfminer also work)
python edge_server.py        # or: server/start_all.sh starts it for you
```

Main endpoints (all JSON, token in `Authorization: Bearer ...`):

| Purpose | Endpoint |
|---------|----------|
| Login (`client` = `app` or `web`) | `POST /api/v1/auth/login` |
| App drop-downs for the signed-in person | `GET /api/v1/catalog` |
| Upload a recording (zip, video or audio) | `POST /api/v1/sessions/upload` |
| Lectures, reports, progress, evaluation | `GET /session`, `/session/{id}`, `/session/{id}/evaluation`, `/session/{id}/report/{version}` |
| Logins (admin) | `GET/POST /api/v1/users`, `PATCH /api/v1/users/{email}`, `/activate`, `/reset-password`, `PUT /api/v1/users/{email}/subjects` |
| Staff reports (admin, HOD) | `GET /api/v1/staff`, `/api/v1/staff/{email}`, `/api/v1/staff/{email}/export` |
| HOD department overview | `GET /api/v1/department` |
| Catalogue (admin) | `/api/v1/admin/departments`, `/options`, `/subjects`, `/topics`, `/resources` |
| Data | `GET /api/v1/admin/overview`, `/audit`, `/data-health`, `POST /backup`, `/data-health/link` |

Each upload is saved in the teacher's own folder and `server/orchestrator/run_session.py` runs on it
(vision → audio → reasoning). The lecture is `PROCESSING` until `evaluation_report.json` exists,
then `COMPLETED` with a score. Set `EDGE_RUN_PIPELINE=0` to only store uploads.

Settings (environment variables, all optional): `EDGE_PORT`, `EDGE_SESSIONS_DIR`, `EDGE_RUN_PIPELINE`,
`EDGE_KEEP_MEDIA_DAYS`, `EDGE_MAX_RESOURCE_MB` (largest reference file, default 500),
`EDGE_REFERENCE_RUNNER` (command that reads pictures/audio/video references),
`OLLAMA_NUM_CTX` (model context window, default 16384) and `REFERENCE_CHARS` (reference text given
to the model per lecture, default 6000).

## Data and accounts

Everything is kept on this server in one SQLite file, `sessions/boardsync.db`: logins (passwords
are scrambled with PBKDF2, never stored as typed), sign-in tokens, departments, subjects, topics,
reference material records, lectures, every saved report version and an activity log. Each
lecture's board frames, audio, transcript and reference snapshot live in the owner's own folder:
`sessions/staff/<name>__<id>/<date>_<SID>/`; lectures with no owner yet sit in
`sessions/staff/_unassigned/`.

- Logins are deactivated, never deleted, so reports are never lost.
- A backup of the **database** is made once a day (newest 14 kept in `sessions/backups/`);
  *Back up now* in the Data tab makes one on demand. Backups do **not** include the lecture folders
  or `sessions/resources/` (the reference files): copy those separately.
- `EDGE_KEEP_MEDIA_DAYS=N` clears raw frames/audio of finished lectures older than N days
  (reports are kept); the default 0 keeps everything.
- On the first start after upgrading, the old JSON files (`users.json`, `tokens.json`,
  `sessions_db.json`) are imported once and copied to `sessions/_legacy_json_backup/`. The
  department list is created from the departments already typed on logins.

The first start creates the dev logins `admin@edge.school` / `admin123` and `teacher@edge.school` /
`teacher123`. They are flagged: the website asks for a new password straight after sign-in.

## Building the APK

GitHub Actions builds a debug APK on every push to `main`/`master` (`.github/workflows/build-apk.yml`).
Locally:

```bash
./gradlew assembleDebug                                              # default server http://192.168.76.21:8000/ (built in)
./gradlew assembleDebug -PedgeServerUrl=http://10.0.0.5:8000/       # different default server
```

The server address can also be changed on the login screen.
If you saved an address ending in `:8100` in an older build, change it to `:8000`.
