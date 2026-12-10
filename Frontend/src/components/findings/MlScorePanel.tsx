import type { MlScore } from '../../api/detection';

const percent = new Intl.NumberFormat('en-IN', { style: 'percent', maximumFractionDigits: 0 });
const signed = new Intl.NumberFormat('en-IN', { signDisplay: 'always', maximumFractionDigits: 2 });
const plain = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 });

export function MlScorePanel({ score }: { score: MlScore }) {
  const top = score.explanation.top;
  const largest = Math.max(...top.map(item => Math.abs(item.contribution)), 0.01);
  const parts: [string, number][] = [
    ['XGBoost probability', score.xgbProbability],
    ['Isolation Forest anomaly', score.isolationScore],
    ['Rule score', score.ruleScore],
  ];

  return (
    <section aria-labelledby="ml-score-title" className="flex flex-col gap-4 rounded-lg border border-border bg-card p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="ml-score-title" className="font-semibold">Why the model ranked it here</h2>
        <span className="font-mono text-xs text-muted-foreground">{score.modelVersion}</span>
      </div>
      <p className="text-sm leading-relaxed text-muted-foreground">
        The transaction scored <span className="font-semibold text-foreground tabular-nums">{score.riskScore}</span> ({score.band}).
        {' '}Scores of {Math.round(score.threshold)} or more are prioritised for review. ML can raise a finding&apos;s priority
        but never lowers it below the rule score.
      </p>
      <dl className="grid gap-2 text-sm">
        {parts.map(([name, value]) => (
          <div key={name} className="flex justify-between gap-4">
            <dt className="text-muted-foreground">{name}</dt>
            <dd className="font-medium tabular-nums">{percent.format(value)}</dd>
          </div>
        ))}
      </dl>
      {top.length > 0 && (
        <div className="flex flex-col gap-3">
          <h3 className="text-sm font-medium">Top factors (SHAP, log-odds)</h3>
          <ul className="flex flex-col gap-3">
            {top.map(item => {
              const raises = item.contribution > 0;
              return (
                <li key={item.feature} className="grid gap-1 text-sm">
                  <div className="flex justify-between gap-3">
                    <span className="min-w-0">{item.label} <span className="text-muted-foreground">= {plain.format(item.value)}</span></span>
                    <span className="tabular-nums text-muted-foreground">
                      {signed.format(item.contribution)}<span className="sr-only">{raises ? ', raises risk' : ', lowers risk'}</span>
                    </span>
                  </div>
                  <span className="h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden="true">
                    <span
                      className={`block h-full rounded-full ${raises ? 'bg-risk-high' : 'bg-risk-low'}`}
                      style={{ width: `${Math.round(100 * Math.abs(item.contribution) / largest)}%` }}
                    />
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </section>
  );
}
