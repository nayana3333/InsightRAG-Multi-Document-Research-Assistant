import { apiFetch } from "../auth-client";
import { readJson } from "../api";

const MAX_MB = Number(import.meta.env.VITE_MAX_UPLOAD_MB || 15);

/** Returns an error message for a file the server would certainly reject, or null. */
export function checkPdf(file) {
  if (!file.name.toLowerCase().endsWith(".pdf")) return `${file.name} is not a PDF.`;
  if (file.size > MAX_MB * 1024 * 1024) return `${file.name} is larger than ${MAX_MB} MB.`;
  return null;
}

/**
 * Uploads PDFs one by one. The first becomes a new workspace when `chatId` is null;
 * the rest are added to that workspace. Stops at the first failure.
 * Returns `{ chatId, uploaded, error }` so callers can keep partial progress.
 */
export async function uploadPdfs(files, chatId, onProgress = () => {}) {
  let targetChatId = chatId;
  let uploaded = 0;
  for (const [index, file] of files.entries()) {
    const problem = checkPdf(file);
    if (problem) return { chatId: targetChatId, uploaded, error: problem };
    onProgress(`Indexing ${index + 1} of ${files.length}: ${file.name}`);
    const body = new FormData();
    body.append("file", file);
    try {
      const response = await apiFetch(targetChatId ? `/chats/${targetChatId}/documents` : "/chats", {
        method: "POST",
        body,
      });
      const result = await readJson(response, "Upload failed.");
      targetChatId = result.chatId;
      uploaded += 1;
    } catch (error) {
      return { chatId: targetChatId, uploaded, error: `${file.name}: ${error.message}` };
    }
  }
  return { chatId: targetChatId, uploaded, error: null };
}
