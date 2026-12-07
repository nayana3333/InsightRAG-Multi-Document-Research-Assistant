import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import ChatWindow from "../components/ChatWindow";
import SideLeft from "../components/SideLeft";
import SideRight from "../components/SideRight";
import { uploadPdfs } from "../lib/upload";
import useConfiguration from "../lib/useConfiguration";
import useConversations from "../lib/useConversations";

const IDLE_UPLOAD = { busy: false, progress: "", error: "", notice: "" };

function hasFiles(event) {
  return Array.from(event.dataTransfer?.types || []).includes("Files");
}

export default function WorkspacePage() {
  const { chatId = null } = useParams(); // the open workspace lives in the URL, so reload and links work
  const navigate = useNavigate();
  const [version, setVersion] = useState(0);
  const [panel, setPanel] = useState(null); // "library" | "sources" | null
  const [upload, setUpload] = useState(IDLE_UPLOAD);
  const [dragging, setDragging] = useState(false);
  const dragDepth = useRef(0);
  const config = useConfiguration();
  const conversations = useConversations(version);

  const refresh = useCallback(() => setVersion((value) => value + 1), []);
  const activeConversation = conversations.items.find((item) => item.id === chatId) || null;

  const selectChat = useCallback(
    (id, { replace = false } = {}) => {
      navigate(id ? `/app/${id}` : "/app", { replace });
      setPanel(null);
    },
    [navigate],
  );

  const handleFiles = useCallback(
    async (fileList) => {
      const files = Array.from(fileList || []);
      if (!files.length || upload.busy) return;
      setPanel(null);
      setUpload({ ...IDLE_UPLOAD, busy: true, progress: "Uploading…" });
      const result = await uploadPdfs(files, chatId, (progress) => setUpload((current) => ({ ...current, progress })));
      if (result.chatId) {
        if (result.chatId !== chatId) selectChat(result.chatId);
        refresh();
      }
      setUpload({
        ...IDLE_UPLOAD,
        error: result.error || "",
        notice: result.uploaded ? `${result.uploaded} PDF${result.uploaded > 1 ? "s" : ""} indexed and ready.` : "",
      });
    },
    [chatId, refresh, selectChat, upload.busy],
  );

  // Success notices fade on their own; errors stay until dismissed.
  useEffect(() => {
    if (!upload.notice) return undefined;
    const timer = setTimeout(() => setUpload((current) => ({ ...current, notice: "" })), 4000);
    return () => clearTimeout(timer);
  }, [upload.notice]);

  const handleDeleted = useCallback(
    (id) => {
      if (id === chatId) selectChat(null);
      refresh();
    },
    [chatId, refresh, selectChat],
  );

  // Whole-window drag & drop. The depth counter stops the overlay flickering over child elements.
  const dropHandlers = {
    onDragEnter: (event) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      dragDepth.current += 1;
      setDragging(true);
    },
    onDragOver: (event) => {
      if (hasFiles(event)) event.preventDefault();
    },
    onDragLeave: (event) => {
      if (!hasFiles(event)) return;
      dragDepth.current = Math.max(0, dragDepth.current - 1);
      if (dragDepth.current === 0) setDragging(false);
    },
    onDrop: (event) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      dragDepth.current = 0;
      setDragging(false);
      handleFiles(event.dataTransfer.files);
    },
  };

  const library = (
    <SideLeft
      conversations={conversations}
      selectedChatId={chatId}
      onSelect={selectChat}
      onNew={() => selectChat(null)}
      onDeleted={handleDeleted}
    />
  );
  const sources = (
    <SideRight
      chatId={chatId}
      version={version}
      config={config}
      upload={upload}
      onFiles={handleFiles}
      onChanged={refresh}
    />
  );

  return (
    <div className="h-[100dvh] min-h-0 bg-[#080b10] text-white" {...dropHandlers}>
      <div className="grid h-full min-h-0 grid-cols-1 lg:grid-cols-[260px_minmax(0,1fr)] xl:grid-cols-[260px_minmax(0,1fr)_320px]">
        <aside className="hidden min-w-0 border-r border-white/[0.07] bg-[#0b0f15] lg:block">{library}</aside>
        <main className="min-h-0 min-w-0">
          <ChatWindow
            chatId={chatId}
            title={activeConversation?.fileName}
            documentCount={activeConversation?.documentCount}
            config={config}
            upload={upload}
            onFiles={handleFiles}
            onAnswered={refresh}
            onMissing={() => selectChat(null, { replace: true })}
            onOpenLibrary={() => setPanel("library")}
            onOpenSources={() => setPanel("sources")}
          />
        </main>
        <aside className="hidden min-w-0 overflow-y-auto border-l border-white/[0.07] bg-[#0b0f15] xl:block">{sources}</aside>
      </div>

      {panel && (
        <div
          className={`fixed inset-0 z-40 ${panel === "library" ? "lg:hidden" : "xl:hidden"}`}
          role="dialog"
          aria-modal="true"
          aria-label={panel === "library" ? "Workspaces" : "Sources"}
        >
          <button type="button" className="absolute inset-0 bg-black/70" aria-label="Dismiss panel" tabIndex={-1} onClick={() => setPanel(null)} />
          <aside
            className={`absolute inset-y-0 w-[min(90vw,360px)] overflow-y-auto bg-[#0b0f15] shadow-2xl ${
              panel === "library" ? "left-0 border-r" : "right-0 border-l"
            } border-white/10`}
          >
            <button
              type="button"
              onClick={() => setPanel(null)}
              className="absolute right-3 top-3 z-10 rounded-lg border border-white/10 bg-[#11151b] px-3 py-1.5 text-xs text-gray-300 hover:bg-white/[0.06]"
              aria-label="Close panel"
            >
              Close
            </button>
            {panel === "library" ? library : sources}
          </aside>
        </div>
      )}

      {dragging && (
        <div className="pointer-events-none fixed inset-0 z-50 grid place-items-center bg-[#080b10]/85 backdrop-blur-sm" aria-hidden="true">
          <div className="rounded-3xl border-2 border-dashed border-blue-400/70 px-12 py-10 text-center">
            <p className="text-lg font-semibold text-white">Drop PDFs to add them</p>
            <p className="mt-1 text-sm text-gray-400">{chatId ? "They'll join this workspace." : "They'll start a new workspace."}</p>
          </div>
        </div>
      )}

      <Toast upload={upload} onDismiss={() => setUpload(IDLE_UPLOAD)} />
    </div>
  );
}

function Toast({ upload, onDismiss }) {
  if (!upload.busy && !upload.error && !upload.notice) return null;
  const tone = upload.error
    ? "border-red-400/30 bg-red-950/90 text-red-100"
    : upload.busy
      ? "border-white/10 bg-[#11151b]/95 text-gray-200"
      : "border-emerald-400/25 bg-emerald-950/90 text-emerald-100";
  return (
    <div
      role={upload.error ? "alert" : "status"}
      className={`fixed left-1/2 top-16 z-[60] flex max-w-[min(92vw,30rem)] -translate-x-1/2 items-start gap-3 rounded-xl border px-4 py-3 text-sm shadow-2xl backdrop-blur ${tone}`}
    >
      {upload.busy && <span className="mt-1 h-3 w-3 shrink-0 animate-spin rounded-full border-2 border-blue-300 border-t-transparent" aria-hidden="true" />}
      <span className="min-w-0 break-words">{upload.error || upload.notice || upload.progress}</span>
      {!upload.busy && (
        <button type="button" onClick={onDismiss} className="shrink-0 text-xs opacity-70 hover:opacity-100" aria-label="Dismiss message">
          ✕
        </button>
      )}
    </div>
  );
}
