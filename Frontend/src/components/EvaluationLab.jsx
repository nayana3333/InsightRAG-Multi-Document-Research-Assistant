import { useEffect, useState } from "react";
import { apiFetch } from "../auth-client";
import { readJson } from "../api";

const MAX_CASES = 10;
let nextId = 1;
const blankCase = () => ({ id: nextId++, question: "", pages: "" });

function parsePages(text) {
  return [...new Set(text.split(/[\s,]+/).map(Number).filter((page) => Number.isInteger(page) && page > 0))].sort((a, b) => a - b);
}

const percent = (value) => `${Math.round((value || 0) * 100)}%`;

function Metric({ label, value, tone = "text-blue-300" }) {
  return (
    <div className="rounded-lg border border-white/[0.06] bg-white/[0.03] p-3 text-center">
      <strong className={`block text-lg ${tone}`}>{value}</strong>
      <span className="text-[11px] text-gray-500">{label}</span>
    </div>
  );
}

export default function EvaluationLab({ chatId, documents, aiReady, onClose }) {
  const [cases, setCases] = useState(() => [blankCase()]);
  const [k, setK] = useState(4);
  const [includeGeneration, setIncludeGeneration] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState(null);

  useEffect(() => {
    const onKey = (event) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const update = (id, patch) => setCases((current) => current.map((item) => (item.id === id ? { ...item, ...patch } : item)));
  const valid = cases.filter((item) => item.question.trim() && parsePages(item.pages).length);
  const maxPage = Math.max(0, ...documents.map((doc) => doc.pageCount || 0));

  const run = async (event) => {
    event.preventDefault();
    if (!valid.length || running) return;
    setRunning(true);
    setError("");
    try {
      const response = await apiFetch(`/chats/${chatId}/evaluations`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          cases: valid.map((item) => ({ question: item.question.trim(), relevantPages: parsePages(item.pages) })),
          k,
          includeGeneration: includeGeneration && aiReady,
        }),
      });
      setResult(await readJson(response, "Evaluation failed."));
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setRunning(false);
    }
  };

  const generationByQuestion = new Map((result?.generation?.cases || []).map((item) => [item.question, item]));

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center sm:items-center" role="dialog" aria-modal="true" aria-label="Retrieval quality lab">
      <button type="button" className="absolute inset-0 bg-black/75" aria-label="Close evaluation lab" onClick={onClose} />
      <div className="relative flex max-h-[92dvh] w-full max-w-3xl flex-col overflow-hidden rounded-t-2xl border border-white/10 bg-[#0d1117] shadow-2xl sm:rounded-2xl">
        <header className="flex items-start justify-between gap-4 border-b border-white/[0.07] p-5">
          <div>
            <h2 className="text-lg font-semibold tracking-tight text-white">Retrieval quality lab</h2>
            <p className="mt-1 text-xs leading-5 text-gray-500">
              For each question, say which page(s) hold the answer. The lab checks whether retrieval surfaces them in the top {k}.
              {maxPage > 0 && ` Pages run 1–${maxPage}.`}
            </p>
          </div>
          <button type="button" onClick={onClose} className="rounded-lg border border-white/10 px-3 py-1.5 text-xs text-gray-300 hover:bg-white/[0.06]">
            Close
          </button>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          <form onSubmit={run} className="space-y-3">
            {cases.map((item, index) => (
              <div key={item.id} className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-3">
                <div className="mb-2 flex items-center justify-between text-xs text-gray-500">
                  <span>Test {index + 1}</span>
                  {cases.length > 1 && (
                    <button type="button" onClick={() => setCases((current) => current.filter((c) => c.id !== item.id))} className="text-gray-500 hover:text-red-300" aria-label={`Remove test ${index + 1}`}>
                      Remove
                    </button>
                  )}
                </div>
                <textarea
                  value={item.question}
                  onChange={(event) => update(item.id, { question: event.target.value })}
                  aria-label={`Question ${index + 1}`}
                  placeholder="A question the documents can answer"
                  rows={2}
                  maxLength={1000}
                  autoFocus={index === 0}
                  className="w-full resize-none rounded-lg border border-white/10 bg-black/20 p-2.5 text-sm outline-none placeholder:text-gray-600 focus:border-blue-400/60"
                />
                <input
                  value={item.pages}
                  onChange={(event) => update(item.id, { pages: event.target.value })}
                  aria-label={`Relevant pages for question ${index + 1}`}
                  placeholder="Pages that contain the answer, e.g. 2, 4"
                  inputMode="numeric"
                  className="mt-2 w-full rounded-lg border border-white/10 bg-black/20 p-2.5 text-sm outline-none placeholder:text-gray-600 focus:border-blue-400/60"
                />
              </div>
            ))}

            <div className="flex flex-wrap items-center justify-between gap-3">
              <button
                type="button"
                onClick={() => setCases((current) => [...current, blankCase()])}
                disabled={cases.length >= MAX_CASES}
                className="rounded-lg border border-white/10 px-3 py-1.5 text-xs text-gray-300 hover:bg-white/[0.05] disabled:opacity-40"
              >
                + Add test
              </button>
              <label className="flex items-center gap-2 text-xs text-gray-400">
                Top
                <select value={k} onChange={(event) => setK(Number(event.target.value))} className="rounded-md border border-white/10 bg-[#11151b] px-2 py-1 text-xs">
                  {[1, 2, 3, 4, 5, 6, 8, 10].map((value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ))}
                </select>
                results
              </label>
            </div>

            <label className={`flex items-start gap-2 text-xs ${aiReady ? "text-gray-400" : "text-gray-600"}`}>
              <input type="checkbox" checked={includeGeneration && aiReady} onChange={(event) => setIncludeGeneration(event.target.checked)} disabled={!aiReady} className="mt-0.5" />
              <span>
                Also score the generated answers for faithfulness and relevancy (an AI judge — uses API credits)
                {!aiReady && " · unavailable until the AI provider is configured"}
              </span>
            </label>

            {error && (
              <p role="alert" className="rounded-lg border border-red-400/30 bg-red-950/40 p-3 text-sm text-red-100">
                {error}
              </p>
            )}

            <button
              disabled={!valid.length || running}
              className="w-full rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-blue-500 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {running ? "Running…" : valid.length > 1 ? `Run ${valid.length} tests` : "Run test"}
            </button>
          </form>

          {result && (
            <section className="mt-6 border-t border-white/[0.07] pt-5" aria-label="Evaluation results">
              <div className={`grid gap-2 ${result.generation ? "grid-cols-2 sm:grid-cols-5" : "grid-cols-3"}`}>
                <Metric label={`Hit rate @${result.k}`} value={percent(result.retrievalHitRate)} />
                <Metric label="MRR" value={result.meanReciprocalRank.toFixed(2)} />
                <Metric label="Top match" value={percent(result.averageTopRelevance)} tone="text-violet-300" />
                {result.generation && <Metric label="Faithfulness" value={percent(result.generation.averageFaithfulness)} tone="text-emerald-300" />}
                {result.generation && <Metric label="Answer relevancy" value={percent(result.generation.averageAnswerRelevancy)} tone="text-emerald-300" />}
              </div>

              <ul className="mt-4 space-y-2">
                {result.cases.map((item, index) => {
                  const generated = generationByQuestion.get(item.question);
                  return (
                    <li key={`${index}-${item.question}`} className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-3 text-sm">
                      <div className="flex items-start justify-between gap-3">
                        <p className="min-w-0 break-words text-gray-200">{item.question}</p>
                        <span className={`shrink-0 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${item.hit ? "bg-emerald-400/15 text-emerald-300" : "bg-red-400/15 text-red-300"}`}>
                          {item.hit ? `Hit · RR ${item.reciprocalRank.toFixed(2)}` : "Miss"}
                        </span>
                      </div>
                      <p className="mt-2 text-xs text-gray-500">
                        Expected page{item.relevantPages.length > 1 ? "s" : ""} {item.relevantPages.join(", ")} · retrieved{" "}
                        {item.retrievedPages.map((page, rank) => `${item.retrievedFiles?.[rank] ? `${item.retrievedFiles[rank]} ` : ""}p.${page}`).join(", ") || "nothing"}
                      </p>
                      {generated && (
                        <details className="mt-2 text-xs text-gray-400">
                          <summary className="cursor-pointer text-emerald-300/80">
                            Faithfulness {percent(generated.faithfulness)} · relevancy {percent(generated.answerRelevancy)}
                          </summary>
                          <p className="mt-2 leading-5">{generated.reasoning}</p>
                        </details>
                      )}
                    </li>
                  );
                })}
              </ul>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
