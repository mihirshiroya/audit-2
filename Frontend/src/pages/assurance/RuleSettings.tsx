import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { DetectionRule } from '../../api/detection';
import { assuranceApi } from '../../api/assurance';
import { Button } from '../../components/primitives/button';
import { EmptyState, ErrorState, PageSkeleton } from '../../components/workspace/Feedback';
import { StatusBadge } from '../../components/workspace/StatusBadge';
import { Field, FormError, Header } from './AssuranceLayout';
import { ModelSettingsPanel } from './ModelSettings';
import { formText, inputClass, readForm } from './form';

const ruleKey = ['settings', 'rules'] as const;

function RuleEditor({ rule }: { rule: DetectionRule }) {
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: (data: object) => assuranceApi.updateRule(rule.code, data),
    onSuccess: updated => {
      client.setQueryData<DetectionRule[]>(ruleKey, rules => rules?.map(item => item.code === updated.code ? updated : item));
    },
  });
  const fields = Object.entries(rule.thresholds);
  return <details className="rounded-lg border border-border bg-card">
    <summary className="cursor-pointer px-5 py-4 text-sm">
      <span className="ml-2 font-medium">{rule.name}</span>
      <span className="ml-2 font-mono text-xs text-muted-foreground">{rule.code} · v{rule.version}</span>
      <span className="float-right"><StatusBadge tone={rule.enabled ? 'success' : 'neutral'}>{rule.enabled ? 'Enabled' : 'Disabled'}</StatusBadge></span>
    </summary>
    <form key={rule.version} className="grid gap-4 border-t border-border p-5" onSubmit={event => {
      const form = readForm(event);
      const thresholds = Object.fromEntries(fields.map(([key, current]) => {
        const value = formText(form, key);
        return [key, Array.isArray(current) ? value.split('\n').map(item => item.trim()).filter(Boolean) : Number(value)];
      }));
      save.mutate({ version: rule.version, enabled: form.get('enabled') === 'on', thresholds });
    }}>
      <p className="text-sm text-muted-foreground">{rule.description}</p>
      <label className="flex items-center gap-2 text-sm font-medium"><input type="checkbox" name="enabled" defaultChecked={rule.enabled} /> Enable rule</label>
      <div className="grid gap-4 sm:grid-cols-2">
        {fields.map(([key, current]) => <Field key={key} name={key.replaceAll('_', ' ')}>
          {Array.isArray(current)
            ? <textarea className={inputClass} name={key} defaultValue={current.join('\n')} rows={3} aria-label={`${key.replaceAll('_', ' ')} (one per line)`} />
            : <input className={inputClass} type="number" name={key} min={0} step="any" required defaultValue={String(current)} />}
        </Field>)}
      </div>
      <FormError error={save.error} />
      {save.isSuccess && <p role="status" className="text-sm text-muted-foreground">Rule settings saved.</p>}
      <Button type="submit" disabled={save.isPending} className="justify-self-start">Save rule settings</Button>
    </form>
  </details>;
}

export default function RuleSettings() {
  const rules = useQuery({ queryKey: ruleKey, queryFn: ({ signal }) => assuranceApi.rules(signal) });
  return <section className="grid gap-5">
    <Header title="Rule settings" description="Threshold and enablement changes create a new rule version for your organization. New runs use the current versions." />
    <ModelSettingsPanel />
    {rules.isPending && <PageSkeleton label="Loading rule settings" />}
    {rules.isError && <ErrorState title="Unable to load rules" onRetry={() => void rules.refetch()} />}
    {rules.data?.length === 0 && <EmptyState title="No detection rules available" />}
    {rules.data?.map(rule => <RuleEditor key={rule.code} rule={rule} />)}
  </section>;
}
