import type { FormEvent } from 'react';

export const inputClass = 'w-full min-w-0 rounded-md border border-border bg-background px-3 py-2 text-sm text-foreground';
export const evidenceTypes = '.pdf,.png,.jpg,.jpeg,.txt,.csv,.xlsx,.docx';

export function label(value: string) {
  return value.replaceAll('_', ' ').replace(/^./, letter => letter.toUpperCase());
}

export function readForm(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  return new FormData(event.currentTarget);
}

export function formText(form: FormData, key: string) {
  return String(form.get(key) ?? '').trim();
}
