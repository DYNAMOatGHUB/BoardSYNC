# BoardSYNC — Frontend Dashboard

> **Status: Active ✅**

The web dashboard for students, educators, HoDs, and administrators to view live classroom streams, inspect SSIM stable-state smartboard transcriptions with LaTeX equations, review objective faculty performance reports, monitor AI pipelines, and ask questions to the RAG AI Tutor.

---

## Navigation Paths & Routes

- `/dashboard` — Overview metrics, active classroom edge video stream, recent lecture evaluations, and weekly teaching score trends.
- `/lectures` — Smartboard OCR inspector, timestamped SSIM frame timeline (`02m_15s`, `06m_03s`), KaTeX LaTeX equation rendering, and synchronized Whisper audio transcriptions.
- `/reports` — Objective faculty evaluation scorecards (87/100), curriculum topic coverage matrix, teaching pace analysis, and HoD executive summary.
- `/pipelines` — Real-time monitor for `pipeline-vision`, `pipeline-audio`, `pipeline-reasoning`, and `edge-apk` camera nodes, with live `.mp4` video uploader.
- `/qa` — Interactive AI Tutor & RAG Assistant for querying lecture board math and concept notes.
- `/settings` — SSIM motion & change thresholds configuration, GPU VRAM allocation, and Edge APK device pairing.

---

## Getting Started

### Installation

```bash
# Navigate to frontend-dashboard
cd frontend-dashboard

# Install dependencies
npm install
```

### Running Locally

```bash
# Start development server
npm run dev
```

Visit `http://localhost:3000` to interact with the dashboard.

### Build Production Bundle

```bash
# Build for production
npm run build
```

---

## Built With

- **React 18** + **Vite**
- **React Router DOM v6** (Path navigation & routing)
- **Recharts** (Faculty evaluation analytics & topic breakdown)
- **KaTeX** (Mathematical LaTeX equation rendering)
- **Lucide Icons**
