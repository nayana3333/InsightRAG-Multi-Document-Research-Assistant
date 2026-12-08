import { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "../auth-client";
import { errorMessage, readJson } from "../api";
import { readEvents } from "../lib/sse";
import MessageBubble from "./MessageBubble";

const STARTERS = [
  "Give me a short summary of these documents.",
  "What are the key findings or conclusions?",
  "List any dates, numbers or deadlines mentioned.",
  "Where do these documents agree or disagree?",
];

export default function ChatWindow({ chatId, title, documentCount, config, upload, onFiles, onAnswered, onMissing, onOpenLibrary, onOpenSources }) {
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState([]);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [thinking, setThinking] = useState(false);
  const [error, setError] = useState("");
  const [lastQuestion, setLastQuestion] = useState("");
  const endRef = useRef(null);
  const textareaRef = useRef(null);
  const streamRef = useRef(null);
  const onMissingRef = useRef(onMissing);

  useEffect(() => {
    onMissingRef.current = onMissing;
  });

  const aiReady = config.status === "ready";
  const aiOff = config.status === "missing";

  // Load history whenever the workspace changes; cancel any answer still streaming for the old one.
  useEffect(() => {
    streamRef.current?.abort();
    setError("");
    setLastQuestion("");
    setThinking(false);
    setMessages([]);
    if (!chatId) {
      setLoadingMessages(false);
      return undefined;
    }
    const controller = new AbortController();
    setLoadingMessages(true);
    apiFetch(`/chats/${chatId}/messages`, { signal: controller.signal })
      .then((response) => readJson(response, "Could not load this conversation."))
      .then((data) => {
        setMessages(data.messages || []);
        setLoadingMessages(false);
      })
      .catch((requestError) => {
        if (requestError.name === "AbortError") return;
        if (requestError.status === 404) {
          onMissingRef.current?.(); // deleted or someone else's workspace: fall back to the empty state
          return;
        }
        setError(requestError.message);
        setLoadingMessages(false);
      });
    return () => controller.abort();
  }, [chatId]);

  useEffect(() => () => streamRef.current?.abort(), []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [messages, thinking]);

  // Auto-grow the composer up to ~6 lines.
  useEffect(() => {
    const element = textareaRef.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 160)}px`;
  }, [input]);

  const send = useCallback(
    async (text) => {
      const question = text.trim();
      if (!question || !chatId || thinking || !aiReady) return;

      const stamp = Date.now();
      const userId = `local-user-${stamp}`;
      const answerId = `local-ai-${stamp}`;
      setMessages((current) => [
        ...current,
        { id: userId, type: "human", text: question, sources: [] },
        { id: answerId, type: "ai", text: "", sources: [] },
      ]);
      setInput("");
      setError("");
      setLastQuestion(question);
      setThinking(true);
      const controller = new AbortController();
      streamRef.current = controller;

      const patchAnswer = (patch) =>
        setMessages((current) => current.map((message) => (message.id === answerId ? { ...message, ...patch(message) } : message)));

      try {
        const response = await apiFetch(`/chats/${chatId}/messages/stream`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question }),
          signal: controller.signal,
        });
        if (!response.ok) {
          const body = await response.json().catch(() => ({}));
          throw new Error(errorMessage(body, "The AI request failed."));
        }
        if (!response.body) throw new Error("Streaming isn't supported in this browser.");
        for await (const event of readEvents(response)) {
          if (event.type === "sources") patchAnswer(() => ({ sources: event.sources || [] }));
          else if (event.type === "token") patchAnswer((message) => ({ text: message.text + event.token }));
          else if (event.type === "done") patchAnswer(() => ({ meta: { latencyMs: event.latencyMs, model: event.model } }));
          else if (event.type === "error") throw new Error(event.message || "Streaming failed.");
        }
        setLastQuestion("");
        onAnswered?.();
      } catch (requestError) {
        // Drop the unsaved pair so the screen matches what the server stored.
        setMessages((current) => current.filter((message) => message.id !== userId && message.id !== answerId));
        if (requestError.name === "AbortError") {
          setLastQuestion("");
          setError("Generation stopped.");
        } else {
          setError(requestError.message);
        }
      } finally {
        if (streamRef.current === controller) streamRef.current = null;
        setThinking(false);
      }
    },
    [aiReady, chatId, onAnswered, thinking],
  );

  const onKeyDown = (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send(input);
    }
  };

  const composerDisabled = !chatId || thinking || !aiReady;
  const placeholder = !chatId
    ? "Add a PDF to start asking questions"
    : aiOff
      ? "AI answers are off — see the notice above"
      : aiReady
        ? "Ask about your documents…"
        : "Connecting to the server…";

  return (
    <div className="flex h-full min-h-0 flex-col bg-[#0a0d12]">
      <header className="flex items-center justify-between gap-3 border-b border-white/[0.07] px-3 py-3 sm:px-5">
        <div className="flex min-w-0 items-center gap-2">
          <button type="button" onClick={onOpenLibrary} className="shrink-0 rounded-lg border border-white/10 px-3 py-1.5 text-xs text-gray-300 hover:bg-white/[0.05] lg:hidden" aria-label="Open workspaces">
            Menu
          </button>
          <div className="min-w-0">
            <h1 className="truncate text-sm font-semibold text-gray-100">{chatId ? title || "Workspace" : "New workspace"}</h1>
            <p className="truncate text-xs text-gray-500">
              {chatId && documentCount ? `${documentCount} ${documentCount === 1 ? "document" : "documents"}` : "Upload PDFs to begin"}
            </p>
          </div>
        </div>
        <button type="button" onClick={onOpenSources} className="shrink-0 rounded-lg border border-white/10 px-3 py-1.5 text-xs text-gray-300 hover:bg-white/[0.05] xl:hidden" aria-label="Open sources">
          Sources
        </button>
      </header>

      <div role="log" aria-live="polite" aria-label="Conversation" className="min-h-0 flex-1 overflow-y-auto px-3 py-5 sm:px-5">
        {!chatId && <EmptyWorkspace onFiles={onFiles} busy={upload.busy} />}

        {chatId && loadingMessages && <p className="text-center text-sm text-gray-500">Loading conversation…</p>}

        {chatId && !loadingMessages && messages.length === 0 && (
          <div className="mx-auto mt-[8vh] max-w-xl text-center">
            <h2 className="text-xl font-semibold tracking-tight text-gray-100">Ask anything about your documents</h2>
            <p className="mt-2 text-sm text-gray-500">Answers cite the exact pages they came from.</p>
            <div className="mt-6 grid gap-2 sm:grid-cols-2">
              {STARTERS.map((starter) => (
                <button
                  key={starter}
                  type="button"
                  disabled={composerDisabled}
                  onClick={() => send(starter)}
                  className="rounded-xl border border-white/10 bg-white/[0.02] px-4 py-3 text-left text-sm text-gray-300 transition hover:border-blue-300/30 hover:bg-white/[0.05] disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {starter}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="mx-auto max-w-3xl space-y-5">
          {messages.map((message, index) => (
            <MessageBubble key={message.id} message={message} streaming={thinking && index === messages.length - 1 && message.type === "ai"} />
          ))}
        </div>
        <div ref={endRef} />
      </div>

      <footer className="border-t border-white/[0.07] px-3 py-3 sm:px-5">
        <div className="mx-auto max-w-3xl space-y-2">
          {aiOff && (
            <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-400/30 bg-amber-950/30 px-3 py-2 text-xs text-amber-100">
              <span>{config.message} You can still upload documents and run retrieval checks.</span>
              <button type="button" onClick={config.recheck} className="shrink-0 font-medium text-amber-300 underline hover:text-amber-200">
                Check again
              </button>
            </div>
          )}
          {config.status === "offline" && (
            <div role="status" className="rounded-lg border border-amber-400/30 bg-amber-950/30 px-3 py-2 text-xs text-amber-100">
              {config.message}
            </div>
          )}
          {error && (
            <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-red-400/30 bg-red-950/40 px-3 py-2 text-sm text-red-100">
              <span className="min-w-0 break-words">{error}</span>
              <span className="flex shrink-0 gap-3 text-xs">
                {lastQuestion && aiReady && (
                  <button type="button" onClick={() => send(lastQuestion)} className="font-medium text-red-200 underline hover:text-white">
                    Retry
                  </button>
                )}
                <button type="button" onClick={() => setError("")} className="text-red-300/70 hover:text-white" aria-label="Dismiss error">
                  ✕
                </button>
              </span>
            </div>
          )}

          <form
            onSubmit={(event) => {
              event.preventDefault();
              send(input);
            }}
            className="flex items-end gap-2 rounded-2xl border border-white/[0.08] bg-[#11151b] p-1.5 focus-within:border-blue-400/50"
          >
            <textarea
              ref={textareaRef}
              rows={1}
              aria-label="Message"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={onKeyDown}
              placeholder={placeholder}
              disabled={composerDisabled && !thinking}
              maxLength={4000}
              className="max-h-40 min-w-0 flex-1 resize-none rounded-xl bg-transparent px-3 py-2.5 text-sm leading-6 text-white outline-none placeholder:text-gray-600 disabled:opacity-50"
            />
            {thinking ? (
              <button type="button" onClick={() => streamRef.current?.abort()} className="rounded-xl border border-red-400/40 bg-red-500/10 px-4 py-2.5 text-sm font-medium text-red-200 hover:bg-red-500/20">
                Stop
              </button>
            ) : (
              <button
                type="submit"
                disabled={composerDisabled || !input.trim()}
                className="rounded-xl bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-500 disabled:cursor-not-allowed disabled:opacity-40"
              >
                Send
              </button>
            )}
          </form>
          <p className="text-center text-[11px] text-gray-600">
            <span className="hidden sm:inline">Enter to send · Shift+Enter for a new line · </span>
            AI answers can be wrong — check the cited pages.
          </p>
        </div>
      </footer>
    </div>
  );
}

function EmptyWorkspace({ onFiles, busy }) {
  return (
    <div className="mx-auto mt-[6vh] max-w-xl text-center">
      <h2 className="text-2xl font-semibold tracking-tight text-gray-100">Start with your documents</h2>
      <p className="mt-2 text-sm leading-6 text-gray-500">
        Upload one or more PDFs. InsightRAG indexes them and answers your questions with page-level citations.
      </p>
      <label
        className={`mt-8 flex flex-col items-center rounded-3xl border-2 border-dashed border-blue-400/40 bg-blue-400/[0.03] px-6 py-12 transition ${
          busy ? "cursor-wait opacity-60" : "cursor-pointer hover:border-blue-300/70 hover:bg-blue-400/[0.06] focus-within:border-blue-300/70"
        }`}
      >
        <input
          type="file"
          accept="application/pdf,.pdf"
          multiple
          disabled={busy}
          className="sr-only"
          onChange={(event) => {
            onFiles(event.target.files);
            event.target.value = "";
          }}
        />
        <span className="grid h-12 w-12 place-items-center rounded-2xl border border-white/10 bg-white/[0.04] text-xl text-blue-200" aria-hidden="true">
          ↑
        </span>
        <span className="mt-4 text-sm font-semibold text-gray-100">{busy ? "Indexing…" : "Drop PDFs here, or click to browse"}</span>
        <span className="mt-1 text-xs text-gray-500">PDF only · text-based documents work best</span>
      </label>
    </div>
  );
}
