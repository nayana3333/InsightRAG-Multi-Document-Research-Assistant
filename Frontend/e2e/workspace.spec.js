import { expect, test } from "@playwright/test";

const USER = { id: "usr_e2e", name: "AI Engineer", email: "engineer@example.com", created_at: "2026-01-01T00:00:00Z" };
const pdf = (name, body = "x") => ({ name, mimeType: "application/pdf", buffer: Buffer.from(`%PDF-1.4 ${body}`) });

/** A small stateful stand-in for the FastAPI backend (everything under /api). */
async function mockApi(page, { aiConfigured = true } = {}) {
  const state = { documents: [], conversations: [], messages: [] };
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace(/^\/api/, "");
    const method = request.method();
    const json = (body, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

    if (path === "/auth/register" && method === "POST") return json({ accessToken: "test-token", tokenType: "bearer", expiresAt: 9999999999, user: USER }, 201);
    if (path === "/auth/me") return json({ user: USER });
    if (path === "/configuration") {
      return json(
        aiConfigured
          ? { provider: "OpenRouter", model: "test/model", aiConfigured: true, configurationError: null }
          : { provider: "OpenRouter", model: "test/model", aiConfigured: false, configurationError: "OPENROUTER_API_KEY is not set on the server." },
      );
    }
    if (path === "/chats" && method === "GET") return json({ conversations: state.conversations });
    if (path === "/chats" && method === "POST") {
      state.documents = [{ id: "doc_1", fileName: "research-one.pdf", createdAt: "", status: "ready", pageCount: 4, byteSize: 1048576 }];
      state.conversations = [{ id: "chat_1", fileName: "research-one.pdf", timestamp: "", updatedAt: new Date().toISOString(), lastMessage: "", messageCount: 0, documentCount: 1 }];
      return json({ message: "ok", chatId: "chat_1", documentId: "doc_1", fileName: "research-one.pdf", pageCount: 4, byteSize: 1048576, status: "ready" }, 201);
    }
    if (path === "/chats/chat_1" && method === "DELETE") {
      state.conversations = [];
      return route.fulfill({ status: 204, body: "" });
    }
    if (path === "/chats/chat_1/documents" && method === "GET") return json({ documents: state.documents });
    if (path === "/chats/chat_1/documents" && method === "POST") {
      state.documents.push({ id: "doc_2", fileName: "research-two.pdf", createdAt: "", status: "ready", pageCount: 7, byteSize: 2097152 });
      state.conversations[0].documentCount = 2;
      return json({ message: "ok", chatId: "chat_1", documentId: "doc_2", fileName: "research-two.pdf", pageCount: 7, byteSize: 2097152, status: "ready" }, 201);
    }
    if (path === "/chats/chat_1/documents/doc_2" && method === "DELETE") {
      state.documents = state.documents.filter((item) => item.id !== "doc_2");
      state.conversations[0].documentCount = 1;
      return route.fulfill({ status: 204, body: "" });
    }
    if (path === "/chats/chat_1/messages" && method === "GET") return json({ messages: state.messages });
    if (path === "/chats/chat_1/messages/stream" && method === "POST") {
      const events = [
        { type: "sources", sources: [{ id: 1, fileName: "research-one.pdf", page: 2, relevance: 0.91, retrievalSignals: { dense: 0.8, lexical: 3.1 }, snippet: "Grounded evidence about the topic." }] },
        { type: "token", token: "The evidence " },
        { type: "token", token: "supports the **conclusion** [Source 1]." },
        { type: "done", model: "test/model", latencyMs: 420 },
      ];
      return route.fulfill({ status: 200, contentType: "text/event-stream", body: events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join("") });
    }
    if (path === "/chats/chat_1/evaluations" && method === "POST") {
      return json(
        {
          id: "eval_1", chatId: "chat_1", caseCount: 1, k: 4, retrievalHitRate: 1, meanReciprocalRank: 1, averageTopRelevance: 0.91, generation: null,
          cases: [{ question: "What does the evidence show?", relevantPages: [2], relevantFiles: [], retrievedPages: [2, 1, 3], retrievedFiles: [], hit: true, reciprocalRank: 1, topRelevance: 0.91 }],
        },
        201,
      );
    }
    return json({ detail: `Unhandled ${method} ${path}` }, 500);
  });
  return state;
}

async function register(page) {
  await page.goto("/app");
  await page.getByRole("button", { name: "No workspace yet? Create one" }).click();
  await page.getByLabel("Name").fill(USER.name);
  await page.getByLabel("Email").fill(USER.email);
  await page.getByLabel("Password").fill("StrongPassword1!");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("heading", { name: "Start with your documents" })).toBeVisible();
}

test("registers, uploads PDFs, gets a cited answer, evaluates and manages the workspace", async ({ page }) => {
  await mockApi(page);
  await register(page);

  // Two PDFs in one go: the first creates the workspace, the second joins it.
  await page.locator("main input[type=file]").setInputFiles([pdf("research-one.pdf"), pdf("research-two.pdf")]);
  await expect(page.getByText("2 PDFs indexed and ready.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Ask anything about your documents" })).toBeVisible();
  const sources = page.getByRole("list", { name: "Indexed documents" });
  await expect(sources.getByText("research-two.pdf")).toBeVisible();
  await expect(sources.getByText("7 pages · 2.0 MB")).toBeVisible();

  // Ask, with Enter to send and a streamed, cited answer.
  const composer = page.getByRole("textbox", { name: "Message" });
  await composer.fill("What does the evidence show?");
  await composer.press("Enter");
  await expect(page.getByText("The evidence supports the")).toBeVisible();
  await expect(page.getByText("conclusion", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Show evidence for source 1" }).click();
  await expect(page.getByText("Source 1 · research-one.pdf · p. 2")).toBeVisible();
  await expect(page.getByText("Grounded evidence about the topic.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Copy" })).toBeVisible();

  // Shift+Enter inserts a newline instead of sending.
  await composer.fill("line one");
  await composer.press("Shift+Enter");
  await composer.type("line two");
  await expect(composer).toHaveValue("line one\nline two");
  await composer.fill("");

  // Evaluation lab.
  await page.getByRole("button", { name: "Open evaluation lab" }).click();
  const lab = page.getByRole("dialog", { name: "Retrieval quality lab" });
  await lab.getByLabel("Question 1", { exact: true }).fill("What does the evidence show?");
  await lab.getByLabel("Relevant pages for question 1").fill("2");
  await lab.getByRole("button", { name: "Run test" }).click();
  await expect(lab.getByText("Hit · RR 1.00")).toBeVisible();
  await expect(lab.getByText("Hit rate @4")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(lab).toHaveCount(0);

  // Remove a document (two-step confirm).
  await page.getByRole("button", { name: "Remove research-two.pdf" }).click();
  await page.getByRole("button", { name: "Confirm remove research-two.pdf" }).click();
  await expect(sources.getByText("research-two.pdf")).toHaveCount(0);

  // Mobile layout: both side panels open as dialogs.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Open workspaces" }).click();
  await expect(page.getByRole("dialog", { name: "Workspaces" })).toBeVisible();
  await page.getByRole("button", { name: "Close panel" }).click();
  await page.getByRole("button", { name: "Open sources" }).click();
  await expect(page.getByRole("dialog", { name: "Sources" })).toBeVisible();
  await page.getByRole("button", { name: "Close panel" }).click();

  // Delete the workspace → back to the empty state.
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByRole("button", { name: "Delete research-one.pdf" }).click();
  await page.getByRole("button", { name: "Confirm delete research-one.pdf" }).click();
  await expect(page.getByRole("heading", { name: "Start with your documents" })).toBeVisible();
});

test("uploading still works when the AI key is missing, but asking is paused", async ({ page }) => {
  await mockApi(page, { aiConfigured: false });
  await register(page);

  await page.locator("main input[type=file]").setInputFiles(pdf("research-one.pdf"));
  await expect(page.getByText("1 PDF indexed and ready.")).toBeVisible();
  await expect(page.getByRole("alert").filter({ hasText: "OPENROUTER_API_KEY is not set" })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Message" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Open evaluation lab" })).toBeEnabled();
});

test("rejects non-PDF files before uploading", async ({ page }) => {
  await mockApi(page);
  await register(page);
  await page.locator("main input[type=file]").setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("hello") });
  await expect(page.getByRole("alert").filter({ hasText: "notes.txt is not a PDF." })).toBeVisible();
});

test("old /MainApp links redirect and unknown routes show a 404", async ({ page }) => {
  await mockApi(page);
  await page.goto("/MainApp");
  await expect(page).toHaveURL(/\/app$/);
  await page.goto("/definitely-not-a-page");
  await expect(page.getByRole("heading", { name: "This page doesn't exist" })).toBeVisible();
  await page.getByRole("link", { name: "Back to home" }).click();
  await expect(page.getByRole("heading", { name: /Answers you can/ })).toBeVisible();
});
