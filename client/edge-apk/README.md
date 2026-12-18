# edge-apk

> **Status: ✅ Active**

Android application for classroom capture (screen frames + microphone audio) and the small
bridge server it talks to, which feeds the captures into the BoardSYNC AI pipeline.

## Features
- **Capture**: enter teacher, subject and topic, then record the board screen (changed frames only) and the teacher's voice. Stop uploads it automatically and the screen shows the upload status.
- **Audio**: record speech only; it is uploaded and analysed too (no board frames).
- **History**: every lecture on the server, newest first; tap one to open its report (or watch its progress while it is still being analysed).
- **Reports**: AI score, breakdown, strengths, improvements, recommendations; share as text or PDF.
- **Teachers**: one profile per teacher with average score, trend and all their lectures, built from real reports. Admins can add teacher logins here.
- **Notifications**: recording received, report ready, low score, analysis failed.
- **Admin** (admins only, from Dashboard or Settings): school statistics, weekly and 6-month charts, department scores, and login accounts (add / delete).
- **Settings**: server address, capture resolution and frame rate, Wi-Fi-only uploads, local storage, change password, Dark / Light / Auto theme.
- Teachers only see their own lectures; admins see everyone's.

## Bridge server (`edge_server.py`)

Runs on the GPU machine, port **8000** (the AI pipelines use 8100–8102).

```bash
pip install fastapi uvicorn python-multipart
python edge_server.py          # or: server/start_all.sh starts it for you
```

| App call | Server endpoint |
|----------|-----------------|
| Login | `POST /api/v1/auth/login` (also `/login`) |
| Background upload of a capture zip | `POST /api/v1/sessions/upload` |
| Teacher upload (video + frames + audio) | `POST /teacher/upload` |
| Sessions, reports, history, status, dashboard, live | `GET /session`, `/reports`, `/history`, `/status`, `/dashboard`, `/live/{id}` |
| Teacher profiles | `GET /teachers` |
| Notifications | `GET /notifications`, `POST /notifications/read` |
| Account | `GET /api/v1/auth/me`, `POST /api/v1/auth/change-password`, `POST /api/v1/auth/logout` |
| Accounts (admin) | `GET/POST /api/v1/users`, `DELETE /api/v1/users/{email}` |

Each upload is saved to `sessions/<sessionId>/` and `server/orchestrator/run_session.py` runs on it
(vision → audio → reasoning). The session is `PROCESSING` until `evaluation_report.json` exists, then
`COMPLETED` with a score; `GET /session/{id}/progress` shows the stage. Set `EDGE_RUN_PIPELINE=0` to
only store uploads.

Accounts live in `sessions/users.json` (PBKDF2-hashed). The first start creates the dev logins
`admin@edge.school` / `admin123` and `teacher@edge.school` / `teacher123`: change those passwords
(Settings → Change password) or delete them in Admin once real accounts exist.

## Building the APK

GitHub Actions builds a debug APK on every push to `main`/`master` (`.github/workflows/build-apk.yml`).
Locally:

```bash
./gradlew assembleDebug                                              # default server http://192.168.76.21:8000/ (built in)
./gradlew assembleDebug -PedgeServerUrl=http://10.0.0.5:8000/       # different default server
```

The server address can also be changed on the login and settings screens.
If you saved an address ending in `:8100` in an older build, change it to `:8000`.
