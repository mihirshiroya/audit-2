import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { toast } from 'react-toastify';
import {
  detectionApi, type FindingDecisionInput, type FindingDetail, type ReviewOutcome,
} from '../../api/detection';
import { apiErrorMessage } from '../../api/errors';
import { queryKeys } from '../../api/queryKeys';
import { Button } from '../primitives/button';
import { FINDING_STATUS_LABELS, REVIEW_OUTCOMES } from './labels';

const textareaClass =
  'w-full rounded-md border border-input bg-background px-3 py-2 text-sm leading-relaxed text-foreground placeholder:text-muted-foreground';

function useDecision(finding: FindingDetail, onDone: () => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: FindingDecisionInput) => detectionApi.decideFinding(finding.id, input),
    onSuccess: async ({ message, finding: saved }) => {
      queryClient.setQueryData(queryKeys.findings.detail(saved.id), saved);
      toast.success(message);
      onDone();
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.findings.all, refetchType: 'none' }),
        queryClient.invalidateQueries({ queryKey: queryKeys.dashboard }),
      ]);
    },
    onError: error => toast.error(apiErrorMessage(error, 'The decision could not be recorded.')),
  });
}

function SubmitForm({ finding }: { finding: FindingDetail }) {
  const [outcome, setOutcome] = useState<ReviewOutcome | ''>('');
  const [comment, setComment] = useState('');
  const decision = useDecision(finding, () => setComment(''));
  const ready = outcome !== '' && comment.trim().length > 0;

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={event => {
        event.preventDefault();
        if (ready) decision.mutate({ action: 'submit', outcome, comment: comment.trim() });
      }}
    >
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-xs font-medium text-muted-foreground">Proposed conclusion</legend>
        {REVIEW_OUTCOMES.map(option => (
          <label
            key={option.value}
            className={`flex cursor-pointer flex-col gap-0.5 rounded-md border px-3 py-2 transition-colors has-focus-visible:ring-2 has-focus-visible:ring-ring ${outcome === option.value ? 'border-primary bg-primary/10' : 'border-border hover:bg-muted'}`}
          >
            <span className="flex items-center gap-2 text-sm font-medium">
              <input
                type="radio"
                name="outcome"
                value={option.value}
                checked={outcome === option.value}
                onChange={() => setOutcome(option.value)}
                className="accent-primary"
              />
              {option.label}
            </span>
            <span className="pl-5 text-xs text-muted-foreground">{option.hint}</span>
          </label>
        ))}
      </fieldset>
      <label className="flex flex-col gap-1.5 text-xs font-medium text-muted-foreground">
        <span>Basis for the conclusion</span>
        <textarea
          value={comment}
          maxLength={4000}
          rows={3}
          onChange={event => setComment(event.target.value)}
          placeholder="The evidence and clause the approver should rely on"
          className={textareaClass}
        />
      </label>
      <Button type="submit" size="sm" className="self-end" disabled={!ready || decision.isPending}>
        {decision.isPending ? 'Submitting' : 'Submit for approval'}
      </Button>
    </form>
  );
}

function ApproveForm({ finding }: { finding: FindingDetail }) {
  const [comment, setComment] = useState('');
  const decision = useDecision(finding, () => setComment(''));
  const proposed = [...finding.decisions].reverse().find(item => item.action === 'submitted');
  const pendingAction = decision.isPending ? decision.variables?.action : undefined;

  return (
    <form className="flex flex-col gap-3" onSubmit={event => event.preventDefault()}>
      {proposed && (
        <div className="rounded-md border border-border bg-muted px-3 py-2 text-sm leading-relaxed">
          <p className="text-xs text-muted-foreground">
            {proposed.actor.name} proposes
          </p>
          <p className="font-medium">{proposed.outcome ? FINDING_STATUS_LABELS[proposed.outcome] : '—'}</p>
          {proposed.comment && <p className="mt-1 text-pretty text-muted-foreground">{proposed.comment}</p>}
        </div>
      )}
      <label className="flex flex-col gap-1.5 text-xs font-medium text-muted-foreground">
        <span>Decision comment</span>
        <textarea
          value={comment}
          maxLength={4000}
          rows={3}
          onChange={event => setComment(event.target.value)}
          placeholder="Required when returning: what the Auditor should rework"
          className={textareaClass}
        />
      </label>
      <div className="flex flex-wrap justify-end gap-2">
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={decision.isPending || comment.trim().length === 0}
          onClick={() => decision.mutate({ action: 'return', comment: comment.trim() })}
        >
          {pendingAction === 'return' ? 'Returning' : 'Return to Auditor'}
        </Button>
        <Button
          type="button"
          size="sm"
          disabled={decision.isPending}
          onClick={() => decision.mutate({ action: 'approve', comment: comment.trim() })}
        >
          {pendingAction === 'approve' ? 'Approving' : 'Approve'}
        </Button>
      </div>
    </form>
  );
}

function waitingMessage(finding: FindingDetail) {
  if (finding.status === 'submitted') return 'Waiting for a Risk Manager other than the submitter to approve or return it.';
  if (['confirmed_exception', 'false_positive', 'escalated', 'closed'].includes(finding.status)) {
    return 'This finding has been decided. The decision is recorded in the history below.';
  }
  return 'An Auditor submits a conclusion, then a Risk Manager approves or returns it.';
}

export function DecisionPanel({ finding }: { finding: FindingDetail }) {
  const canSubmit = finding.availableActions.includes('submit');
  const canApprove = finding.availableActions.includes('approve');

  return (
    <section aria-labelledby="decision-title" className="flex flex-col gap-4 rounded-lg border border-border bg-card p-5">
      <h2 id="decision-title" className="text-base font-semibold">Approval</h2>
      {canSubmit ? (
        <SubmitForm finding={finding} />
      ) : canApprove ? (
        <ApproveForm finding={finding} />
      ) : (
        <p className="text-sm leading-relaxed text-muted-foreground">{waitingMessage(finding)}</p>
      )}
    </section>
  );
}
