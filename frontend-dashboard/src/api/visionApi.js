/**
 * visionApi.js — pipeline-vision API wrappers
 *
 * All calls route through Nginx:  /api/vision/ → localhost:8001
 */

import { API_BASE, apiFetch } from './apiConfig.js';

const BASE = API_BASE.vision;

/**
 * GET /  — Health check
 * @returns {{ engine_status: string, active_jobs: number, total_jobs: number }}
 */
export async function getVisionHealth() {
  return apiFetch(`${BASE}/`);
}

/**
 * POST /api/v1/process — Upload an .mp4 and start the vision pipeline.
 *
 * @param {File}   videoFile         - The .mp4 file to upload
 * @param {number} motionThreshold   - SSIM motion threshold (default 0.98)
 * @param {number} changeThreshold   - SSIM change threshold (default 0.95)
 * @returns {{ status: string, job_id: string, poll_url: string, message: string }}
 */
export async function uploadVideoForProcessing(videoFile, motionThreshold = 0.98, changeThreshold = 0.95) {
  const formData = new FormData();
  formData.append('file', videoFile);

  const url = `${BASE}/api/v1/process?motion_threshold=${motionThreshold}&change_threshold=${changeThreshold}`;
  return apiFetch(url, {
    method: 'POST',
    body: formData,
  });
}

/**
 * GET /api/v1/jobs/{job_id} — Poll job status.
 *
 * @param {string} jobId
 * @returns {{
 *   job_id: string,
 *   status: 'QUEUED'|'EXTRACTING'|'ANALYZING'|'COMPLETE'|'FAILED',
 *   stage: string,
 *   frame_count: number|null,
 *   timestamps: string[],
 *   transcript_md: string|null,
 *   elapsed_seconds: number|null,
 *   error: string|null
 * }}
 */
export async function getVisionJob(jobId) {
  return apiFetch(`${BASE}/api/v1/jobs/${jobId}`);
}

/**
 * GET /api/v1/jobs — List all vision jobs.
 * @returns {{ total: number, jobs: Array }}
 */
export async function listVisionJobs() {
  return apiFetch(`${BASE}/api/v1/jobs`);
}

/**
 * Poll a vision job until it reaches COMPLETE or FAILED.
 *
 * @param {string}   jobId       - Job ID to poll
 * @param {Function} onUpdate    - Callback called with the job object on every poll
 * @param {number}   intervalMs  - Poll interval in ms (default 3000)
 * @returns {Promise<Object>}    - Resolves with the final job object (COMPLETE or FAILED)
 */
export function pollVisionJob(jobId, onUpdate, intervalMs = 3000) {
  return new Promise((resolve, reject) => {
    const interval = setInterval(async () => {
      try {
        const job = await getVisionJob(jobId);
        onUpdate(job);
        if (job.status === 'COMPLETE' || job.status === 'FAILED') {
          clearInterval(interval);
          resolve(job);
        }
      } catch (err) {
        clearInterval(interval);
        reject(err);
      }
    }, intervalMs);
  });
}
