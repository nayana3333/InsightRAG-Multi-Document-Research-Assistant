import { API_URL } from "./api";

const STORAGE_KEY = "insightrag.session";

export function readSession() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY)) || null;
  } catch {
    return null;
  }
}

export function storeSession(session) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(session));
}

export function clearSession() {
  localStorage.removeItem(STORAGE_KEY);
}

/** fetch() against the API with the stored bearer token; broadcasts an event on 401. */
export async function apiFetch(path, options = {}) {
  const session = readSession();
  const headers = new Headers(options.headers || {});
  if (session?.accessToken) headers.set("Authorization", `Bearer ${session.accessToken}`);
  const response = await fetch(`${API_URL}${path}`, { ...options, headers });
  if (response.status === 401 && session) {
    clearSession();
    window.dispatchEvent(new Event("insightrag:auth-expired"));
  }
  return response;
}
