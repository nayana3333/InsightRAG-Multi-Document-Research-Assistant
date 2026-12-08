export const API_URL = import.meta.env.VITE_API_URL || "/api";

/** Turns FastAPI's `detail` (string or validation-error list) into one readable message. */
export function errorMessage(body, fallback) {
  const detail = body?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail.map((item) => String(item.msg || "").replace(/^Value error, /, "")).join(" ");
  }
  return fallback;
}

/** Parses a JSON response, throwing a user-friendly Error for non-2xx statuses. */
export async function readJson(response, fallback = "Something went wrong. Please try again.") {
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(errorMessage(body, fallback));
    error.status = response.status;
    throw error;
  }
  return body;
}
