import { useEffect, useRef, useState } from "react";
import { renderAnswer } from "../lib/richText.jsx";

const SIGNAL_LABELS = { dense: "semantic", lexical: "keyword", rerank: "reranked" };

function SourceCard({ source, highlighted, cardRef }) {
  const signals = Object.keys(source.retrievalSignals || {}).filter((name) => SIGNAL_LABELS[name]);
  return (
    <div
      ref={cardRef}
      className={`rounded-lg border bg-black/25 p-3 transition ${
        highlighted ? "border-blue-300/70 shadow-[0_0_0_3px_rgba(96,165,250,0.15)]" : "border-white/[0.06]"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-blue-200">
        <span className="min-w-0 break-words font-medium">
          Source {source.id} · {source.fileName || "Document"} · p. {source.page}
        </span>
        <span className="shrink-0 font-mono text-[11px] text-blue-300/80">{Math.round((source.relevance || 0) * 100)}% match</span>
      </div>
      <p className="mt-2 line-clamp-4 leading-5 text-gray-400">{source.snippet}</p>
      {signals.length > 0 && (
        <p className="mt-2 flex flex-wrap gap-1.5">
          {signals.map((name) => (
            <span key={name} className="rounded bg-white/[0.05] px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-gray-500">
              {SIGNAL_LABELS[name]}
            </span>
          ))}
        </p>
      )}
    </div>
  );
}

export default function MessageBubble({ message, streaming }) {
  const isUser = message.type === "human";
  const [open, setOpen] = useState(false);
  const [highlight, setHighlight] = useState(null);
  const [copied, setCopied] = useState(false);
  const cardRefs = useRef({});
  const timers = useRef([]);

  useEffect(() => {
    const pending = timers.current;
    return () => pending.forEach(clearTimeout);
  }, []);

  const later = (callback, ms) => timers.current.push(setTimeout(callback, ms));

  const showSource = (id) => {
    setOpen(true);
    setHighlight(id);
    later(() => cardRefs.current[id]?.scrollIntoView({ block: "nearest", behavior: "smooth" }), 50);
    later(() => setHighlight(null), 2200);
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(message.text);
      setCopied(true);
      later(() => setCopied(false), 1600);
    } catch {
      /* clipboard unavailable (insecure context); nothing useful to do */
    }
  };

  if (isUser) {
    return (
      <div className="flex justify-end">
        <div className="max-w-[92%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-blue-600 px-4 py-3 text-sm leading-6 text-white shadow-md sm:max-w-[80%]">
          {message.text}
        </div>
      </div>
    );
  }

  const sources = message.sources || [];
  const waiting = streaming && !message.text;

  return (
    <div className="flex justify-start">
      <div className="w-full max-w-[96%] space-y-2 sm:max-w-[85%]">
        <div className="space-y-3 break-words rounded-2xl rounded-bl-md border border-white/[0.07] bg-[#10141b] px-4 py-3 text-sm leading-6 text-gray-200 shadow-md">
          {waiting ? (
            <span className="inline-flex items-center gap-2 text-gray-500" role="status">
              <span className="flex gap-1" aria-hidden="true">
                {[0, 150, 300].map((delay) => (
                  <span key={delay} className="h-1.5 w-1.5 animate-bounce rounded-full bg-blue-300/70" style={{ animationDelay: `${delay}ms` }} />
                ))}
              </span>
              Searching your documents…
            </span>
          ) : (
            renderAnswer(message.text, showSource)
          )}
          {streaming && message.text && <span className="ml-0.5 inline-block h-4 w-0.5 animate-pulse bg-blue-300 align-middle" aria-hidden="true" />}
        </div>

        {!streaming && message.text && (
          <div className="flex items-center gap-3 px-1 text-[11px] text-gray-600">
            <button type="button" onClick={copy} className="rounded px-1 py-0.5 text-gray-500 transition hover:text-gray-200 focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-400">
              {copied ? "Copied ✓" : "Copy"}
            </button>
            {message.meta && (
              <span>
                {message.meta.model} · {(message.meta.latencyMs / 1000).toFixed(1)}s
              </span>
            )}
          </div>
        )}

        {sources.length > 0 && (
          <details open={open} onToggle={(event) => setOpen(event.currentTarget.open)} className="rounded-xl border border-white/[0.07] bg-black/20 p-3 text-xs">
            <summary className="cursor-pointer select-none font-medium text-blue-300">
              Evidence trail · {sources.length} source{sources.length > 1 ? "s" : ""}
            </summary>
            <div className="mt-3 space-y-2">
              {sources.map((source) => (
                <SourceCard
                  key={source.id}
                  source={source}
                  highlighted={highlight === source.id}
                  cardRef={(node) => {
                    cardRefs.current[source.id] = node;
                  }}
                />
              ))}
            </div>
          </details>
        )}
      </div>
    </div>
  );
}
