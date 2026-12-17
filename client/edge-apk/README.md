# edge-apk

> **Status: ✅ Active**

Android application for classroom capture (screen frames + microphone audio) and the small
bridge server it talks to, which feeds the captures into the BoardSYNC AI pipeline.

## Features
- **Screen & Audio Capture**: foreground service that saves a frame whenever the screen changes and records 16 kHz audio
- **Background Upload**: when a recording stops, WorkManager uploads the session zip with automatic retries
- **On-Device Storage**: Room (SQLite) session database
- **Reports**: shows the evaluation produced by the server
- **Architecture**: Jetpack Compose, ViewModels, Hilt, Room, Retrofit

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

Each upload is saved to `sessions/<sessionId>/` and `server/orchestrator/run_session.py` runs on it
(vision → audio → reasoning). The session is `PROCESSING` until `evaluation_report.json` exists, then
`COMPLETED` with a score; `GET /session/{id}/progress` shows the stage. Set `EDGE_RUN_PIPELINE=0` to
only store uploads.

Dev logins: `admin@edge.school` / `admin123`, `teacher@edge.school` / `teacher123`.

## Building the APK

GitHub Actions builds a debug APK on every push to `main`/`master` (`.github/workflows/build-apk.yml`).
Locally:

```bash
./gradlew assembleDebug                                              # default server http://192.168.1.28:8000/
./gradlew assembleDebug -PedgeServerUrl=http://10.0.0.5:8000/       # different default server
```

The server address can also be changed on the login and settings screens.
If you saved an address ending in `:8100` in an older build, change it to `:8000`.
