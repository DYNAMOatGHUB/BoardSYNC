/**
 * BoardSYNC Frontend API — Base Configuration
 *
 * All API calls go through the Nginx reverse proxy on port 80.
 * Nginx routes:
 *   /api/vision/    → pipeline-vision  (port 8001)
 *   /api/audio/     → pipeline-audio   (port 8000)
 *   /api/reasoning/ → pipeline-reasoning (port 8002)
 *
 * In development (npm run dev), Vite proxies these paths automatically.
 */

export const API_BASE = {
  vision:    '/api/vision',
  audio:     '/api/audio',
  reasoning: '/api/reasoning',
};

/**
 * Generic fetch wrapper with error handling.
 * Returns parsed JSON on success, throws an Error with a clear message on failure.
 */
export async function apiFetch(url, options = {}) {
  let response;
  try {
    response = await fetch(url, {
      ...options,
      headers: {
        ...(options.headers || {}),
        // Don't set Content-Type for FormData — browser sets it with boundary
        ...(options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      },
    });
  } catch (networkError) {
    throw new Error(`Network error reaching ${url}: ${networkError.message}`);
  }

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      detail = body.detail || body.message || JSON.stringify(body);
    } catch {
      // response body not JSON — use status text
      detail = `${response.status} ${response.statusText}`;
    }
    throw new Error(`API error from ${url}: ${detail}`);
  }

  return response.json();
}
