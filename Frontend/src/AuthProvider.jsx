import { useCallback, useEffect, useMemo, useState } from "react";
import { API_URL, readJson } from "./api";
import AuthContext from "./auth-context";
import { apiFetch, clearSession, readSession, storeSession } from "./auth-client";

export default function AuthProvider({ children }) {
  const [session, setSession] = useState(readSession);
  const [loading, setLoading] = useState(() => Boolean(readSession()));

  // Any API call that gets a 401 clears the stored session and fires this event.
  useEffect(() => {
    const expire = () => setSession(null);
    window.addEventListener("insightrag:auth-expired", expire);
    return () => window.removeEventListener("insightrag:auth-expired", expire);
  }, []);

  // Validate a persisted token once on load.
  useEffect(() => {
    const persisted = readSession();
    if (!persisted) return;
    apiFetch("/auth/me")
      .then((response) => readJson(response, "Session expired."))
      .then((result) => {
        const next = { ...persisted, user: result.user };
        storeSession(next);
        setSession(next);
      })
      .catch(() => {
        clearSession();
        setSession(null);
      })
      .finally(() => setLoading(false));
  }, []);

  const authenticate = useCallback(async (mode, values) => {
    const response = await fetch(`${API_URL}/auth/${mode}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(values),
    });
    const result = await readJson(response, "Authentication failed.");
    storeSession(result);
    setSession(result);
  }, []);

  const value = useMemo(
    () => ({
      user: session?.user || null,
      loading,
      login: (values) => authenticate("login", values),
      register: (values) => authenticate("register", values),
      logout: () => {
        clearSession();
        setSession(null);
      },
    }),
    [session, loading, authenticate],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
