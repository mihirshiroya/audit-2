import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { assuranceApi, type ModelSettings, type RiskModelCard } from '../../api/assurance';
import { Button } from '../../components/primitives/button';
import { ErrorState, PageSkeleton } from '../../components/workspace/Feedback';
import { StatusBadge } from '../../components/workspace/StatusBadge';
import { Field, FormError, Panel } from './AssuranceLayout';
import { inputClass, readForm } from './form';

const modelKey = ['settings', 'model'] as const;
const percent = new Intl.NumberFormat('en-IN', { style: 'percent', maximumFractionDigits: 1 });
const rate = (value: number | null) => value == null ? '—' : percent.format(value);
const MODEL_NAMES = {
  rules: 'Rules only', logistic: 'Logistic baseline', isolationForest: 'Isolation Forest', xgboost: 'XGBoost', blended: 'Blended',
} as const;

function ModelCard({ model }: { model: RiskModelCard }) {
  const blended = model.metrics.models.blended.confusion;
  const test = model.training.splits.test;
  return <div className="grid gap-5">
    <p className="text-sm leading-relaxed text-muted-foreground">
      {model.version}, trained {model.training.trainedOn} on {model.training.generator.rows.toLocaleString('en-IN')} synthetic
      {' '}rows (seed {model.training.generator.seed}), split {model.training.splitMethod}. Metrics are on the held-out test
      {' '}split: {test.transactions.toLocaleString('en-IN')} transactions, {test.anomalies} labelled anomalies.
    </p>
    <div className="overflow-x-auto">
      <table aria-label="Model comparison on the test split" className="w-full min-w-[36rem] text-left text-sm">
        <thead className="bg-muted text-muted-foreground"><tr>
          {['Model', 'Avg. precision', 'ROC AUC', 'Precision', 'Recall', 'False positives'].map((name, index) =>
            <th key={name} scope="col" className={`p-3 ${index ? 'text-right' : ''}`}>{name}</th>)}
        </tr></thead>
        <tbody className="divide-y divide-border">
          {(Object.keys(MODEL_NAMES) as (keyof typeof MODEL_NAMES)[]).map(key => {
            const result = model.metrics.models[key];
            return <tr key={key} className={key === 'blended' ? 'font-medium' : ''}>
              <th scope="row" className="p-3 font-normal">{MODEL_NAMES[key]}</th>
              <td className="p-3 text-right tabular-nums">{rate(result.averagePrecision)}</td>
              <td className="p-3 text-right tabular-nums">{rate(result.rocAuc)}</td>
              <td className="p-3 text-right tabular-nums">{rate(result.precision)}</td>
              <td className="p-3 text-right tabular-nums">{rate(result.recall)}</td>
              <td className="p-3 text-right tabular-nums">{result.confusion.fp}</td>
            </tr>;
          })}
        </tbody>
      </table>
    </div>
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <div className="grid gap-2">
        <h3 className="text-sm font-medium">Blended confusion matrix (score {Math.round(model.threshold)}+)</h3>
        <table aria-label="Blended model confusion matrix" className="w-full text-left text-sm">
          <thead className="text-muted-foreground"><tr>
            <th scope="col" className="py-2">Label</th>
            <th scope="col" className="py-2 text-right">Flagged</th>
            <th scope="col" className="py-2 text-right">Not flagged</th>
          </tr></thead>
          <tbody className="divide-y divide-border">
            <tr><th scope="row" className="py-2 font-medium">Anomaly</th><td className="text-right tabular-nums">{blended.tp}</td><td className="text-right tabular-nums">{blended.fn}</td></tr>
            <tr><th scope="row" className="py-2 font-medium">Normal</th><td className="text-right tabular-nums">{blended.fp}</td><td className="text-right tabular-nums">{blended.tn}</td></tr>
          </tbody>
        </table>
        <p className="text-xs text-muted-foreground">
          The threshold minimises review effort plus missed anomalies (a miss costs 20 reviews) on the validation split.
        </p>
      </div>
      <div className="grid gap-2">
        <h3 className="text-sm font-medium">Blended precision and recall</h3>
        <div className="h-56 min-w-0" role="img" aria-label="Precision versus recall of the blended score on the test split">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={model.metrics.prCurve} margin={{ right: 18, bottom: 12 }}>
              <CartesianGrid vertical={false} stroke="var(--border)" />
              <XAxis type="number" domain={[0, 1]} dataKey="recall" tickFormatter={rate}
                label={{ value: 'Recall', position: 'insideBottomRight', offset: -4 }} />
              <YAxis type="number" domain={[0, 1]} tickFormatter={rate} />
              <Tooltip labelFormatter={value => `Recall ${rate(Number(value))}`} formatter={value => rate(Number(value))} />
              <Line name="Precision" dataKey="precision" stroke="var(--primary)" strokeWidth={2} dot={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
    <ul className="grid gap-1 text-sm text-muted-foreground">
      {model.training.limitations.map(item => <li key={item}>{item}</li>)}
    </ul>
  </div>;
}

function SettingsForm({ settings }: { settings: ModelSettings }) {
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: assuranceApi.updateModelSettings,
    onSuccess: updated => client.setQueryData(modelKey, updated),
  });
  const weights = settings.weights ?? settings.effectiveWeights;
  return <form key={settings.version} className="grid gap-4" onSubmit={event => {
    const form = readForm(event);
    const tuned = form.get('tuned') === 'on';
    save.mutate({
      enabled: form.get('enabled') === 'on',
      useTunedWeights: tuned,
      ...(tuned ? {} : {
        weights: { xgb: Number(form.get('xgb')), isolation: Number(form.get('isolation')), rule: Number(form.get('rule')) },
      }),
      bands: { high: Number(form.get('high')), medium: Number(form.get('medium')) },
    });
  }}>
    <label className="flex items-center gap-2 text-sm font-medium">
      <input type="checkbox" name="enabled" defaultChecked={settings.enabled} /> Score new runs with ML
    </label>
    <label className="flex items-center gap-2 text-sm font-medium">
      <input type="checkbox" name="tuned" defaultChecked={settings.useTunedWeights} /> Use the weights tuned on validation data
    </label>
    <fieldset className="grid gap-4 sm:grid-cols-3">
      <legend className="mb-2 text-sm text-muted-foreground">Custom blend (used when tuned weights are off; must add up to 1)</legend>
      {(['xgb', 'isolation', 'rule'] as const).map(key => <Field key={key} name={{ xgb: 'XGBoost', isolation: 'Isolation Forest', rule: 'Rule score' }[key]}>
        <input className={inputClass} type="number" name={key} min={0} max={1} step={0.05} required defaultValue={weights[key]} />
      </Field>)}
    </fieldset>
    <div className="grid gap-4 sm:grid-cols-2">
      <Field name="High band from"><input className={inputClass} type="number" name="high" min={2} max={100} required defaultValue={settings.bands.high} /></Field>
      <Field name="Medium band from"><input className={inputClass} type="number" name="medium" min={1} max={99} required defaultValue={settings.bands.medium} /></Field>
    </div>
    <FormError error={save.error} />
    {save.isSuccess && <p role="status" className="text-sm text-muted-foreground">Model settings saved. New runs use them.</p>}
    <Button type="submit" disabled={save.isPending} className="justify-self-start">Save model settings</Button>
  </form>;
}

export function ModelSettingsPanel() {
  const settings = useQuery({ queryKey: modelKey, queryFn: ({ signal }) => assuranceApi.modelSettings(signal) });
  if (settings.isPending) return <PageSkeleton label="Loading model settings" rows={3} />;
  if (settings.isError) return <ErrorState title="Unable to load model settings" onRetry={() => void settings.refetch()} />;
  const data = settings.data;
  return <Panel title="ML risk scoring">
    <div className="flex flex-wrap items-center gap-2">
      <StatusBadge tone={data.enabled && data.model ? 'success' : 'neutral'}>
        {!data.model ? 'No model trained' : data.enabled ? 'On' : 'Off'}
      </StatusBadge>
      <span className="text-xs text-muted-foreground">
        Blend in use: XGBoost {data.effectiveWeights.xgb}, Isolation Forest {data.effectiveWeights.isolation}, rules {data.effectiveWeights.rule}
      </span>
    </div>
    {data.model
      ? <ModelCard model={data.model} />
      : <p className="text-sm text-muted-foreground">Runs are scored by rules only until a model is trained with <code className="font-mono">manage.py train_risk_model</code>.</p>}
    <SettingsForm settings={data} />
  </Panel>;
}
