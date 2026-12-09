import type { AIStatus, Verdict } from '../../api/policies';

export type QuoteParts = { before: string; match: string; after: string } | null;

const straighten = (text: string) => text.replace(/[\u2018\u2019]/g, "'").replace(/[\u201C\u201D]/g, '"');
const escape = (word: string) => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** Locate a quotation inside clause text, tolerating whitespace and curly-quote differences (as the server does). */
export function splitOnQuote(text: string, quote: string | null | undefined): QuoteParts {
  const words = straighten(quote ?? '').trim().replace(/^["']+|["']+$/g, '').split(/\s+/).filter(Boolean);
  if (!words.length) return null;
  const pattern = new RegExp(words.map(escape).join('\\s+'), 'i');
  const found = pattern.exec(straighten(text));
  if (!found) return null;
  return {
    before: text.slice(0, found.index),
    match: text.slice(found.index, found.index + found[0].length),
    after: text.slice(found.index + found[0].length),
  };
}

export const VERDICT_LABELS: Record<Verdict, string> = {
  violated: 'Violated',
  not_violated: 'Not violated',
  insufficient_evidence: 'Insufficient evidence',
};

export const VERDICT_TONE: Record<Verdict, 'danger' | 'success' | 'warning'> = {
  violated: 'danger',
  not_violated: 'success',
  insufficient_evidence: 'warning',
};

export const AI_STATUS_LABELS: Record<AIStatus, string> = {
  ok: 'AI available',
  disabled: 'AI disabled',
  unavailable: 'AI unavailable',
  quota_exceeded: 'AI quota reached',
};

export function effectiveRange(from: string, to: string | null, format: (value: string) => string) {
  return `${format(from)} – ${to ? format(to) : 'present'}`;
}
