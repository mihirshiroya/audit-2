import { cleanup, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import type { AuditEvent } from '../../api/audits';
import { ChangeDiff } from '../audit-log/ChangeDiff';
import { changedFields } from '../audit-log/changedFields';
import { LifecycleStepper } from './LifecycleStepper';

afterEach(cleanup);

const event = (overrides: Partial<AuditEvent>): AuditEvent => ({
  id: '1',
  actor: { id: 'u1', email: 'auditor@example.test', name: 'Auditor Demo' },
  action: 'engagement.updated',
  entityType: 'audit_engagement',
  entityId: 'e1',
  entityLabel: 'FY26 review',
  before: { name: 'Old' },
  after: { name: 'New' },
  metadata: {},
  createdAt: '2026-12-08T10:00:00Z',
  ...overrides,
});

describe('LifecycleStepper', () => {
  it('marks the current stage and the completed ones', () => {
    render(<LifecycleStepper status="analysis" />);
    const stages = within(screen.getByRole('list', { name: 'Engagement lifecycle' })).getAllByRole('listitem');

    expect(stages).toHaveLength(7);
    expect(stages[2].getAttribute('aria-current')).toBe('step');
    expect(stages[0].textContent).toContain('(completed)');
    expect(stages[3].textContent).toContain('(not started)');
  });
});

describe('ChangeDiff', () => {
  it('shows before and after values for an update', () => {
    render(<ChangeDiff event={event({})} />);
    const table = screen.getByRole('table', { name: 'Changed fields' });
    expect(within(table).getByRole('columnheader', { name: 'Before' })).toBeTruthy();
    expect(table.textContent).toContain('Old');
    expect(table.textContent).toContain('New');
  });

  it('shows only the values for a creation and labels stages', () => {
    render(<ChangeDiff event={event({ before: null, after: { status: 'data_collection' }, metadata: { comment: 'Ready' } })} />);
    expect(screen.queryByRole('columnheader', { name: 'Before' })).toBeNull();
    expect(screen.getByText('Data collection')).toBeTruthy();
    expect(screen.getByText('Ready')).toBeTruthy();
    expect(changedFields(event({ before: null, after: { a: 1, b: 2 } }))).toHaveLength(2);
  });
});
