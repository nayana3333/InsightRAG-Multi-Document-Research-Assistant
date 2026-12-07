import { Link } from "react-router-dom";
import BrandMark from "../components/BrandMark";
import useAuth from "../useAuth";

const REPO_URL = "https://github.com/nayana3333/InsightRAG-Multi-Document-Research-Assistant";

const FEATURES = [
  ["Hybrid retrieval", "Semantic vectors and BM25 keyword search run side by side and are fused with reciprocal-rank fusion, so both meaning and exact terms count."],
  ["Page-level citations", "Every answer carries [Source N] markers. Click one to jump to the exact passage, file and page it came from."],
  ["Follow-ups that make sense", "Questions like “and what about its cost?” are rewritten into standalone queries before retrieval, using the conversation so far."],
  ["Streaming answers", "Evidence arrives first, then the answer streams in token by token — with a stop button when you've seen enough."],
  ["Measure, don't guess", "A built-in lab scores retrieval with hit rate and MRR, and can judge answer faithfulness, against questions you define."],
  ["Private by design", "Accounts use signed tokens and hashed passwords. Documents, indexes and chats are isolated per user."],
];

const STEPS = [
  ["Upload", "Drop in one or more PDFs. They're chunked, embedded and indexed in seconds."],
  ["Ask", "Ask in plain language, across all documents in the workspace at once."],
  ["Verify", "Open the evidence trail to check every claim against its source page."],
];

export default function LandingPage() {
  const { user } = useAuth();
  const cta = user ? "Open workspace" : "Get started";

  return (
    <div className="relative min-h-[100dvh] overflow-hidden bg-[#080b10] text-white">
      <div className="auth-orbit auth-orbit-one" />
      <div className="auth-orbit auth-orbit-two" />

      <header className="relative mx-auto flex max-w-6xl items-center justify-between border-b border-white/[0.06] px-5 py-5 sm:px-8">
        <BrandMark compact />
        <nav className="flex items-center gap-2 text-xs sm:gap-5" aria-label="Primary">
          <a href="#features" className="hidden text-gray-400 hover:text-white sm:inline">Features</a>
          <a href="#how" className="hidden text-gray-400 hover:text-white sm:inline">How it works</a>
          <a href={REPO_URL} target="_blank" rel="noreferrer" className="hidden text-gray-400 hover:text-white sm:inline">GitHub</a>
          <Link to="/app" className="rounded-full border border-white/10 px-4 py-2 font-medium text-gray-200 transition hover:border-blue-300/30 hover:text-blue-200">
            {user ? "Open workspace" : "Sign in"}
          </Link>
        </nav>
      </header>

      <main className="relative">
        <section className="mx-auto grid max-w-6xl items-center gap-14 px-5 py-16 sm:px-8 lg:grid-cols-[1.05fr_0.95fr] lg:py-24">
          <div>
            <p className="mb-6 text-xs font-semibold uppercase tracking-[0.25em] text-blue-300/70">Multi-document research assistant</p>
            <h1 className="max-w-3xl text-5xl font-semibold leading-[0.98] tracking-[-0.055em] text-[#f4f7f5] sm:text-6xl lg:text-7xl">
              Answers you can <span className="text-blue-300">trace.</span>
            </h1>
            <p className="mt-8 max-w-xl text-base leading-7 text-gray-400 sm:text-lg">
              Ask questions across a stack of PDFs and follow every claim back to the page it came from — grounded answers, not guesses.
            </p>
            <div className="mt-10 flex flex-wrap items-center gap-4">
              <Link to="/app" className="group inline-flex items-center gap-6 rounded-xl bg-blue-600 px-5 py-3.5 text-sm font-semibold text-white transition hover:bg-blue-500">
                {cta} <span aria-hidden="true" className="transition group-hover:translate-x-1">→</span>
              </Link>
              <span className="text-xs text-gray-600">Your PDFs stay private to your account</span>
            </div>
          </div>

          <div className="relative mx-auto w-full max-w-md" role="img" aria-label="Example answer with its evidence trail">
            <div className="absolute -inset-8 rounded-full bg-blue-300/[0.03] blur-3xl" />
            <div className="relative overflow-hidden rounded-3xl border border-white/[0.08] bg-[#0e1218]/90 p-5 shadow-2xl backdrop-blur-xl">
              <div className="flex items-center justify-between border-b border-white/[0.06] pb-4">
                <span className="text-xs text-gray-500">Evidence trail</span>
                <span className="rounded-full bg-blue-300/10 px-2.5 py-1 font-mono text-[10px] text-blue-300">4 sources ranked</span>
              </div>
              <p className="py-5 text-sm leading-6 text-gray-300">
                Hybrid retrieval improved recall while keeping precision steady.
                <span className="ml-1.5 inline-flex h-5 min-w-5 items-center justify-center rounded-md bg-blue-400/15 px-1.5 text-[11px] font-semibold text-blue-200">2</span>
              </p>
              <div className="space-y-2.5">
                <div className="rounded-xl border border-blue-300/15 bg-blue-300/[0.035] p-3">
                  <div className="flex justify-between text-[11px] text-blue-200"><span>evaluation-report.pdf · p. 14</span><span>94%</span></div>
                  <p className="mt-2 text-xs leading-5 text-gray-500">Hybrid retrieval improved measured recall across exact identifiers and semantic queries…</p>
                </div>
                <div className="rounded-xl border border-white/[0.06] bg-white/[0.02] p-3">
                  <div className="flex justify-between text-[11px] text-gray-400"><span>architecture-notes.pdf · p. 6</span><span>87%</span></div>
                  <p className="mt-2 text-xs leading-5 text-gray-600">Dense candidates are fused with lexical matches before reranking…</p>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section id="how" className="mx-auto max-w-6xl scroll-mt-8 px-5 py-14 sm:px-8">
          <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">How it works</h2>
          <ol className="mt-8 grid gap-4 md:grid-cols-3">
            {STEPS.map(([title, text], index) => (
              <li key={title} className="rounded-2xl border border-white/[0.06] bg-white/[0.02] p-6">
                <span className="font-mono text-xs text-blue-300/70">0{index + 1}</span>
                <h3 className="mt-3 text-lg font-medium text-gray-100">{title}</h3>
                <p className="mt-2 text-sm leading-6 text-gray-500">{text}</p>
              </li>
            ))}
          </ol>
        </section>

        <section id="features" className="mx-auto max-w-6xl scroll-mt-8 px-5 py-14 sm:px-8">
          <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">Built to be checked</h2>
          <p className="mt-3 max-w-2xl text-sm leading-6 text-gray-500">
            A research assistant is only useful if you can trust it. InsightRAG shows its evidence, and gives you tools to measure it.
          </p>
          <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map(([title, text]) => (
              <article key={title} className="rounded-2xl border border-white/[0.06] bg-white/[0.02] p-6 transition hover:border-blue-300/20">
                <h3 className="text-base font-medium text-gray-100">{title}</h3>
                <p className="mt-2 text-sm leading-6 text-gray-500">{text}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-5 py-16 text-center sm:px-8">
          <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">Bring your own documents.</h2>
          <Link to="/app" className="mt-8 inline-flex rounded-xl bg-blue-600 px-6 py-3.5 text-sm font-semibold text-white transition hover:bg-blue-500">
            {cta}
          </Link>
        </section>
      </main>

      <footer className="relative border-t border-white/[0.06]">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-5 py-6 text-xs text-gray-600 sm:px-8">
          <span>InsightRAG · Multi-document research assistant</span>
          <a href={REPO_URL} target="_blank" rel="noreferrer" className="hover:text-gray-300">Source on GitHub</a>
        </div>
      </footer>
    </div>
  );
}
