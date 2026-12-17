import { api } from "./api";
import { useAuthStore } from "./store";

/** No pointer, keyboard, or scroll activity for this long ends the session. */
export const IDLE_MS = 60 * 60 * 1000;
/** Hard cap even if the tab stays active or the JWT is longer. */
export const MAX_SESSION_MS = 12 * 60 * 60 * 1000;

const LAST_KEY = "swappy_last_active";
const PING_MS = 60 * 1000;
let lastPing = 0;

function readJwt(token: string): { exp?: number; iat?: number } | null {
  try {
    const part = token.split(".")[1];
    if (!part) return null;
    const json = atob(part.replace(/-/g, "+").replace(/_/g, "/"));
    return JSON.parse(json) as { exp?: number; iat?: number };
  } catch {
    return null;
  }
}

export function touchActivity() {
  if (typeof window === "undefined") return;
  const nowMs = Date.now();
  const now = String(nowMs);
  try {
    localStorage.setItem(LAST_KEY, now);
    sessionStorage.setItem(LAST_KEY, now);
  } catch {
    /* private mode */
  }
  if (!api.getToken() || nowMs - lastPing < PING_MS) return;
  lastPing = nowMs;
  void api.touchSession().catch(() => {
    /* a 401 already ends the session */
  });
}

/** True when a stored token should no longer keep the studio open. */
export function sessionInvalid(token: string | null): boolean {
  if (!token) return false;
  const payload = readJwt(token);
  if (!payload?.exp) return true;
  const now = Date.now();
  if (now >= payload.exp * 1000) return true;
  if (payload.iat && now - payload.iat * 1000 > MAX_SESSION_MS) return true;

  let stored = 0;
  try {
    stored = Number(
      localStorage.getItem(LAST_KEY) || sessionStorage.getItem(LAST_KEY) || "0",
    );
  } catch {
    stored = 0;
  }
  const anchor = stored || (payload.iat ? payload.iat * 1000 : 0);
  if (!anchor || now - anchor > IDLE_MS) return true;
  return false;
}

export function endSession() {
  api.setToken(null);
  useAuthStore.getState().logout();
  try {
    localStorage.removeItem(LAST_KEY);
    sessionStorage.removeItem(LAST_KEY);
  } catch {
    /* ignore */
  }
  if (typeof window !== "undefined" && window.location.pathname !== "/") {
    window.location.assign("/");
  }
}
