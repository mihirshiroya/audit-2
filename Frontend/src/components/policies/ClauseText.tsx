import { splitOnQuote } from './quote';

export function ClauseText({ text, quote }: { text: string; quote?: string | null }) {
  const parts = quote ? splitOnQuote(text, quote) : null;
  if (!parts) return <p className="text-sm leading-relaxed text-pretty">{text}</p>;
  return (
    <p className="text-sm leading-relaxed text-pretty">
      {parts.before}
      <mark className="rounded-sm bg-primary/15 px-0.5 text-foreground ring-1 ring-primary/30">
        <span className="sr-only">Quoted: </span>
        {parts.match}
      </mark>
      {parts.after}
    </p>
  );
}
