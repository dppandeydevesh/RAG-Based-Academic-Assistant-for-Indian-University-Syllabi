/**
 * API client module for the G62 Academic Assistant.
 * Uses relative paths by default and a configured API base URL for separate production hosting.
 */

const API_BASE_URL = (import.meta.env?.VITE_API_BASE_URL || '').replace(/\/+$/, '');

export class ApiError extends Error {
  constructor(message, { status, detail, data } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.data = data;
  }
}

/**
 * Extract an actionable server error message from JSON response or fallback.
 */
async function extractErrorMessage(response) {
  try {
    const data = await response.json();
    if (data && typeof data === 'object') {
      if (typeof data.detail === 'string') {
        return { message: data.detail, detail: data.detail, data };
      }
      if (Array.isArray(data.detail)) {
        // FastAPI validation errors (422) return detail as array of error objects
        const messages = data.detail.map((err) => {
          const loc = Array.isArray(err.loc) ? err.loc.filter((p) => p !== 'body').join('.') : '';
          return loc ? `${loc}: ${err.msg}` : err.msg;
        });
        const msg = messages.join('; ');
        return { message: msg, detail: msg, data };
      }
      if (typeof data.message === 'string') {
        return { message: data.message, detail: data.message, data };
      }
    }
    return { message: `Request failed with status ${response.status}`, detail: null, data };
  } catch {
    return { message: `Request failed with status ${response.status}`, detail: null, data: null };
  }
}

async function requestJson(fetchImpl, url, options, { timeoutMs = 45000, signal } = {}) {
  let controller = null;
  let timer = null;
  let onAbort = null;
  let requestSignal = signal;

  if (timeoutMs > 0 && typeof AbortController !== 'undefined') {
    controller = new AbortController();
    if (signal) {
      if (signal.aborted) {
        controller.abort();
      } else {
        onAbort = () => controller.abort();
        signal.addEventListener('abort', onAbort, { once: true });
      }
    }
    timer = setTimeout(() => controller.abort(), timeoutMs);
    requestSignal = controller.signal;
  }

  try {
    const response = await fetchImpl(url, {
      ...options,
      ...(requestSignal ? { signal: requestSignal } : {}),
    });

    if (!response.ok) {
      const { message, detail, data } = await extractErrorMessage(response);
      throw new ApiError(message, { status: response.status, detail, data });
    }

    try {
      return await response.json();
    } catch {
      throw new ApiError('Server returned an unexpected non-JSON response.', {
        status: response.status,
        detail: null,
        data: null,
      });
    }
  } finally {
    if (timer !== null) clearTimeout(timer);
    if (signal && onAbort) {
      signal.removeEventListener('abort', onAbort);
    }
  }
}

/**
 * Fetch active subjects configured in the assistant.
 * Public endpoint: GET /subjects
 */
export async function getSubjects({ fetchImpl = globalThis.fetch, baseUrl = API_BASE_URL, signal, timeoutMs } = {}) {
  return requestJson(
    fetchImpl,
    `${baseUrl}/subjects`,
    {
      method: 'GET',
      headers: {
        Accept: 'application/json',
      },
    },
    { signal, timeoutMs }
  );
}

/**
 * Authenticate with username and password.
 * Public endpoint: POST /auth/login
 */
export async function login(username, password, { fetchImpl = globalThis.fetch, baseUrl = API_BASE_URL, signal, timeoutMs } = {}) {
  return requestJson(
    fetchImpl,
    `${baseUrl}/auth/login`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
      },
      body: JSON.stringify({ username, password }),
    },
    { signal, timeoutMs }
  );
}

/**
 * Submit academic query to grounded RAG pipeline.
 * Protected endpoint: POST /ask (requires Bearer token)
 */
export async function askQuestion(payload, token, { fetchImpl = globalThis.fetch, baseUrl = API_BASE_URL, signal, timeoutMs } = {}) {
  if (!token) {
    throw new ApiError('Authentication token is required for /ask', { status: 401 });
  }

  return requestJson(
    fetchImpl,
    `${baseUrl}/ask`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(payload),
    },
    { signal, timeoutMs }
  );
}

/**
 * Ingest document (PDF/DOCX) into retrieval pipeline.
 * Protected endpoint: POST /ingest (requires admin Bearer token)
 * formData must contain: file, subject, doc_type, and optional unit, year.
 */
export async function ingestDocument(formData, token, { fetchImpl = globalThis.fetch, baseUrl = API_BASE_URL, signal, timeoutMs = 120000 } = {}) {
  if (!token) {
    throw new ApiError('Authentication token is required for /ingest', { status: 401 });
  }

  // Note: Do not set Content-Type header when sending FormData; browser / fetch sets multipart boundary automatically
  return requestJson(
    fetchImpl,
    `${baseUrl}/ingest`,
    {
      method: 'POST',
      headers: {
        Accept: 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: formData,
    },
    { signal, timeoutMs }
  );
}
