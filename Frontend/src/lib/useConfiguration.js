import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "../auth-client";

const RETRY_MS = 3000;

/**
 * Tracks whether the server and its AI provider are usable.
 * status: "checking" | "ready" | "missing" (no/invalid API key) | "offline" (server unreachable, retries itself).
 */
export default function useConfiguration() {
  const [state, setState] = useState({ status: "checking", model: null, message: "" });
  const timer = useRef(null);
  const mounted = useRef(true);

  const check = useCallback(async (refresh = false) => {
    clearTimeout(timer.current);
    try {
      const response = await apiFetch(`/configuration${refresh ? "?refresh=true" : ""}`);
      if (!response.ok) throw new Error("unavailable");
      const result = await response.json();
      if (!mounted.current) return;
      setState(
        result.aiConfigured
          ? { status: "ready", model: result.model, message: "" }
          : {
              status: "missing",
              model: result.model,
              message: result.configurationError || "The AI provider is not configured on the server.",
            },
      );
    } catch {
      if (!mounted.current) return;
      setState((current) => ({ ...current, status: "offline", message: "Can't reach the server. Retrying…" }));
      timer.current = setTimeout(() => check(), RETRY_MS);
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    check();
    return () => {
      mounted.current = false;
      clearTimeout(timer.current);
    };
  }, [check]);

  return { ...state, recheck: () => check(true) };
}
