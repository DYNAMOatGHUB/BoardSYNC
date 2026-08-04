# BoardSYNC — Integration Readiness & Implementation Plan

BoardSYNC has four individually-developed modules that now need to be wired together into a cohesive, end-to-end system. This document assesses each module's readiness and lays out the exact integration steps.

---

## Module Readiness Assessment

| Module | Internal Status | Integration-Ready? | Blocker |
|---|---|---|---|
| `pipeline-audio` | ✅ Production-ready FastAPI microservice | ✅ **YES** | None — exposes clean REST API |
| `pipeline-vision` | ✅ Active, runs via CLI script | ⚠️ **PARTIAL** | No REST API wrapper yet; runs as a script, not a service |
| `pipeline-reasoning` | ⚡ Agents + LangGraph graph built & tested | ⚠️ **PARTIAL** | `app/main.py` is just a placeholder (`print("MAIN FILE EXECUTED")`); FastAPI layer is missing |
| `frontend-dashboard` | ✅ Full React 18 app with all 6 views | ⚠️ **PARTIAL** | All data is currently **hardcoded/mocked** — no real API calls to any backend |

> [!IMPORTANT]
> **`backend-core` is still `Planned`** — there is no central API server or database yet.  
> Integration does NOT need to wait for backend-core if the three pipelines expose their own FastAPI endpoints directly.

---

## The Missing Integration Layer: What Needs to Be Built

The three pipelines currently operate in isolation. Integration requires:

1. **`pipeline-vision`** → needs a FastAPI wrapper (like audio already has)
2. **`pipeline-reasoning`** → needs its `main.py` converted into a working FastAPI service
3. **`frontend-dashboard`** → needs real API calls replacing the hardcoded mock data

---

## Proposed Changes

### Phase 1 — Wrap `pipeline-vision` as a FastAPI Microservice

#### [NEW] `pipeline-vision/api.py`
- A `POST /api/v1/process` endpoint that accepts an `.mp4` upload
- Internally calls `frame_extractor.py` and `vision_agent.py`
- Returns structured JSON: `{ frame_count, timestamps[], smartboard_context_md }`
- Runs on port `8001`

#### [MODIFY] [run_vision.sh](file:///home/techpark-11/DYNAMO/BoardSYNC/pipeline-vision/run_vision.sh)
- Add option to start as a FastAPI server instead of a CLI-only script

---

### Phase 2 — Build `pipeline-reasoning` FastAPI Service

#### [MODIFY] [app/main.py](file:///home/techpark-11/DYNAMO/BoardSYNC/pipeline-reasoning/app/main.py)
- Replace the placeholder `print()` with a real FastAPI app
- `POST /api/v1/evaluate` endpoint that accepts:
  - `smartboard_context` (markdown text from vision pipeline)
  - `audio_transcript` (markdown text from audio pipeline)
  - `syllabus_topics` (list of expected topics)
- Invokes `faculty_graph` from `app/graph/faculty_graph.py`
- Returns the `FacultyEvaluationReport` as JSON
- Runs on port `8002`

#### [NEW] `pipeline-reasoning/app/services/context_builder.py`
- Already exists as a file but needs to be implemented to merge vision + audio outputs into a `TeachingContext` object
- This is the **critical bridge** between all three pipelines

---

### Phase 3 — Connect `frontend-dashboard` to Real APIs

All 6 views currently display static/hardcoded data. Each needs real API wiring:

#### [MODIFY] [DashboardView.jsx](file:///home/techpark-11/DYNAMO/BoardSYNC/frontend-dashboard/src/views/DashboardView.jsx)
- `GET pipeline-audio:8000/` → real engine status
- `GET pipeline-vision:8001/` → real vision status

#### [MODIFY] [PipelinesView.jsx](file:///home/techpark-11/DYNAMO/BoardSYNC/frontend-dashboard/src/views/PipelinesView.jsx)
- `POST pipeline-vision:8001/api/v1/process` → upload `.mp4`, get real response
- `POST pipeline-audio:8000/api/v1/ingest` → upload `.wav`, get real transcript
- Show real processing status, timestamps, and SSIM frame counts

#### [MODIFY] [LecturesView.jsx](file:///home/techpark-11/DYNAMO/BoardSYNC/frontend-dashboard/src/views/LecturesView.jsx)
- Load real `smartboard_context.md` content from vision pipeline response
- Load real transcript from audio pipeline response

#### [MODIFY] [ReportsView.jsx](file:///home/techpark-11/DYNAMO/BoardSYNC/frontend-dashboard/src/views/ReportsView.jsx)
- `POST pipeline-reasoning:8002/api/v1/evaluate` → get real `FacultyEvaluationReport`
- Replace hardcoded `87/100` scores with real evaluation output

#### [NEW] `frontend-dashboard/src/api/` directory
- `audioApi.js` — axios/fetch wrappers for audio pipeline
- `visionApi.js` — axios/fetch wrappers for vision pipeline
- `reasoningApi.js` — axios/fetch wrappers for reasoning pipeline

---

## Integration Architecture (Post-Integration)

```
[Browser / Frontend Dashboard :3000]
         │
         ├──→ pipeline-audio  :8000  → FastAPI (READY ✅)
         ├──→ pipeline-vision :8001  → FastAPI (TO BUILD 🔨)
         └──→ pipeline-reasoning :8002 → FastAPI (TO BUILD 🔨)
                    ↑
         consumes outputs of vision + audio
```

---

## Open Questions

> [!IMPORTANT]
> **Q1: Port allocation** — Should each pipeline run on its own port (`8000`, `8001`, `8002`) directly, or should we put an Nginx/reverse-proxy in front so the frontend hits a single base URL?  
> _(Direct ports = simpler now; reverse-proxy = cleaner for production)_

> [!IMPORTANT]
> **Q2: LLM for `pipeline-reasoning`** — The `requirements.txt` lists `langchain-google-genai` but the README says `Ollama + Qwen3:8B`. Which LLM backend should the FastAPI service use? Both? Configurable via `.env`?

> [!IMPORTANT]
> **Q3: CORS** — The frontend at `localhost:3000` calling backends at `localhost:8000/8001/8002` will hit CORS issues. Should we add `fastapi.middleware.cors` to all three backend services?

> [!IMPORTANT]
> **Q4: Data handoff format** — After `pipeline-vision` outputs `smartboard_context.md` and `pipeline-audio` outputs a transcript `.md`, who builds the `TeachingContext`?
> - Option A: The frontend assembles both outputs and sends them to `pipeline-reasoning`
> - Option B: `pipeline-reasoning` directly fetches from the other two services

---

## Execution Order

```
Step 1 → Wrap pipeline-vision in FastAPI                  [~2-3 hours dev]
Step 2 → Build pipeline-reasoning FastAPI + context_builder [~3-4 hours dev]
Step 3 → Add CORS middleware to all backends               [~30 min]
Step 4 → Build frontend/src/api/ layer                    [~2 hours dev]
Step 5 → Wire each view (PipelinesView first, then others) [~3-4 hours dev]
Step 6 → End-to-end test with a real lecture video         [~1-2 hours]
```

---

## Verification Plan

### Automated
- Run existing `pipeline-reasoning/tests/test_graph.py` after FastAPI is added to confirm the graph still works
- `curl` smoke tests for all three FastAPI health endpoints

### Manual
- Upload a real lecture `.mp4` via PipelinesView → confirm vision output appears in LecturesView
- Upload a `.wav` → confirm transcript appears in LecturesView
- Trigger reasoning evaluation → confirm real scores replace hardcoded ones in ReportsView
