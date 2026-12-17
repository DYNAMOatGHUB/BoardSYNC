"""
context_builder.py
==================
Option B: pipeline-reasoning fetches outputs directly from pipeline-vision and
pipeline-audio using their job IDs, then assembles a TeachingContext.

This is the critical bridge between all three pipelines.
"""

import os
import logging
import httpx
from typing import List

from app.models.schemas import TeachingContext

logger = logging.getLogger(__name__)

# ── Service URLs — resolved from env vars with localhost defaults
# When running behind Nginx, internal service calls still use direct ports.
VISION_BASE_URL = os.getenv("VISION_API_URL", "http://localhost:8101")
AUDIO_BASE_URL  = os.getenv("AUDIO_API_URL",  "http://localhost:8100")

# HTTP timeout for inter-service calls (pipeline jobs may still be running if
# called too early — the caller should ensure jobs are COMPLETE before evaluating)
REQUEST_TIMEOUT = float(os.getenv("INTER_SERVICE_TIMEOUT_S", "30"))


def _fetch_vision_output(vision_job_id: str) -> str:
    """
    Fetches the completed smartboard_context markdown from pipeline-vision.
    Raises ValueError if the job is not yet COMPLETE or does not exist.
    """
    url = f"{VISION_BASE_URL}/api/v1/jobs/{vision_job_id}"
    logger.info(f"[context_builder] Fetching vision output from {url}")

    try:
        response = httpx.get(url, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
    except httpx.RequestError as exc:
        raise ConnectionError(
            f"Failed to reach pipeline-vision at {VISION_BASE_URL}. "
            f"Is the service running? Error: {exc}"
        )
    except httpx.HTTPStatusError as exc:
        raise ValueError(
            f"pipeline-vision returned HTTP {exc.response.status_code} for job '{vision_job_id}'. "
            f"Response: {exc.response.text}"
        )

    data = response.json()
    status = data.get("status")

    if status != "COMPLETE":
        raise ValueError(
            f"pipeline-vision job '{vision_job_id}' is not complete (current status: '{status}'). "
            f"Stage: {data.get('stage', 'unknown')}. "
            "Wait for the vision pipeline to finish before triggering evaluation."
        )

    transcript_md = data.get("transcript_md")
    if not transcript_md:
        raise ValueError(
            f"pipeline-vision job '{vision_job_id}' is COMPLETE but returned an empty transcript_md."
        )

    logger.info(
        f"[context_builder] Vision output fetched: {len(transcript_md)} chars, "
        f"{len(data.get('timestamps', []))} board states."
    )
    return transcript_md


def _fetch_audio_output(audio_job_id: str) -> str:
    """
    Fetches the completed transcript markdown from pipeline-audio.
    Raises ValueError if the job is not yet complete or does not exist.
    """
    url = f"{AUDIO_BASE_URL}/api/v1/status/{audio_job_id}"
    logger.info(f"[context_builder] Fetching audio output from {url}")

    try:
        response = httpx.get(url, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
    except httpx.RequestError as exc:
        raise ConnectionError(
            f"Failed to reach pipeline-audio at {AUDIO_BASE_URL}. "
            f"Is the service running? Error: {exc}"
        )
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise ValueError(
                f"pipeline-audio job '{audio_job_id}' not found at {url}. "
                "Ensure the audio pipeline is running and the job ID is correct."
            )
        raise ValueError(
            f"pipeline-audio returned HTTP {exc.response.status_code} for job '{audio_job_id}'."
        )

    data = response.json()

    # pipeline-audio runs jobs in the background: only a COMPLETE job has a transcript.
    status = data.get("status")
    if status == "FAILED":
        raise ValueError(
            f"pipeline-audio job '{audio_job_id}' FAILED: {data.get('error', 'unknown error')}"
        )
    if status != "COMPLETE":
        raise ValueError(
            f"pipeline-audio job '{audio_job_id}' is not complete yet (status: {status}, "
            f"stage: {data.get('stage', 'unknown')}). Wait for it to finish, then retry."
        )

    # The transcript is inside pipeline_output
    pipeline_output = data.get("pipeline_output") or {}
    transcript_md = pipeline_output.get("tagged_transcript_markdown", "")

    if not transcript_md:
        raise ValueError(
            f"pipeline-audio job '{audio_job_id}' returned an empty transcript. "
            "Ensure the audio pipeline completed successfully."
        )

    logger.info(
        f"[context_builder] Audio transcript fetched: {len(transcript_md)} chars."
    )
    return transcript_md


def build_context_from_jobs(
    faculty_name: str,
    subject: str,
    session_id: str,
    vision_job_id: str,
    audio_job_id: str,
    syllabus_topics: List[str],
) -> TeachingContext:
    """
    Builds a TeachingContext by fetching outputs from pipeline-vision and
    pipeline-audio, then assembling them into the structured context that
    the LangGraph faculty evaluation graph consumes.

    Args:
        faculty_name:    Name of the faculty member being evaluated.
        subject:         Subject / course name.
        session_id:      Unique evaluation session ID (used as TeachingContext.session_id).
        vision_job_id:   Job ID from pipeline-vision (must be COMPLETE).
        audio_job_id:    Job ID from pipeline-audio (must be COMPLETE).
        syllabus_topics: Expected topics the faculty should have covered.

    Returns:
        A fully assembled TeachingContext ready for the LangGraph evaluation graph.

    Raises:
        ConnectionError: If either pipeline service is unreachable.
        ValueError: If either job is not yet complete or data is missing.
    """
    # Fetch both pipeline outputs
    visual_summary  = _fetch_vision_output(vision_job_id)
    audio_transcript = _fetch_audio_output(audio_job_id)

    # Build an optional RAG context from syllabus topics
    rag_context = ""
    if syllabus_topics:
        rag_context = "Expected syllabus topics for this session:\n" + "\n".join(
            f"  - {topic}" for topic in syllabus_topics
        )
    else:
        rag_context = "No syllabus topics provided. Evaluate based on content observed."

    logger.info(
        f"[context_builder] TeachingContext assembled for '{faculty_name}' — '{subject}' "
        f"(session: {session_id}). Visual: {len(visual_summary)} chars, "
        f"Transcript: {len(audio_transcript)} chars."
    )

    return TeachingContext(
        faculty_name   = faculty_name,
        subject        = subject,
        session_id     = session_id,
        transcript     = audio_transcript,
        visual_summary = visual_summary,
        rag_context    = rag_context,
    )
