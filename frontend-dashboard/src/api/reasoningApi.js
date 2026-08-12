/**
 * reasoningApi.js — pipeline-reasoning API wrappers
 *
 * All calls route through Nginx:  /api/reasoning/ → localhost:8002
 */

import { API_BASE, apiFetch } from './apiConfig.js';

const BASE = API_BASE.reasoning;

/**
 * GET /  — Health check
 * @returns {{ engine_status: string, active_evaluations: number }}
 */
export async function getReasoningHealth() {
  return apiFetch(`${BASE}/`);
}

/**
 * POST /api/v1/evaluate — Start a faculty evaluation.
 *
 * pipeline-reasoning will internally fetch the vision and audio job outputs
 * using the provided job IDs (Option B architecture).
 *
 * @param {{
 *   faculty_name: string,
 *   subject: string,
 *   vision_job_id: string,
 *   audio_job_id: string,
 *   syllabus_topics?: string[]
 * }} params
 * @returns {{ status: string, eval_id: string, poll_url: string }}
 */
export async function startEvaluation({ faculty_name, subject, vision_job_id, audio_job_id, syllabus_topics = [] }) {
  return apiFetch(`${BASE}/api/v1/evaluate`, {
    method: 'POST',
    body: JSON.stringify({ faculty_name, subject, vision_job_id, audio_job_id, syllabus_topics }),
  });
}

/**
 * GET /api/v1/evaluations/{eval_id} — Poll evaluation status.
 *
 * @param {string} evalId
 * @returns {{
 *   eval_id: string,
 *   status: 'QUEUED'|'BUILDING'|'EVALUATING'|'COMPLETE'|'FAILED',
 *   stage: string,
 *   faculty_name: string,
 *   elapsed_seconds: number|null,
 *   error: string|null,
 *   report: {
 *     executive_summary: string,
 *     strengths: string[],
 *     areas_for_improvement: string[],
 *     recommendations: string[],
 *     final_verdict: string
 *   }|null
 * }}
 */
export async function getEvaluation(evalId) {
  return apiFetch(`${BASE}/api/v1/evaluations/${evalId}`);
}

/**
 * GET /api/v1/evaluations — List all evaluations (summary only).
 * @returns {{ total: number, evaluations: Array }}
 */
export async function listEvaluations() {
  return apiFetch(`${BASE}/api/v1/evaluations`);
}

/**
 * Poll an evaluation until COMPLETE or FAILED.
 *
 * @param {string}   evalId      - Evaluation ID to poll
 * @param {Function} onUpdate    - Called with the evaluation object on every tick
 * @param {number}   intervalMs  - Poll interval in ms (default 5000 — LLM inference is slow)
 * @returns {Promise<Object>}    - Resolves with the final evaluation (COMPLETE or FAILED)
 */
export function pollEvaluation(evalId, onUpdate, intervalMs = 5000) {
  return new Promise((resolve, reject) => {
    const interval = setInterval(async () => {
      try {
        const ev = await getEvaluation(evalId);
        onUpdate(ev);
        if (ev.status === 'COMPLETE' || ev.status === 'FAILED') {
          clearInterval(interval);
          resolve(ev);
        }
      } catch (err) {
        clearInterval(interval);
        reject(err);
      }
    }, intervalMs);
  });
}
