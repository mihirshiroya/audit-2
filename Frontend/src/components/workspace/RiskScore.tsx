const risk = {
  high: { label: 'High', color: 'bg-risk-high' },
  medium: { label: 'Medium', color: 'bg-risk-medium' },
  low: { label: 'Low', color: 'bg-risk-low' },
};

export function RiskScore({ score }: { score: number }) {
  if (!Number.isFinite(score) || score < 0 || score > 100) {
    return <span className="text-sm text-muted-foreground">No risk score</span>;
  }

  const level = score >= 80 ? risk.high : score >= 50 ? risk.medium : risk.low;
  return (
    <div
      role="meter"
      aria-label="Risk score"
      aria-valuenow={score}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuetext={`${score} out of 100, ${level.label.toLowerCase()} risk`}
      className="grid min-w-28 max-w-56 gap-1.5 text-sm"
    >
      <div className="flex justify-between gap-3">
        <span className="font-semibold tabular-nums text-foreground">{score}<span className="text-xs text-muted-foreground"> / 100</span></span>
        <span className="text-muted-foreground">{level.label}</span>
      </div>
      <span className="h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden="true">
        <span className={`block h-full rounded-full ${level.color}`} style={{ width: `${score}%` }} />
      </span>
    </div>
  );
}
