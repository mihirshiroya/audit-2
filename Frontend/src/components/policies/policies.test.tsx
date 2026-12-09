import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ClauseText } from './ClauseText';
import { splitOnQuote } from './quote';

const CLAUSE = 'Duplicate payments. Each invoice may be paid only once. Before releasing a payment, check the vendor.';

describe('splitOnQuote', () => {
  it('finds an exact quotation', () => {
    expect(splitOnQuote(CLAUSE, 'Each invoice may be paid only once.')).toEqual({
      before: 'Duplicate payments. ',
      match: 'Each invoice may be paid only once.',
      after: ' Before releasing a payment, check the vendor.',
    });
  });

  it('tolerates whitespace, case and surrounding quote marks like the server check', () => {
    expect(splitOnQuote(CLAUSE, '  “each   invoice may be\npaid only once”')?.match).toBe('Each invoice may be paid only once');
  });

  it('returns null for a paraphrase or an empty quote', () => {
    expect(splitOnQuote(CLAUSE, 'Every invoice can only be paid one time.')).toBeNull();
    expect(splitOnQuote(CLAUSE, '')).toBeNull();
    expect(splitOnQuote(CLAUSE, null)).toBeNull();
  });

  it('treats regular-expression characters in the quote literally', () => {
    expect(splitOnQuote('Limit (INR 50,000) applies.', '(INR 50,000)')?.match).toBe('(INR 50,000)');
    expect(splitOnQuote(CLAUSE, 'paid.*vendor')).toBeNull();
  });
});

describe('ClauseText', () => {
  it('marks the verified quotation inside the clause', () => {
    const { container } = render(<ClauseText text={CLAUSE} quote="Each invoice may be paid only once." />);
    expect(container.querySelector('mark')?.textContent).toBe('Quoted: Each invoice may be paid only once.');
    expect(container.textContent).toBe(`Duplicate payments. Quoted: Each invoice may be paid only once. Before releasing a payment, check the vendor.`);
  });

  it('renders plain text when the quote is not in the clause', () => {
    const { container } = render(<ClauseText text={CLAUSE} quote="Not in the clause at all" />);
    expect(container.querySelector('mark')).toBeNull();
    expect(screen.getByText(CLAUSE).tagName).toBe('P');
  });
});
