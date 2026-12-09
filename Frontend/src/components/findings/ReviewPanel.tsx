import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { toast } from 'react-toastify';
import { detectionApi, type FindingDetail } from '../../api/detection';
import { apiErrorMessage } from '../../api/errors';
import { queryKeys } from '../../api/queryKeys';
import { formatDateTime } from '../../lib/format';
import { Button } from '../primitives/button';
import { FINDING_STATUS_LABELS, FINDING_STATUS_TONE } from './labels';
import { StatusBadge } from '../workspace/StatusBadge';

const EDITABLE = ['open', 'under_review'] as const;
type EditableStatus = (typeof EDITABLE)[number];

export function ReviewPanel({ finding }: { finding: FindingDetail }) {
  const queryClient = useQueryClient();
  const editable = (EDITABLE as readonly string[]).includes(finding.status);
  const [status, setStatus] = useState<EditableStatus>(editable ? (finding.status as EditableStatus) : 'open');
  const [note, setNote] = useState(finding.reviewNote);

  const save = useMutation({
    mutationFn: () => detectionApi.reviewFinding(finding.id, {
      ...(editable && status !== finding.status ? { status } : {}),
      reviewNote: note.trim(),
    }),
    onSuccess: async saved => {
      queryClient.setQueryData(queryKeys.findings.detail(saved.id), saved);
      toast.success('Review saved');
      await queryClient.invalidateQueries({ queryKey: queryKeys.findings.all, refetchType: 'none' });
    },
    onError: error => toast.error(apiErrorMessage(error, 'The review could not be saved.')),
  });

  const dirty = note.trim() !== finding.reviewNote || (editable && status !== finding.status);

  return (
    <section aria-labelledby="review-title" className="flex flex-col gap-4 rounded-lg border border-border bg-card p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="review-title" className="text-base font-semibold">Review</h2>
        <StatusBadge tone={FINDING_STATUS_TONE[finding.status]}>{FINDING_STATUS_LABELS[finding.status]}</StatusBadge>
      </div>
      <form
        className="flex flex-col gap-3"
        onSubmit={event => { event.preventDefault(); if (dirty) save.mutate(); }}
      >
        {editable && (
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-1 text-xs font-medium text-muted-foreground">Progress</legend>
            <div className="flex gap-2">
              {EDITABLE.map(value => (
                <label
                  key={value}
                  className={`flex flex-1 cursor-pointer items-center justify-center rounded-md border px-3 py-2 text-sm font-medium transition-colors has-focus-visible:ring-2 has-focus-visible:ring-ring ${status === value ? 'border-primary bg-primary/10 text-primary' : 'border-border text-muted-foreground hover:bg-muted'}`}
                >
                  <input type="radio" name="status" value={value} checked={status === value} onChange={() => setStatus(value)} className="sr-only" />
                  {FINDING_STATUS_LABELS[value]}
                </label>
              ))}
            </div>
          </fieldset>
        )}
        <label className="flex flex-col gap-1.5 text-xs font-medium text-muted-foreground">
          <span>Working note</span>
          <textarea
            value={note}
            maxLength={4000}
            rows={4}
            onChange={event => setNote(event.target.value)}
            placeholder="What you checked and what is still outstanding"
            className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm leading-relaxed text-foreground placeholder:text-muted-foreground"
          />
        </label>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-muted-foreground">
            {finding.reviewedBy
              ? `Last updated by ${finding.reviewedBy.name}, ${formatDateTime(finding.reviewedAt)}`
              : 'Not reviewed yet'}
          </p>
          <Button type="submit" size="sm" disabled={!dirty || save.isPending}>
            {save.isPending ? 'Saving' : 'Save review'}
          </Button>
        </div>
      </form>
      <p className="border-t border-border pt-3 text-xs leading-relaxed text-muted-foreground">
        Approving or rejecting an exception is a Risk Manager decision and arrives with the review workflow.
      </p>
    </section>
  );
}
