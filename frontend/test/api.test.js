import test from 'node:test';
import assert from 'node:assert/strict';
import {
  getSubjects,
  login,
  askQuestion,
  ingestDocument,
  retryWhileWaking,
  ApiError,
} from '../src/api.js';
import { getSession, saveSession, clearSession, isSessionExpired } from '../src/session.js';

test('getSubjects: fetches active subjects without auth header', async () => {
  let capturedUrl = null;
  let capturedOptions = null;

  const mockFetch = async (url, options) => {
    capturedUrl = url;
    capturedOptions = options;
    return {
      ok: true,
      status: 200,
      json: async () => ({ subjects: ['Database Management Systems', 'Operating Systems'] }),
    };
  };

  const res = await getSubjects({ fetchImpl: mockFetch, baseUrl: 'http://127.0.0.1:8000' });
  assert.equal(capturedUrl, 'http://127.0.0.1:8000/subjects');
  assert.equal(capturedOptions.method, 'GET');
  assert.equal(capturedOptions.headers['Authorization'], undefined);
  assert.deepEqual(res.subjects, ['Database Management Systems', 'Operating Systems']);
});

test('getSubjects: throws ApiError on failure with server detail', async () => {
  const mockFetch = async () => ({
    ok: false,
    status: 500,
    json: async () => ({ detail: 'Database unavailable' }),
  });

  await assert.rejects(
    async () => {
      await getSubjects({ fetchImpl: mockFetch });
    },
    (err) => {
      assert.ok(err instanceof ApiError);
      assert.equal(err.status, 500);
      assert.equal(err.detail, 'Database unavailable');
      assert.equal(err.message, 'Database unavailable');
      return true;
    }
  );
});

test('login: submits credentials to /auth/login and returns token response', async () => {
  let capturedUrl = null;
  let capturedBody = null;

  const mockFetch = async (url, options) => {
    capturedUrl = url;
    capturedBody = JSON.parse(options.body);
    return {
      ok: true,
      status: 200,
      json: async () => ({
        access_token: 'fake-jwt-token',
        token_type: 'bearer',
        role: 'student',
        expires_in: 3600,
      }),
    };
  };

  const res = await login('student1', 'correct-password', { fetchImpl: mockFetch });
  assert.equal(capturedUrl, '/auth/login');
  assert.equal(capturedBody.username, 'student1');
  assert.equal(capturedBody.password, 'correct-password');
  assert.equal(res.access_token, 'fake-jwt-token');
  assert.equal(res.role, 'student');
});

test('login: throws ApiError on 401 invalid credentials', async () => {
  const mockFetch = async () => ({
    ok: false,
    status: 401,
    json: async () => ({ detail: 'Invalid username or password.' }),
  });

  await assert.rejects(
    async () => {
      await login('student1', 'wrong-password', { fetchImpl: mockFetch });
    },
    (err) => {
      assert.ok(err instanceof ApiError);
      assert.equal(err.status, 401);
      assert.equal(err.detail, 'Invalid username or password.');
      return true;
    }
  );
});

test('askQuestion: rejects immediately if token is absent', async () => {
  let fetchCalled = false;
  const mockFetch = async () => {
    fetchCalled = true;
    return { ok: true };
  };

  await assert.rejects(
    async () => {
      await askQuestion({ query: 'What is indexing?' }, null, { fetchImpl: mockFetch });
    },
    (err) => {
      assert.ok(err instanceof ApiError);
      assert.equal(err.status, 401);
      return true;
    }
  );
  assert.equal(fetchCalled, false);
});

test('askQuestion: attaches Bearer token and sends query payload', async () => {
  let capturedAuth = null;
  let capturedBody = null;

  const mockFetch = async (url, options) => {
    capturedAuth = options.headers['Authorization'];
    capturedBody = JSON.parse(options.body);
    return {
      ok: true,
      status: 200,
      json: async () => ({
        query: 'What is B+ tree?',
        answer: 'A B+ tree is a self-balancing search tree.',
        citations: [
          {
            chunk_id: 'c1',
            source_file: 'synthetic_dbms.pdf',
            unit: 1,
            page: 2,
            page_kind: 'pdf_page',
            snippet: 'B+ tree indexes organize keys in sorted leaf nodes.',
          },
        ],
        refused: false,
      }),
    };
  };

  const res = await askQuestion(
    { query: 'What is B+ tree?', subject: 'Database Management Systems', unit: 1 },
    'token-xyz',
    { fetchImpl: mockFetch }
  );

  assert.equal(capturedAuth, 'Bearer token-xyz');
  assert.equal(capturedBody.query, 'What is B+ tree?');
  assert.equal(capturedBody.subject, 'Database Management Systems');
  assert.equal(capturedBody.unit, 1);
  assert.equal(res.citations.length, 1);
  assert.equal(res.citations[0].page_kind, 'pdf_page');
});

test('askQuestion: formats FastAPI validation error details array', async () => {
  const mockFetch = async () => ({
    ok: false,
    status: 422,
    json: async () => ({
      detail: [
        { loc: ['body', 'query'], msg: 'Field required' },
        { loc: ['body', 'unit'], msg: 'Input should be greater than or equal to 1' },
      ],
    }),
  });

  await assert.rejects(
    async () => {
      await askQuestion({}, 'token-xyz', { fetchImpl: mockFetch });
    },
    (err) => {
      assert.ok(err instanceof ApiError);
      assert.equal(err.status, 422);
      assert.ok(err.message.includes('query: Field required'));
      assert.ok(err.message.includes('unit: Input should be greater than or equal to 1'));
      return true;
    }
  );
});

test('ingestDocument: attaches Bearer token and transmits multipart FormData without overriding Content-Type', async () => {
  let capturedAuth = null;
  let capturedHeaders = null;
  let capturedBody = null;

  const mockFetch = async (url, options) => {
    capturedAuth = options.headers['Authorization'];
    capturedHeaders = options.headers;
    capturedBody = options.body;
    return {
      ok: true,
      status: 200,
      json: async () => ({
        status: 'indexed',
        source_file: 'notes.pdf',
        document_id: 'doc-123',
        chunks_indexed: 4,
        chunks_total: 4,
        replaced_chunks: 0,
        warnings: [],
      }),
    };
  };

  const fakeFormData = { mock: 'form-data' };
  const res = await ingestDocument(fakeFormData, 'admin-token', { fetchImpl: mockFetch });

  assert.equal(capturedAuth, 'Bearer admin-token');
  assert.equal(capturedHeaders['Content-Type'], undefined); // Must let fetch generate boundary
  assert.equal(capturedBody, fakeFormData);
  assert.equal(res.status, 'indexed');
  assert.equal(res.chunks_indexed, 4);
});

test('ingestDocument: throws 403 ApiError on student role rejection', async () => {
  const mockFetch = async () => ({
    ok: false,
    status: 403,
    json: async () => ({ detail: 'Operation requires one of roles: admin' }),
  });

  await assert.rejects(
    async () => {
      await ingestDocument({}, 'student-token', { fetchImpl: mockFetch });
    },
    (err) => {
      assert.ok(err instanceof ApiError);
      assert.equal(err.status, 403);
      assert.ok(err.message.includes('admin'));
      return true;
    }
  );
});

test('ingestDocument: throws 413 ApiError on oversize upload', async () => {
  const mockFetch = async () => ({
    ok: false,
    status: 413,
    json: async () => ({ detail: 'Uploaded file exceeds the maximum allowed size of 25 MB.' }),
  });

  await assert.rejects(
    async () => {
      await ingestDocument({}, 'admin-token', { fetchImpl: mockFetch });
    },
    (err) => {
      assert.ok(err instanceof ApiError);
      assert.equal(err.status, 413);
      assert.ok(err.message.includes('exceeds the maximum allowed size'));
      return true;
    }
  );
});

test('session: saves, retrieves, and clears session data', () => {
  const mockStorage = {
    data: {},
    getItem(k) {
      return this.data[k] || null;
    },
    setItem(k, v) {
      this.data[k] = v;
    },
    removeItem(k) {
      delete this.data[k];
    },
  };

  assert.equal(getSession(mockStorage), null);

  saveSession({ token: 'jwt-123', role: 'admin', username: 'faculty1', expires_in: 3600 }, mockStorage);
  const loaded = getSession(mockStorage);
  assert.equal(loaded.token, 'jwt-123');
  assert.equal(loaded.role, 'admin');
  assert.equal(loaded.username, 'faculty1');

  clearSession(mockStorage);
  assert.equal(getSession(mockStorage), null);
});

test('session: handles corrupted session gracefully', () => {
  const mockStorage = {
    getItem() {
      return 'not valid json {{{';
    },
  };
  assert.equal(getSession(mockStorage), null);
});

test('session: clears expired JWT session automatically on load', () => {
  const pastExp = Math.floor(Date.now() / 1000) - 60;
  const header = Buffer.from(JSON.stringify({ alg: 'HS256', typ: 'JWT' })).toString('base64url');
  const payload = Buffer.from(JSON.stringify({ sub: 'u1', role: 'student', exp: pastExp })).toString('base64url');
  const expiredJwt = `${header}.${payload}.sig`;
  let removed = false;
  const mockStorage = {
    data: { g62_academic_session: JSON.stringify({ token: expiredJwt, role: 'student', username: 'u1' }) },
    getItem(k) {
      return this.data[k] || null;
    },
    removeItem(k) {
      removed = true;
      delete this.data[k];
    },
  };
  assert.equal(isSessionExpired({ token: expiredJwt }), true);
  assert.equal(getSession(mockStorage), null);
  assert.equal(removed, true);
});

test('getSubjects: surfaces actionable error on truncated non-JSON 200 payload', async () => {
  const mockFetch = async () => ({
    ok: true,
    status: 200,
    json: async () => {
      throw new SyntaxError('Unexpected token <');
    },
  });

  await assert.rejects(
    async () => getSubjects({ fetchImpl: mockFetch }),
    (err) => err instanceof ApiError && err.status === 200 && /non-JSON/.test(err.message)
  );
});

const sleepingFetch = (_url, { signal }) =>
  new Promise((_resolve, reject) => {
    signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')));
  });

const okFetch = async () => ({ ok: true, status: 200, json: async () => ({ subjects: ['A'] }) });

test('requests: a timeout is reported instead of looking like a cancelled request', async () => {
  await assert.rejects(
    askQuestion({ query: 'q' }, 'token', { fetchImpl: sleepingFetch, timeoutMs: 5 }),
    (err) => err instanceof ApiError && err.unreachable && /took too long/.test(err.message)
  );
  await assert.rejects(
    ingestDocument(new FormData(), 'token', { fetchImpl: sleepingFetch, timeoutMs: 5 }),
    (err) => err instanceof ApiError && /will not be added twice/.test(err.message)
  );
});

test('requests: a timeout while reading the reply is still a timeout', async () => {
  const fetchImpl = async (url, options) => ({
    ok: true,
    status: 200,
    json: () => sleepingFetch(url, options),
  });
  await assert.rejects(getSubjects({ fetchImpl, timeoutMs: 5 }), /took too long/);
});

test('requests: a cancel by the page stays an AbortError', async () => {
  const controller = new AbortController();
  const pending = getSubjects({ fetchImpl: sleepingFetch, signal: controller.signal });
  controller.abort();
  await assert.rejects(pending, { name: 'AbortError' });
});

test('requests: only failures without an app reply count as unreachable', async () => {
  const reply = (status, body) => async () => ({
    ok: false,
    status,
    json: async () => {
      if (!body) throw new SyntaxError('not JSON');
      return body;
    },
  });
  const failure = (fetchImpl) => getSubjects({ fetchImpl }).catch((err) => err);
  const offline = async () => {
    throw new TypeError('Failed to fetch');
  };

  assert.equal((await failure(offline)).unreachable, true);
  assert.equal((await failure(reply(502))).unreachable, true);
  const busy = await failure(reply(503, { detail: 'The assistant is busy.' }));
  assert.equal(busy.unreachable, false);
  assert.equal(busy.message, 'The assistant is busy.');
  assert.equal((await failure(reply(500))).unreachable, false);
});

test('retryWhileWaking: retries an unreachable server and notifies once', async () => {
  let calls = 0;
  let notices = 0;
  const fetchImpl = async (...args) => {
    calls += 1;
    if (calls < 3) throw new TypeError('Failed to fetch');
    return okFetch(...args);
  };
  const result = await retryWhileWaking(() => getSubjects({ fetchImpl }), {
    onWaking: () => (notices += 1),
    retryDelayMs: 1,
  });
  assert.deepEqual(result.subjects, ['A']);
  assert.equal(calls, 3);
  assert.equal(notices, 1);
});

test('retryWhileWaking: never repeats a wrong password and stops at the deadline', async () => {
  let calls = 0;
  const wrongPassword = async () => {
    calls += 1;
    return { ok: false, status: 401, json: async () => ({ detail: 'Invalid username or password.' }) };
  };
  await assert.rejects(
    retryWhileWaking(() => login('a', 'b', { fetchImpl: wrongPassword })),
    /Invalid username or password/
  );
  assert.equal(calls, 1);

  const down = async () => {
    throw new TypeError('Failed to fetch');
  };
  await assert.rejects(
    retryWhileWaking(() => getSubjects({ fetchImpl: down }), { retryDelayMs: 2, giveUpAfterMs: 10 }),
    /Could not reach the server/
  );
});

test('retryWhileWaking: a slow reply shows the notice, and a cancel stops the retries', async () => {
  let notices = 0;
  await retryWhileWaking(() => new Promise((resolve) => setTimeout(resolve, 20)), {
    onWaking: () => (notices += 1),
    slowAfterMs: 1,
  });
  assert.equal(notices, 1);

  const controller = new AbortController();
  const down = async () => {
    throw new TypeError('Failed to fetch');
  };
  const pending = retryWhileWaking(() => getSubjects({ fetchImpl: down, signal: controller.signal }), {
    signal: controller.signal,
    retryDelayMs: 60000,
  });
  setTimeout(() => controller.abort(), 5);
  await assert.rejects(pending, { name: 'AbortError' });
});
