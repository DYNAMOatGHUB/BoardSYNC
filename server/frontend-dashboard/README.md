# BoardSYNC — Frontend Dashboard

> **Status: Active ✅**

The web dashboard for running the BoardSYNC pipelines on a lecture and reading the results:
smartboard transcriptions (with LaTeX), speech transcripts and the faculty evaluation report.

---

## Pages

- `/dashboard` — Health of pipeline-vision, pipeline-audio and pipeline-reasoning, and recent vision jobs.
- `/process` — Upload a lecture video (.mp4) for the vision pipeline and its audio (.wav/.mp3/.zip) for the audio pipeline. Both run as background jobs; the page polls them and shows the board transcription and the transcript.
- `/reports` — Enter faculty name, subject and syllabus topics, then run the 7-agent evaluation on the last vision + audio jobs and read the report.
- `/pipelines` — Pipeline monitor with health, ports and a direct video uploader.

The dashboard calls the pipelines through `/api/vision`, `/api/audio` and `/api/reasoning`.
Nginx (port 9100) routes these in production; the Vite dev server proxies them the same way.

---

## Getting Started

```bash
cd server/frontend-dashboard
npm install
npm run dev        # http://localhost:9101
npm run build      # production bundle in dist/
```

Normally you start it together with everything else via `server/start_all.sh`
and open the gateway at `http://localhost:9100/`.

---

## Built With

- **React 18** + **Vite 5**
- **React Router DOM v6**
- **KaTeX** (LaTeX rendering)
- **Lucide Icons**
