/**
 * API client module for the G62 Academic Assistant.
 * Uses relative paths by default and a configured API base URL for separate production hosting.
 */

const API_BASE_URL = (import.meta.env?.VITE_API_BASE_URL || '').replace(/\/+$/, '');

export class ApiError extends Error {
  constructor(message, { status, detail, data, unreachable = false } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.data = data;
    // True when no usable reply arrived, for example while free hosting wakes up.
    this.unreachable = unreachable;
  }
}

const TIMEOUT_MESSAGE =
  'The server took too long to respond. It may be waking up. Please try again in a minute.';
const NETWORK_MESSAGE =
  'Could not reach the server. Check your internet connection, or try again in a minute.';
const UPLOAD_TIMEOUT_MESSAGE =
  'The upload took too long to confirm, and may still be processing. Wait a minute, then ' +
  'upload the same file again. It will not be added twice.';
const GATEWAY_STATUSES = new Set([502, 503, 504]);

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

async function requestJson(
  fetchImpl,
  url,
  options,
  { timeoutMs = 45000, timeoutMessage = TIMEOUT_MESSAGE, signal } = {}
) {
  let timedOut = false;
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
    timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeoutMs);
    requestSignal = controller.signal;
  }

  try {
    const response = await fetchImpl(url, {
      ...options,
      ...(requestSignal ? { signal: requestSignal } : {}),
    });

    if (!response.ok) {
      const { message, detail, data } = await extractErrorMessage(response);
      // The app explains its own errors; a gateway page without detail comes from the host.
      const fromHost = GATEWAY_STATUSES.has(response.status) && !detail;
      throw new ApiError(fromHost ? TIMEOUT_MESSAGE : message, {
        status: response.status,
        detail,
        data,
        unreachable: fromHost,
      });
    }

    try {
      return await response.json();
    } catch (err) {
      if (requestSignal?.aborted) throw err;
      throw new ApiError('Server returned an unexpected non-JSON response.', {
        status: response.status,
        detail: null,
        data: null,
      });
    }
  } catch (err) {
    // Only a caller's own abort stays an AbortError, which views ignore.
    if (err instanceof ApiError || signal?.aborted) throw err;
    if (timedOut) throw new ApiError(timeoutMessage, { unreachable: true });
    if (err instanceof TypeError) throw new ApiError(NETWORK_MESSAGE, { unreachable: true });
    throw err;
  } finally {
    if (timer !== null) clearTimeout(timer);
    if (signal && onAbort) {
      signal.removeEventListener('abort', onAbort);
    }
  }
}

function wait(ms, signal) {
  return new Promise((resolve, reject) => {
    const onAbort = () => {
      clearTimeout(timer);
      reject(signal.reason);
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

/**
 * Repeat a request until a sleeping server answers or the time runs out.
 * Use it only for requests that are safe to send twice.
 * onWaking runs once, when the reply is slow or an attempt could not reach the server.
 */
export async function retryWhileWaking(
  send,
  { signal, onWaking, slowAfterMs = 4000, retryDelayMs = 3000, giveUpAfterMs = 90000 } = {}
) {
  let notified = false;
  const notify = () => {
    if (notified || signal?.aborted) return;
    notified = true;
    onWaking?.();
  };
  const slowTimer = setTimeout(notify, slowAfterMs);
  const deadline = Date.now() + giveUpAfterMs;
  try {
    for (;;) {
      try {
        return await send();
      } catch (err) {
        const offline = globalThis.navigator?.onLine === false;
        const canRetry = err instanceof ApiError && err.unreachable && !offline;
        if (!canRetry || Date.now() + retryDelayMs >= deadline) throw err;
        notify();
        await wait(retryDelayMs, signal);
      }
    }
  } finally {
    clearTimeout(slowTimer);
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
    { signal, timeoutMs, timeoutMessage: UPLOAD_TIMEOUT_MESSAGE }
  );
}
