/**
 * Session storage manager for authentication state.
 * Stores JWT token and user metadata in sessionStorage only (never in localStorage, never passwords).
 */

const STORAGE_KEY = 'g62_academic_session';

export function getSession(storage = globalThis.sessionStorage) {
  if (!storage) return null;
  try {
    const raw = storage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const session = JSON.parse(raw);
    if (!session || typeof session !== 'object' || !session.token || !session.role) {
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
  storage.setItem(STORAGE_KEY, JSON.stringify(session));
}

export function clearSession(storage = globalThis.sessionStorage) {
  if (!storage) return;
  try {
    storage.removeItem(STORAGE_KEY);
  } catch {
    // ignore
  }
}
