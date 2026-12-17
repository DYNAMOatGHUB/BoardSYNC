/**
 * audioApi.js — pipeline-audio API wrappers
 *
 * All calls route through Nginx:  /api/audio/ → localhost:8100
 */

import { API_BASE, apiFetch } from './apiConfig.js';

const BASE = API_BASE.audio;

/**
 * GET /  — Health check
 * @returns {{ engine_status: string }}
 */
export async function getAudioHealth() {
  return apiFetch(`${BASE}/`);
}

/**
 * POST /api/v1/ingest — Upload an audio file (.wav/.mp3/.m4a/.zip). Returns at once with a job_id;
 * the transcription runs in the background (a 1-hour lecture takes ~4 minutes on the GPU).
 *
 * @param {File} audioFile
 * @returns {{ status: string, job_id: string, poll_url: string, message: string }}
 */
export async function uploadAudioForProcessing(audioFile) {
  const formData = new FormData();
  formData.append('file', audioFile);

  return apiFetch(`${BASE}/api/v1/ingest`, {
    method: 'POST',
    body: formData,
  });
}

/**
 * GET /api/v1/status/{job_id} — Poll an audio job.
 * When status is COMPLETE, `pipeline_output` holds tagged_transcript_markdown, tagged_transcript_json, etc.
 */
export async function getAudioJob(jobId) {
  return apiFetch(`${BASE}/api/v1/status/${jobId}`);
}

/**
 * Poll an audio job until COMPLETE or FAILED.
 * @returns {Promise<Object>} the final job object
 */
export function pollAudioJob(jobId, onUpdate, intervalMs = 3000) {
  return new Promise((resolve, reject) => {
    const interval = setInterval(async () => {
      try {
        const job = await getAudioJob(jobId);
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
