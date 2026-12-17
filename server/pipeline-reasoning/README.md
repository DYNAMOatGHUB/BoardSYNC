
# Pipeline Reasoning

## Status
Active — REST API on port 8102 and folder-based CLI

## Completed

### Multi-Agent Evaluation Engine

Implemented 7 specialized evaluation agents:

1. Curriculum Agent
2. Pedagogy Agent
3. Visual Learning Agent
4. Engagement Agent
5. Evidence Agent
6. Auditor Agent
7. Report Agent

### LangGraph Workflow

TeachingContext
→ Curriculum
→ Pedagogy
→ Visual Learning
→ Engagement
→ Evidence
→ Auditor
→ Report

### Structured Outputs

Implemented Pydantic-based schemas:

- TeachingContext
- CurriculumResult
- PedagogyResult
- VisualLearningResult
- EngagementResult
- EvidenceResult
- AuditResult
- FacultyEvaluationReport

### Local LLM Integration

- Ollama
- Qwen3:8B (Development)
- Structured output validation

### Testing

Completed:

- test_curriculum.py
- test_pedagogy.py
- test_visual_learning.py
- test_engagement.py
- test_evidence.py
- test_auditor.py
- test_report.py
- test_graph.py

### Current Output

Faculty Evaluation Report containing:

- Executive Summary
- Strengths
- Areas for Improvement
- Recommendations
- Final Verdict

## How to run

API (used by the dashboard; started by `server/start_all.sh`):

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8102
```

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | Health check |
| POST | `/api/v1/evaluate` | `{faculty_name, subject, vision_job_id, audio_job_id, syllabus_topics}` → `eval_id` |
| GET | `/api/v1/evaluations/{eval_id}` | Poll status / read the report |
| GET | `/api/v1/evaluations` | List evaluations |

The service fetches the finished vision job (`/api/v1/jobs/{id}` on :8101) and audio job
(`/api/v1/status/{id}` on :8100) itself. Both must be `COMPLETE`.

Folder mode (used by `server/orchestrator/run_session.py`):

```bash
python -m app.run_session_eval --session-dir /path/to/session --faculty "Dr. X" --subject "OS" --topic "Paging"
python run_grader.py --session-dir /path/to/session      # alternative single-model grader (needs torch/transformers/bitsandbytes)
```

Both read `smartboard_context.md` + `transcript.json`/`.md` and write `evaluation_report.json`.

Requires [Ollama](https://ollama.com) with `qwen3:8b` (`ollama pull qwen3:8b`). Copy `.env.example` to `.env` to change settings.

## Next Steps

- RAG over the real syllabus
- Persist evaluations (currently in memory)
