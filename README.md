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
│   ├── frontend-dashboard/     ✅ ACTIVE  — Web dashboard, path router, board OCR & faculty reports
│   ├── pipeline-vision/        ✅ ACTIVE  — Smartboard frame extraction + VLM transcription
│   ├── pipeline-audio/         ✅ ACTIVE  — Audio normalization, VAD, diarization, Whisper ASR
│   ├── pipeline-reasoning/     ⚡ READY   — Evaluation engine, scoring, report generation
│   └── backend-core/           🔜 PLANNED — API server, database, auth
└── client/
    └── edge-apk/               ✅ ACTIVE  — Android app for on-device lecture capture
```

---

## Module Status & Feature Matrix

| Module | Purpose | Status | Key Stack |
|--------|---------|--------|-----------|
| `frontend-dashboard` | Web UI for HoDs, faculty & students with path routing | ✅ Active | React 18, Vite, React Router, Recharts, KaTeX |
| `pipeline-vision` | Smartboard frame extraction & VLM board OCR | ✅ Active | SSIM Filtering, Qwen2.5-VL-7B (4-bit) |
| `pipeline-audio` | FFmpeg normalization → Silero VAD → speaker diarization → Whisper-Turbo ASR | ✅ Active | PyTorch, Whisper-Turbo, Silero VAD |
| `edge-apk` | Android app for automated classroom recording | ✅ Active | Kotlin, Android SDK |
| `pipeline-reasoning` | Evaluation engine — scores teaching quality, generates faculty report | ⚡ Ready | BoardSYNC Reasoning Evaluator |
| `backend-core` | FastAPI server, PostgreSQL, job queue (Celery), auth | Planned | Python, FastAPI, PostgreSQL |

---

## frontend-dashboard — Web Application & Path Navigation

**Status: ✅ Active**

A modern, glassmorphic Web Dashboard built for institutions, HoDs, faculty self-review, and students.

### Key Navigation Paths & Routes

- `/dashboard` — Overview metrics (Total Lectures, Board Legibility 89.5, SSIM extraction 99.2%), live classroom camera stream simulator, recent evaluations table, weekly score trends.
- `/lectures` — Smartboard OCR inspector with timestamped SSIM board frames (`02m_15s`, `06m_03s`), KaTeX LaTeX equation rendering, and synchronized Whisper audio transcripts.
- `/reports` — Objective faculty scorecards (87/100), topic coverage matrix with time spent per topic, Recharts visual analytics, and HoD executive summary.
- `/pipelines` — Real-time multi-pipeline system monitor (`pipeline-vision`, `pipeline-audio`, `pipeline-reasoning`, `edge-apk`), GPU VRAM status, and live `.mp4` video uploader simulator.
- `/qa` — Interactive RAG AI Tutor assistant for querying lecture board math and concept notes.
- `/settings` — SSIM motion threshold (`0.98`) & change threshold (`0.95`) sliders, VLM quantization options (4-bit vs 8-bit), and Edge APK device pairing.

### Quick Start

```bash
# From repository root, navigate to frontend-dashboard
cd server/frontend-dashboard

# Install dependencies
npm install

# Run local development server
npm run dev

# Build production bundle
npm run build
```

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
.\venv\Scripts\activate        # Windows
# source venv/bin/activate     # Linux/macOS

# Run the full pipeline on a lecture recording
python run_vision_pipeline.py --video "lecture_recording.mp4"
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
