import { messageKey, t, tr } from '../i18n/index.mjs';

let state = { enabled: false, authenticated: true };
const listeners = new Set();

function publish(next) {
  if (state.enabled === next.enabled && state.authenticated === next.authenticated) return state;
  state = { enabled: !!next.enabled, authenticated: !!next.authenticated };
  for (const listener of listeners) listener();
  return state;
}

export function getAccessLockState() {
  return state;
}

export function setAccessLockState(next) {
  return publish(next);
}

export function subscribeAccessLock(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

async function authRequest(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: options.body === undefined ? options.headers : { 'Content-Type': 'application/json', ...options.headers },
  });
  let data = {};
  try { data = await response.json(); } catch {}
  if (!response.ok) {
    const raw = typeof data.error === 'string' ? data.error : tr`请求失败（HTTP ${response.status}）`;
    const error = new Error(t(messageKey(raw)));
    error.status = response.status;
    if (Number.isFinite(data.retry_after)) error.retryAfter = data.retry_after;
    if (data.locked === true) error.locked = true;
    throw error;
  }
  return data;
}

export async function fetchAuthStatus() {
  const data = await authRequest('/api/auth/status');
  return publish({ enabled: !!data.enabled, authenticated: data.authenticated !== false });
}

export async function unlockAccess(password) {
  const data = await authRequest('/api/auth/unlock', {
    method: 'POST',
    body: JSON.stringify({ password }),
  });
  return publish({ enabled: !!data.enabled, authenticated: data.authenticated !== false });
}

export async function lockAccess({ allSessions = false } = {}) {
  const data = await authRequest('/api/auth/lock', {
    method: 'POST',
    body: JSON.stringify({ all_sessions: allSessions }),
  });
  return publish({ enabled: !!data.enabled, authenticated: data.authenticated !== false });
}

export async function saveAccessPassword({ currentPassword, newPassword }) {
  const payload = currentPassword === undefined ? { new_password: newPassword } : { current_password: currentPassword, new_password: newPassword };
  const data = await authRequest('/api/auth/password', {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
  return publish({ enabled: !!data.enabled, authenticated: data.authenticated !== false });
}

export async function disableAccessPassword(currentPassword) {
  const data = await authRequest('/api/auth/password', {
    method: 'DELETE',
    body: JSON.stringify({ current_password: currentPassword }),
  });
  return publish({ enabled: !!data.enabled, authenticated: data.authenticated !== false });
}
