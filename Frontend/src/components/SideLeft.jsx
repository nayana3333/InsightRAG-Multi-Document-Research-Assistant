import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../auth-client";
import { errorMessage } from "../api";
import { relativeTime } from "../lib/format";
import useAuth from "../useAuth";
import BrandMark from "./BrandMark";

export default function SideLeft({ conversations, selectedChatId, onSelect, onNew, onDeleted }) {
  const { user, logout } = useAuth();
  const [search, setSearch] = useState("");
  const [pendingDelete, setPendingDelete] = useState(null);
  const [error, setError] = useState("");
  const confirmTimer = useRef(null);

  useEffect(() => () => clearTimeout(confirmTimer.current), []);

  const deleteWorkspace = async (conversation) => {
    // First click arms the button; a second click within 4s confirms.
    if (pendingDelete !== conversation.id) {
      setPendingDelete(conversation.id);
      clearTimeout(confirmTimer.current);
      confirmTimer.current = setTimeout(() => setPendingDelete(null), 4000);
      return;
    }
    clearTimeout(confirmTimer.current);
    setError("");
    try {
      const response = await apiFetch(`/chats/${conversation.id}`, { method: "DELETE" });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(errorMessage(body, "Could not delete the workspace."));
      }
      setPendingDelete(null);
      onDeleted?.(conversation.id);
    } catch (requestError) {
      setPendingDelete(null);
      setError(requestError.message);
    }
  };

  const query = search.trim().toLowerCase();
  const visible = conversations.items.filter((item) => `${item.fileName} ${item.lastMessage}`.toLowerCase().includes(query));

  return (
    <div className="flex h-full min-h-0 flex-col p-4">
      <Link to="/" className="mb-5 inline-flex w-fit rounded-lg focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-400" aria-label="InsightRAG home">
        <BrandMark compact />
      </Link>

      <button
        type="button"
        onClick={onNew}
        className="mb-3 flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 px-3 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-500"
      >
        <span aria-hidden="true" className="text-base leading-none">+</span> New workspace
      </button>

      <label className="mb-3 block">
        <span className="sr-only">Search workspaces</span>
        <input
          type="search"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Search workspaces"
          className="w-full rounded-lg border border-white/10 bg-white/[0.03] px-3 py-2 text-sm outline-none placeholder:text-gray-600 focus:border-blue-400/60"
        />
      </label>

      <div className="min-h-0 flex-1 space-y-1.5 overflow-y-auto" aria-label="Workspaces">
        {conversations.loading && <p className="px-1 text-sm text-gray-500">Loading…</p>}
        {(conversations.error || error) && (
          <p role="alert" className="rounded-lg bg-red-950/40 p-2 text-xs text-red-200">
            {error || conversations.error}
          </p>
        )}
        {visible.map((conversation) => {
          const selected = selectedChatId === conversation.id;
          const armed = pendingDelete === conversation.id;
          return (
            <div
              key={conversation.id}
              className={`group relative rounded-xl border transition ${
                selected ? "border-blue-400/40 bg-blue-500/[0.09]" : "border-transparent hover:border-white/10 hover:bg-white/[0.03]"
              }`}
            >
              <button
                type="button"
                onClick={() => onSelect(conversation.id)}
                aria-current={selected ? "true" : undefined}
                className="w-full rounded-xl p-3 pr-16 text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-400"
              >
                <span className="block truncate text-sm font-medium text-gray-100">{conversation.fileName}</span>
                <span className="mt-0.5 block truncate text-xs text-gray-500">{conversation.lastMessage || "No questions yet"}</span>
                <span className="mt-1.5 block text-[11px] text-gray-600">
                  {conversation.documentCount} {conversation.documentCount === 1 ? "doc" : "docs"} · {conversation.messageCount} msgs ·{" "}
                  {relativeTime(conversation.updatedAt)}
                </span>
              </button>
              <button
                type="button"
                onClick={() => deleteWorkspace(conversation)}
                className={`absolute right-2 top-2 rounded-md px-2 py-1 text-[11px] transition ${
                  armed ? "bg-red-600 text-white" : "text-gray-600 hover:bg-red-950 hover:text-red-300 focus-visible:text-red-300 sm:opacity-0 sm:group-hover:opacity-100 sm:focus-visible:opacity-100"
                }`}
                aria-label={armed ? `Confirm delete ${conversation.fileName}` : `Delete ${conversation.fileName}`}
              >
                {armed ? "Confirm" : "Delete"}
              </button>
            </div>
          );
        })}
        {!conversations.loading && visible.length === 0 && (
          <p className="mt-8 px-2 text-center text-sm text-gray-600">
            {conversations.items.length ? "No matching workspaces." : "Your workspaces will appear here."}
          </p>
        )}
      </div>

      <div className="mt-3 flex items-center justify-between gap-2 border-t border-white/[0.07] pt-3">
        <span className="min-w-0 text-xs leading-4 text-gray-500">
          <strong className="block truncate font-medium text-gray-300">{user?.name}</strong>
          <span className="block truncate">{user?.email}</span>
        </span>
        <button type="button" onClick={logout} className="shrink-0 whitespace-nowrap rounded-lg border border-white/10 px-3 py-1.5 text-xs text-gray-300 hover:bg-white/[0.06]">
          Sign out
        </button>
      </div>
    </div>
  );
}
