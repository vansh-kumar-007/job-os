import type { ReactNode } from "react";

interface HighlightedTextProps {
  text: string;
  query: string;
}

function escapeRegExp(raw: string): string {
  return raw.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function HighlightedText({ text, query }: HighlightedTextProps): ReactNode {
  const tokens = query
    .trim()
    .split(/\s+/)
    .map((t) => t.trim())
    .filter((t) => t.length >= 2);

  if (tokens.length === 0) return text;

  const pattern = new RegExp(`(${tokens.map(escapeRegExp).join("|")})`, "gi");
  const parts = text.split(pattern);

  return parts.map((part, idx) => {
    const isMatch = tokens.some((tok) => tok.toLowerCase() === part.toLowerCase());
    if (!isMatch) return part;
    return (
      <mark
        key={idx}
        className="rounded bg-[#354C3C]/20 px-0.5 font-semibold text-[var(--text-primary)]"
      >
        {part}
      </mark>
    );
  });
}
