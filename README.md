# BoardSYNC

> **AI-powered lecture evaluation and faculty performance reporting platform**

BoardSYNC runs on a computation server and automatically analyzes lecture recordings to evaluate teaching quality — generating detailed, objective reports on how well a faculty member delivered their class.

---

## What It Does

BoardSYNC takes a lecture video as input and produces a comprehensive evaluation report covering:
- **Content Coverage** — What was written/taught on the board vs. what was expected
- **Structured Transcription** — Every board state captured and transcribed into Markdown & LaTeX
- **Teaching Flow Analysis** — How content evolved over time (via SSIM stable-state timestamps)
- **Completeness Assessment** — Was the curriculum delivered fully?
- **Web Dashboard & Path Navigation** — Multi-view dashboard for HoDs, educators, and students

The goal is to give institutions, HoDs, and faculty themselves an objective, data-driven view of each class — without manually watching hours of video.

---

## Architecture

BoardSYNC is a modular multi-pipeline system running on a computation server with a React Web Dashboard:

```
BoardSYNC/
│
├── server/
│   ├── frontend-dashboard/     ✅ ACTIVE  — Web dashboard (:9101), board OCR viewer & faculty reports
│   ├── pipeline-vision/        ✅ ACTIVE  — Smartboard frame extraction + VLM transcription (:8101)
│   ├── pipeline-audio/         ✅ ACTIVE  — Audio normalization, VAD, Whisper ASR (:8100)
│   ├── pipeline-reasoning/     ✅ ACTIVE  — 7-agent evaluation engine, report generation (:8102)
│   ├── orchestrator/           ✅ ACTIVE  — run_session.py: vision → audio → reasoning on one session folder
│   ├── nginx.conf              — single gateway on :9100
│   ├── start_all.sh            — starts / stops everything
│   └── backend-core/           🔜 PLANNED — database, real auth, job queue
└── client/
    └── edge-apk/               ✅ ACTIVE  — Android capture app + edge_server.py bridge (:8000)
```

---

## Module Status & Feature Matrix

| Module | Purpose | Status | Key Stack |
|--------|---------|--------|-----------|
| `frontend-dashboard` | Web UI for HoDs, faculty & students with path routing | ✅ Active | React 18, Vite, React Router, Recharts, KaTeX |
| `pipeline-vision` | Smartboard frame extraction & VLM board OCR | ✅ Active | SSIM Filtering, Qwen2.5-VL-7B (4-bit) |
| `pipeline-audio` | FFmpeg normalization → Silero VAD → Whisper-Turbo ASR (job API) | ✅ Active | PyTorch, faster-whisper, Silero VAD |
| `edge-apk` | Android app for classroom capture; uploads to `edge_server.py`, which runs the pipeline | ✅ Active | Kotlin, Jetpack Compose, FastAPI |
| `orchestrator` | Runs vision → audio → reasoning in sequence on one session folder | ✅ Active | Python (stdlib) |
| `pipeline-reasoning` | Evaluation engine — 7 LangGraph agents score teaching quality and write the report | ✅ Active | LangGraph, Ollama (qwen3:8b) |
| `backend-core` | PostgreSQL, real auth, persistent job queue (Celery) | Planned | Python, FastAPI, PostgreSQL |

---

## frontend-dashboard — Web Application & Path Navigation

**Status: ✅ Active**

A modern, glassmorphic Web Dashboard built for institutions, HoDs, faculty self-review, and students.

### Pages

- `/dashboard` — Live health of the three pipelines and recent vision jobs.
- `/process` — Upload a lecture video (vision pipeline) and its audio (audio pipeline); watch both jobs and read the board transcription (KaTeX) and the speech transcript.
- `/reports` — Enter faculty name, subject and syllabus topics, then run the 7-agent evaluation on the last vision + audio jobs and read the report.
- `/pipelines` — Pipeline monitor with health, ports and a direct video uploader.

### Quick Start

```bash
# From repository root, navigate to frontend-dashboard
cd server/frontend-dashboard

# Install dependencies
npm install

# Run local development server (http://localhost:9101)
npm run dev

# Build production bundle
npm run build
```

---

## Running the whole system

```bash
cd server
./start_all.sh            # audio :8100, vision :8101, reasoning :8102, edge-server :8000,
                          # dashboard :9101, nginx gateway :9100
./start_all.sh --status
./start_all.sh --stop
```

Open **http://localhost:9100/**. Interpreter paths are detected automatically (each pipeline's `venv/`,
then conda, then `python3`) and can be overridden with `AUDIO_PYTHON`, `VISION_PYTHON`, `REASONING_PYTHON`,
`EDGE_PYTHON` and `NPM`. The reasoning pipeline needs [Ollama](https://ollama.com) running with `qwen3:8b`.

### One lecture, end to end, from the command line

```bash
python3 server/orchestrator/run_session.py --session-dir /data/sessions/lecture01 \
    --video lecture.mp4 --faculty "Dr. Rao" --subject "Operating Systems" --topic "Paging"
```

This runs vision, then audio (extracted from the video with ffmpeg if no audio file is given), then the
evaluation, each in its own process so the GPU is free between stages. The folder ends up with
`smartboard_context.md`, `transcript.json`, `evaluation_report.json`, `status.json` and `pipeline.log`.
Add `--grader qwen` to use the single-model grader (`run_grader.py`) instead of the 7 agents.

### Android capture → report

1. Run `start_all.sh` (or just `python client/edge-apk/edge_server.py`) on the GPU machine.
2. In the app's login screen set the server to `http://<that machine's LAN IP>:8000/`.
3. Record a session. When it stops, the app uploads the zip (frames + audio) in the background;
   the server runs the orchestrator on it and the report appears under Reports.

---

## pipeline-vision — Smartboard Transcription Pipeline

**Status: ✅ Active**

Processes lecture video to extract and transcribe every unique board state.

### How It Works

**Step 1 — Stable-State Frame Extraction** (`frame_extractor.py` + `run_vision_pipeline.py`)
- Uses **SSIM (Structural Similarity Index)** to detect when the board is in a *stable state* — i.e., the faculty member has stopped writing and the content is settled
- Skips noisy transition frames (mid-write, hand movements, scrolling)
- Crops out recording overlays (status bar, timer) to prevent false-change detection
- Only saves frames that are meaningfully different from the previous saved state
- Configurable thresholds: `motion_threshold` (default: `0.98`) and `change_threshold` (default: `0.95`)

**Step 2 — VLM Board Reading** (`vision_agent.py`)
- Loads **Qwen2.5-VL-7B-Instruct** with **4-bit quantization** (runs on 8GB–12GB VRAM)
- Pedagogical OCR system prompt: extracts written text, formats equations as **LaTeX**, describes diagrams
- Ignores the presenter, students, and classroom environment — only reads the board
- Outputs a structured Markdown file (`smartboard_context.md`) with one section per timestamp

### Quick Start

```bash
# From the pipeline-vision directory
cd server/pipeline-vision

# Activate venv
source venv/bin/activate       # Linux/macOS
# .\venv\Scripts\activate      # Windows

# Run the full pipeline on a lecture recording
python run_vision_pipeline.py --video "lecture_recording.mp4"

# Or analyse frames you already have (e.g. from the Android app)
python run_vision_pipeline.py --frames-only --frames-dir ./frames
```

### Hardware Requirements (Computation Server)

| Component | Minimum | Recommended |
|-----------|---------|-------------|
| GPU VRAM  | 8 GB (4-bit) | 12 GB (8-bit) |
| GPU       | RTX 3060 | RTX 4070 / RTX 5070 |
| RAM       | 16 GB | 32 GB |
| Python    | 3.10+ | 3.11+ |

---

## Evaluation Report Output

BoardSYNC generates structured faculty evaluation scorecards:

```
Faculty Evaluation Report — Dr. Arvind Ramesh
Course: Operating Systems (CS-401) | Date: 2026-07-24

Board Coverage Score:     87/100
Topics Delivered:         5 / 6 planned syllabus topics
Avg Board Legibility:     High (Qwen2.5-VL OCR)
Teaching Pace:            Optimal (30 stable SSIM states in 45 min)
Audio Clarity:            Clear (Silero VAD + Whisper ASR)
```

---

## License

MIT
