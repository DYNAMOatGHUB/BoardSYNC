"""
Folder-based evaluation for the sequential pipeline (server/orchestrator/run_session.py).

Reads the outputs the earlier stages left in a session folder:
    smartboard_context.md   (pipeline-vision)
    transcript.json / .md   (pipeline-audio)
runs the same 7-agent LangGraph evaluation the API uses, and writes
    evaluation_report.json

Usage (from server/pipeline-reasoning):
    python -m app.run_session_eval --session-dir /path/to/session \
        --faculty "Dr. X" --subject "Operating Systems" --topic "Paging" --topic "TLB"
"""

import os
import json
import argparse
import logging

from app.models.schemas import TeachingContext
from app.models.state import AgentState
from app.graph.faculty_graph import faculty_graph
from app.services import reference_service

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("run_session_eval")


def _read(path: str) -> str:
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    return ""


def build_context_from_session_dir(session_dir: str, faculty_name: str, subject: str,
                                   syllabus_topics: list):
    """Returns (TeachingContext, reference_info). reference_info says what the lecture was compared with."""
    visual = _read(os.path.join(session_dir, "smartboard_context.md"))

    transcript = _read(os.path.join(session_dir, "transcript.md"))
    if not transcript:
        raw = _read(os.path.join(session_dir, "transcript.json"))
        if raw:
            transcript = json.loads(raw).get("full_text", "")

    if not visual and not transcript:
        raise ValueError(f"No smartboard_context.md or transcript in {session_dir}; nothing to evaluate.")
    if not visual:
        logger.warning("No smartboard_context.md — evaluating from audio only.")
    if not transcript:
        logger.warning("No transcript — evaluating from board content only.")

    # Reference material stored for this subject (books, notes, syllabus...) is searched for the passages
    # that matter to this lecture; without any, the old behaviour (topic list only) is kept.
    try:
        manifest, _ = reference_service.load(session_dir)
    except Exception as exc:
        logger.warning(f"Could not read the reference material: {exc}")
        manifest = None
    if manifest is not None:
        rag, ref_info = reference_service.build_rag(session_dir, syllabus_topics, subject, transcript, visual)
        logger.info(f"Reference material: used={ref_info['used']}, excerpts={ref_info['excerpts']}")
    else:
        ref_info = {"used": False, "subject": subject, "topics": syllabus_topics, "resources": [], "excerpts": 0}
        if syllabus_topics:
            rag = "Expected syllabus topics for this session:\n" + "\n".join(f"  - {t}" for t in syllabus_topics)
        else:
            rag = "No syllabus topics provided. Evaluate based on content observed."

    return TeachingContext(
        faculty_name=faculty_name,
        subject=subject,
        session_id=os.path.basename(os.path.normpath(session_dir)),
        transcript=transcript or "No audio transcript available.",
        visual_summary=visual or "No smartboard content available.",
        rag_context=rag,
    ), ref_info


def _dump(obj):
    return obj.model_dump() if obj is not None else None


def evaluate_session_dir(session_dir: str, faculty_name: str, subject: str, syllabus_topics: list) -> dict:
    context, ref_info = build_context_from_session_dir(session_dir, faculty_name, subject, syllabus_topics)
    final = faculty_graph.invoke(AgentState(context=context))
    get = (lambda k: final.get(k)) if isinstance(final, dict) else (lambda k: getattr(final, k, None))

    if get("final_report") is None:
        raise RuntimeError("Evaluation graph finished without a final report.")

    result = {
        "engine": "langgraph-7-agent",
        "faculty_name": faculty_name,
        "subject": subject,
        "session_id": context.session_id,
        "reference": ref_info,
        "report": _dump(get("final_report")),
        "curriculum": _dump(get("curriculum_result")),
        "pedagogy": _dump(get("pedagogy_result")),
        "visual_learning": _dump(get("visual_result")),
        "engagement": _dump(get("engagement_result")),
        "evidence": _dump(get("evidence_result")),
        "audit": _dump(get("audit_result")),
    }
    out = os.path.join(session_dir, "evaluation_report.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    logger.info(f"Evaluation written to {out}")
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Evaluate one session folder with the 7-agent graph")
    p.add_argument("--session-dir", required=True)
    p.add_argument("--faculty", default="Unknown Faculty")
    p.add_argument("--subject", default="Unknown Subject")
    p.add_argument("--topic", action="append", default=[], help="Expected syllabus topic (repeatable)")
    a = p.parse_args()
    evaluate_session_dir(a.session_dir, a.faculty, a.subject, a.topic)
