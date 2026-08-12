/**
 * audioApi.js — pipeline-audio API wrappers
 *
 * All calls route through Nginx:  /api/audio/ → localhost:8000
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
 * POST /api/v1/ingest — Upload a .wav or .zip file and run the audio pipeline.
 *
 * @param {File} audioFile  - The .wav or .zip file to upload
 * @returns {{
 *   status: string,
 *   pipeline_output: {
 *     original_file: string,
 *     pipeline_status: string,
 *     whisper_status: string,
 *     processing_time_seconds: number,
 *     tagged_transcript_json: Array,
 *     tagged_transcript_markdown: string,
 *     saved_md_file: string
 *   }
 * }}
 */
export async function uploadAudioForProcessing(audioFile) {
  const formData = new FormData();
  formData.append('file', audioFile);

  return apiFetch(`${BASE}/api/v1/ingest`, {
    method: 'POST',
    body: formData,
  });
}
