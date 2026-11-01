/**
 * API client module for the G62 Academic Assistant.
 * Uses relative paths by default for Vite dev proxy and same-origin production deployment.
 */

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

/**
 * Fetch active subjects configured in the assistant.
 * Public endpoint: GET /subjects
 */
export async function getSubjects({ fetchImpl = globalThis.fetch, baseUrl = '' } = {}) {
  const url = `${baseUrl}/subjects`;
  const response = await fetchImpl(url, {
    method: 'GET',
    headers: {
      Accept: 'application/json',
    },
  });

  if (!response.ok) {
    const { message, detail, data } = await extractErrorMessage(response);
    throw new ApiError(message, { status: response.status, detail, data });
  }

  return response.json();
}

/**
 * Authenticate with username and password.
 * Public endpoint: POST /auth/login
 */
export async function login(username, password, { fetchImpl = globalThis.fetch, baseUrl = '' } = {}) {
  const url = `${baseUrl}/auth/login`;
  const response = await fetchImpl(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
    },
    body: JSON.stringify({ username, password }),
  });

  if (!response.ok) {
    const { message, detail, data } = await extractErrorMessage(response);
    throw new ApiError(message, { status: response.status, detail, data });
  }

  return response.json();
}

/**
 * Submit academic query to grounded RAG pipeline.
 * Protected endpoint: POST /ask (requires Bearer token)
 */
export async function askQuestion(payload, token, { fetchImpl = globalThis.fetch, baseUrl = '' } = {}) {
  if (!token) {
    throw new ApiError('Authentication token is required for /ask', { status: 401 });
  }

  const url = `${baseUrl}/ask`;
  const response = await fetchImpl(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const { message, detail, data } = await extractErrorMessage(response);
    throw new ApiError(message, { status: response.status, detail, data });
  }

  return response.json();
}

/**
 * Ingest document (PDF/DOCX) into retrieval pipeline.
 * Protected endpoint: POST /ingest (requires admin Bearer token)
 * formData must contain: file, subject, doc_type, and optional unit, year.
 */
export async function ingestDocument(formData, token, { fetchImpl = globalThis.fetch, baseUrl = '' } = {}) {
  if (!token) {
    throw new ApiError('Authentication token is required for /ingest', { status: 401 });
  }

  const url = `${baseUrl}/ingest`;
  // Note: Do not set Content-Type header when sending FormData; browser / fetch sets multipart boundary automatically
  const response = await fetchImpl(url, {
    method: 'POST',
    headers: {
      Accept: 'application/json',
      Authorization: `Bearer ${token}`,
    },
    body: formData,
  });

  if (!response.ok) {
    const { message, detail, data } = await extractErrorMessage(response);
    throw new ApiError(message, { status: response.status, detail, data });
  }

  return response.json();
}
