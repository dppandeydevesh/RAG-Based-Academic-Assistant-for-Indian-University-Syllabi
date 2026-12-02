/**
 * Session storage manager for authentication state.
 * Stores JWT token and user metadata in sessionStorage only (never in localStorage, never passwords).
 */

const STORAGE_KEY = 'g62_academic_session';

function decodeJwtExpiryMs(token) {
  if (typeof token !== 'string') return null;
  const parts = token.split('.');
  if (parts.length !== 3 || !parts[1]) return null;
  try {
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), '=');
    const json = typeof atob === 'function'
      ? atob(padded)
      : Buffer.from(padded, 'base64').toString('utf8');
    const payload = JSON.parse(json);
    if (payload && typeof payload.exp === 'number' && Number.isFinite(payload.exp)) {
      return payload.exp * 1000;
    }
  } catch {
    return null;
  }
  return null;
}

export function isSessionExpired(session, nowMs = Date.now()) {
  if (!session || typeof session !== 'object') return true;
  const jwtExpMs = decodeJwtExpiryMs(session.token);
  if (jwtExpMs !== null) {
    return nowMs >= jwtExpMs;
  }
  if (typeof session.savedAt === 'number' && typeof session.expiresIn === 'number') {
    return nowMs >= session.savedAt + session.expiresIn * 1000;
  }
  return false;
}

export function getSession(storage = globalThis.sessionStorage) {
  if (!storage) return null;
  try {
    const raw = storage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const session = JSON.parse(raw);
    if (!session || typeof session !== 'object' || !session.token || !session.role) {
      return null;
    }
    if (isSessionExpired(session)) {
      clearSession(storage);
      return null;
    }
    return session;
  } catch {
    return null;
  }
}

export function saveSession({ token, role, username, expires_in }, storage = globalThis.sessionStorage) {
  if (!storage) return;
  const session = {
    token,
    role,
    username,
    savedAt: Date.now(),
    expiresIn: expires_in,
  };
  try {
    storage.setItem(STORAGE_KEY, JSON.stringify(session));
  } catch {
    // Ignore storage quota or private browsing write failures.
  }
}

export function clearSession(storage = globalThis.sessionStorage) {
  if (!storage) return;
  try {
    storage.removeItem(STORAGE_KEY);
  } catch {
    // ignore
  }
}
