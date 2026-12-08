import { Fragment } from "react";

// "[Source 2]", "[Sources 1, 3]", "[Source 1 and 2]" → clickable chips.
const CITATION = String.raw`\[Sources?\s+\d+(?:\s*(?:,|and|&)\s*(?:Source\s*)?\d+)*\]`;
const CITATION_ONLY = new RegExp(`^${CITATION}$`);
const INLINE = new RegExp(`(\\*\\*[^*]+\\*\\*|\`[^\`]+\`|${CITATION})`);

function inline(text, onCite, keyPrefix) {
  return text.split(INLINE).map((part, index) => {
    const key = `${keyPrefix}-${index}`;
    if (!part) return null;
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={key}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code key={key} className="rounded bg-white/10 px-1 py-0.5 text-[0.85em]">
          {part.slice(1, -1)}
        </code>
      );
    }
    if (CITATION_ONLY.test(part)) {
      return (
        <Fragment key={key}>
          {(part.match(/\d+/g) || []).map((number) => (
            <button
              key={number}
              type="button"
              onClick={() => onCite?.(Number(number))}
              className="mx-0.5 inline-flex h-5 min-w-5 -translate-y-px items-center justify-center rounded-md bg-blue-400/15 px-1.5 text-[11px] font-semibold text-blue-200 transition hover:bg-blue-400/30 focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-300"
              aria-label={`Show evidence for source ${number}`}
            >
              {number}
            </button>
          ))}
        </Fragment>
      );
    }
    return part;
  });
}

/**
 * Renders an assistant answer: paragraphs, bullet and numbered lists, **bold**, `code`,
 * and [Source N] markers as clickable chips. Built from React nodes (never raw HTML),
 * so model output cannot inject markup.
 */
export function renderAnswer(text, onCite) {
  return text
    .split(/\n{2,}/)
    .filter((block) => block.trim())
    .map((block, blockIndex) => {
      const lines = block.split("\n");
      const bullet = lines.every((line) => /^\s*[-*•]\s+/.test(line));
      const numbered = lines.every((line) => /^\s*\d+[.)]\s+/.test(line));
      if (bullet || numbered) {
        const List = numbered ? "ol" : "ul";
        return (
          <List key={blockIndex} className={`${numbered ? "list-decimal" : "list-disc"} space-y-1 pl-5`}>
            {lines.map((line, lineIndex) => (
              <li key={lineIndex}>{inline(line.replace(/^\s*(?:[-*•]|\d+[.)])\s+/, ""), onCite, `${blockIndex}-${lineIndex}`)}</li>
            ))}
          </List>
        );
      }
      return (
        <p key={blockIndex}>
          {lines.map((line, lineIndex) => (
            <Fragment key={lineIndex}>
              {lineIndex > 0 && <br />}
              {inline(line, onCite, `${blockIndex}-${lineIndex}`)}
            </Fragment>
          ))}
        </p>
      );
    });
}
