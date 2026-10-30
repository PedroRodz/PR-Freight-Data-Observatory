/**
 * Tiny fetch wrapper — the frontend's equivalent of QueryCrew's utilities/api_call.py.
 *
 * Base URL:
 *   - In development, leave VITE_API_BASE_URL empty: Vite proxies /api to the backend
 *     (see vite.config.js), so there are no CORS problems.
 *   - To point at Pedro's real backend or a deployed one, set VITE_API_BASE_URL in .env.local.
 */

const BASE_URL = (import.meta.env?.VITE_API_BASE_URL ?? '').replace(/\/$/, '');
const TIMEOUT_MS = 10_000;

export class ApiError extends Error {
  constructor(message, { status = 0, detail = null, url = '' } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status; // 0 = network error / timeout
    this.detail = detail;
    this.url = url;
  }

  /** Message written for the person using the dashboard, not for developers. */
  get userMessage() {
    if (this.status === 0) return 'Could not reach the observatory server. Check that the backend is running, then try again.';
    if (this.status === 400) return `The request was not accepted: ${this.detail ?? 'invalid filters'}.`;
    if (this.status === 404) return 'This data is not available from the server.';
    if (this.status === 503) return this.detail ?? 'The data service is temporarily unavailable.';
    return `The server returned an error (${this.status}). Try again in a moment.`;
  }
}

export function buildUrl(path, params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '')).toString();
  return `${BASE_URL}${path}${qs ? `?${qs}` : ''}`;
}

export async function apiGet(path, params = {}, { signal } = {}) {
  const url = buildUrl(path, params);
  const timeout = new AbortController();
  const timer = setTimeout(() => timeout.abort(), TIMEOUT_MS);
  const onAbort = () => timeout.abort();
  signal?.addEventListener('abort', onAbort);

  let res;
  try {
    res = await fetch(url, { signal: timeout.signal, headers: { Accept: 'application/json' } });
  } catch (err) {
    if (signal?.aborted) throw err; // caller cancelled: not an error to show
    throw new ApiError('Network error', { status: 0, url });
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', onAbort);
  }

  if (!res.ok) {
    let detail = null;
    try {
      const body = await res.json();
      detail = typeof body?.detail === 'string' ? body.detail : JSON.stringify(body?.detail);
    } catch {
      /* body was not JSON */
    }
    throw new ApiError(`HTTP ${res.status}`, { status: res.status, detail, url });
  }
  return res.json();
}
