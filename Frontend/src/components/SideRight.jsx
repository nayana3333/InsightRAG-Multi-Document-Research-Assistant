import { useEffect, useRef, useState } from "react";
import { apiFetch } from "../auth-client";
import { errorMessage, readJson } from "../api";
import { formatBytes } from "../lib/format";
import EvaluationLab from "./EvaluationLab";

export default function SideRight({ chatId, version, config, upload, onFiles, onChanged }) {
  const [documents, setDocuments] = useState([]);
  const [error, setError] = useState("");
  const [pendingRemove, setPendingRemove] = useState(null);
  const [removingId, setRemovingId] = useState(null);
  const [labOpen, setLabOpen] = useState(false);
  const confirmTimer = useRef(null);

  useEffect(() => () => clearTimeout(confirmTimer.current), []);

  useEffect(() => {
    if (!chatId) {
      setDocuments([]);
      return undefined;
    }
    const controller = new AbortController();
    apiFetch(`/chats/${chatId}/documents`, { signal: controller.signal })
      .then((response) => readJson(response, "Could not load documents."))
      .then((data) => {
        setDocuments(data.documents || []);
        setError("");
      })
      .catch((requestError) => {
        if (requestError.name !== "AbortError") setError(requestError.message);
      });
    return () => controller.abort();
  }, [chatId, version]);

  const removeDocument = async (document) => {
    if (pendingRemove !== document.id) {
      setPendingRemove(document.id);
      clearTimeout(confirmTimer.current);
      confirmTimer.current = setTimeout(() => setPendingRemove(null), 4000);
      return;
    }
    clearTimeout(confirmTimer.current);
    setError("");
    setRemovingId(document.id);
    try {
      const response = await apiFetch(`/chats/${chatId}/documents/${document.id}`, { method: "DELETE" });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(errorMessage(body, "Could not remove the document."));
      }
      setPendingRemove(null);
      onChanged?.();
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setRemovingId(null);
    }
  };

  const onlyOne = documents.length <= 1;

  return (
    <div className="p-4 pt-14 xl:pt-4">
      <h2 className="text-base font-semibold tracking-tight text-white">Sources</h2>
      <p className="mb-4 mt-0.5 text-xs text-gray-500">{chatId ? "PDFs indexed in this workspace" : "Add PDFs to create a workspace"}</p>

      <label
        className={`flex min-h-28 flex-col items-center justify-center rounded-xl border-2 border-dashed border-blue-400/35 px-4 py-5 text-center text-sm transition ${
          upload.busy ? "cursor-wait opacity-60" : "cursor-pointer hover:border-blue-300/70 hover:bg-blue-400/[0.05] focus-within:border-blue-300/70"
        }`}
      >
        <input
          type="file"
          accept="application/pdf,.pdf"
          multiple
          disabled={upload.busy}
          className="sr-only"
          onChange={(event) => {
            onFiles(event.target.files);
            event.target.value = "";
          }}
        />
        <span className="font-medium text-gray-200">{upload.busy ? upload.progress || "Indexing…" : chatId ? "Add more PDFs" : "Add PDFs"}</span>
        <span className="mt-1 text-xs text-gray-500">{upload.busy ? "This can take a moment" : "Click or drop files anywhere"}</span>
      </label>

      {config.status === "missing" && (
        <div role="status" className="mt-3 rounded-lg border border-amber-400/30 bg-amber-950/30 p-3 text-xs leading-5 text-amber-100">
          <p>{config.message}</p>
          <p className="mt-1 text-amber-200/70">Uploading and retrieval checks still work; only answers are paused.</p>
          <button type="button" onClick={config.recheck} className="mt-2 font-medium text-amber-300 underline hover:text-amber-200">
            Check again
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="mt-3 rounded-lg border border-red-400/30 bg-red-950/40 p-3 text-xs text-red-100">
          {error}
        </p>
      )}

      {documents.length > 0 && (
        <ul className="mt-4 space-y-2" aria-label="Indexed documents">
          {documents.map((file) => {
            const armed = pendingRemove === file.id;
            return (
              <li key={file.id} className="flex items-center justify-between gap-2 rounded-lg border border-white/[0.06] bg-white/[0.025] p-3">
                <div className="min-w-0">
                  <span className="block truncate text-sm text-gray-100" title={file.fileName}>
                    {file.fileName}
                  </span>
                  <span className="text-xs text-gray-500">
                    {file.pageCount} {file.pageCount === 1 ? "page" : "pages"} · {formatBytes(file.byteSize)}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => removeDocument(file)}
                  disabled={removingId === file.id || onlyOne}
                  title={onlyOne ? "A workspace keeps at least one document. Delete the workspace instead." : ""}
                  aria-label={armed ? `Confirm remove ${file.fileName}` : `Remove ${file.fileName}`}
                  className={`shrink-0 rounded-md px-2 py-1 text-xs transition disabled:cursor-not-allowed disabled:opacity-30 ${
                    armed ? "bg-red-600 text-white" : "text-gray-500 hover:bg-red-950 hover:text-red-300"
                  }`}
                >
                  {removingId === file.id ? "Reindexing…" : armed ? "Confirm" : "Remove"}
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {chatId && documents.length === 0 && !error && <p className="mt-4 text-center text-sm text-gray-600">Loading documents…</p>}

      <div className="mt-6 border-t border-white/[0.07] pt-5">
        <h3 className="text-sm font-semibold text-white">Retrieval quality lab</h3>
        <p className="mt-1 text-xs leading-5 text-gray-500">
          Test whether the right pages are found for a set of questions — hit rate, MRR and optional answer scoring.
        </p>
        <button
          type="button"
          onClick={() => setLabOpen(true)}
          disabled={!chatId}
          className="mt-3 w-full rounded-lg border border-blue-400/40 bg-blue-500/10 px-3 py-2 text-sm font-medium text-blue-200 transition hover:bg-blue-500/20 disabled:cursor-not-allowed disabled:opacity-40"
        >
          Open evaluation lab
        </button>
      </div>

      {labOpen && <EvaluationLab chatId={chatId} documents={documents} aiReady={config.status === "ready"} onClose={() => setLabOpen(false)} />}
    </div>
  );
}
