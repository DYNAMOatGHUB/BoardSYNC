"""
evaluation_service.py
=====================
Thin service layer that invokes the compiled LangGraph faculty_graph with a
TeachingContext and returns a FacultyEvaluationReport.

Keeps the FastAPI layer clean — all LangGraph wiring stays here.
"""

import logging
from app.models.schemas import TeachingContext, FacultyEvaluationReport
from app.models.state import AgentState
from app.graph.faculty_graph import faculty_graph

logger = logging.getLogger(__name__)


def run_evaluation(context: TeachingContext) -> FacultyEvaluationReport:
    """
    Runs the full 7-agent LangGraph evaluation pipeline.

    Flow:
        TeachingContext → Curriculum → Pedagogy → Visual Learning
                       → Engagement → Evidence → Auditor → Report

    Args:
        context: A fully assembled TeachingContext (from context_builder.py).

    Returns:
        A FacultyEvaluationReport with executive summary, strengths,
        areas for improvement, recommendations, and final verdict.

    Raises:
        RuntimeError: If the graph fails to produce a final report.
    """
    logger.info(
        f"[evaluation_service] Starting LangGraph evaluation for "
        f"'{context.faculty_name}' — '{context.subject}' (session: {context.session_id})"
    )

    initial_state = AgentState(context=context)

    try:
        final_state = faculty_graph.invoke(initial_state)
    except Exception as exc:
        logger.error(
            f"[evaluation_service] LangGraph graph raised an exception: {exc}",
            exc_info=True,
        )
        raise RuntimeError(
            f"Faculty evaluation graph failed: {exc}"
        ) from exc

    # faculty_graph returns either an AgentState object or a dict depending on LangGraph version
    if isinstance(final_state, dict):
        final_report = final_state.get("final_report")
    else:
        final_report = getattr(final_state, "final_report", None)

    if final_report is None:
        raise RuntimeError(
            "LangGraph graph completed but 'final_report' is None. "
            "Check the report_agent implementation."
        )

    logger.info(
        f"[evaluation_service] ✅ Evaluation complete for session '{context.session_id}'."
    )
    return final_report
