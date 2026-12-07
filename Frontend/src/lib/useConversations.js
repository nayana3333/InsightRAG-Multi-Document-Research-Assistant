import { useEffect, useState } from "react";
import { apiFetch } from "../auth-client";
import { readJson } from "../api";

/** The signed-in user's workspaces. Re-fetches whenever `version` changes. */
export default function useConversations(version) {
  const [state, setState] = useState({ items: [], loading: true, error: "" });

  useEffect(() => {
    const controller = new AbortController();
    apiFetch("/chats", { signal: controller.signal })
      .then((response) => readJson(response, "Could not load your workspaces."))
      .then((data) => setState({ items: data.conversations || [], loading: false, error: "" }))
      .catch((error) => {
        if (error.name !== "AbortError") setState((current) => ({ ...current, loading: false, error: error.message }));
      });
    return () => controller.abort();
  }, [version]);

  return state;
}
