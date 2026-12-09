import { useQuery } from '@tanstack/react-query';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import api from '../../api/config';
import { DemoDataBanner, ErrorState, PageSkeleton } from '../../components/workspace/Feedback';
import { formatDateTime } from '../../lib/format';
import { Header, Panel } from './AssuranceLayout';
import { label } from './form';

type Evaluation = {
  provider: { status: string; model: string };
  live: null | {
    model: string; createdAt: string; status: string; valid: number; attempted: number; requested: number;
    verdictAccuracy: number | null; citationAccuracy: number | null; correctRefusalRate: number | null;
    schemaValidity: number | null; unverifiedConclusionRate: number | null;
    confusion: Record<string, Record<string, number>>;
  };
  retrieval: {
    corpus: string;
    method: string;
    hitAt5: number | null;
    topCitationAccuracy: number | null;
    retrievalRefusalRate: number | null;
    confusion: { truePositive: number; falsePositive: number; trueNegative: number; falseNegative: number };
    precisionRecall: { recall: number; precision: number; threshold: number }[];
    cases: { scenario: string; expectedClause: string | null; expectedVerdict: string; retrieved: string[] }[];
  };
};

const percent = new Intl.NumberFormat('en-IN', { style: 'percent', maximumFractionDigits: 1 });
const rate = (value: number | null) => value == null ? '—' : percent.format(value);

export default function AIEvaluation() {
  const result = useQuery({
    queryKey: ['ai', 'evaluation'],
    queryFn: async ({ signal }) => (await api.get<{ data: Evaluation }>('/v1/ai/evaluation', { signal })).data.data,
  });
  if (result.isPending) return <PageSkeleton label="Loading policy evaluation" />;
  if (result.isError) return <ErrorState title="Unable to load policy evaluation" onRetry={() => void result.refetch()} />;
  const { retrieval, provider, live } = result.data;
  const matrix = retrieval.confusion;
  const metrics: [string, number | null][] = [
    ['Correct clause in top five', retrieval.hitAt5],
    ['Top citation accuracy', retrieval.topCitationAccuracy],
    ['Out-of-scope refusal rate', retrieval.retrievalRefusalRate],
  ];

  return <section className="grid gap-6">
    <Header title="Policy evaluation" description={`${retrieval.method} on ${retrieval.cases.length} labeled cases from ${retrieval.corpus}.`} />
    <DemoDataBanner>The gold set contains fictional audit scenarios with expected clauses and verdicts.</DemoDataBanner>
    <dl className="grid gap-4 sm:grid-cols-3">
      {metrics.map(([name, value]) => <div key={name} className="rounded-lg border border-border bg-card p-5">
        <dt className="text-sm text-muted-foreground">{name}</dt>
        <dd className="mt-2 text-2xl font-semibold tabular-nums">{rate(value)}</dd>
      </div>)}
    </dl>
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <Panel title="Answerability confusion matrix">
        <div className="overflow-x-auto">
          <table aria-label="Answerability confusion matrix" className="w-full min-w-64 text-left text-sm">
            <thead className="text-muted-foreground"><tr>
              <th scope="col" className="py-2">Gold label</th>
              <th scope="col" className="py-2 text-right">Cited</th>
              <th scope="col" className="py-2 text-right">Refused</th>
            </tr></thead>
            <tbody className="divide-y divide-border">
              <tr><th scope="row" className="py-2 font-medium">In policy</th><td className="text-right">{matrix.truePositive}</td><td className="text-right">{matrix.falseNegative}</td></tr>
              <tr><th scope="row" className="py-2 font-medium">Out of scope</th><td className="text-right">{matrix.falsePositive}</td><td className="text-right">{matrix.trueNegative}</td></tr>
            </tbody>
          </table>
        </div>
        <p className="text-sm text-muted-foreground">
          Gemini {provider.status === 'disabled' ? 'is disabled in this workspace' : 'is configured'}.
          {' '}These metrics measure retrieval.
        </p>
      </Panel>
      <Panel title="Answerability precision and recall">
        <div className="h-60 min-w-0" role="img" aria-label="Precision versus recall as the retrieval score threshold changes">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={retrieval.precisionRecall} margin={{ right: 18, bottom: 12 }}>
              <CartesianGrid vertical={false} stroke="var(--border)" />
              <XAxis type="number" domain={[0, 1]} dataKey="recall" tickFormatter={rate}
                label={{ value: 'Recall', position: 'insideBottomRight', offset: -4 }} />
              <YAxis type="number" domain={[0, 1]} tickFormatter={rate}
                label={{ value: 'Precision', angle: -90, position: 'insideLeft' }} />
              <Tooltip labelFormatter={value => `Recall ${rate(Number(value))}`}
                formatter={value => rate(Number(value))} />
              <Line name="Precision" dataKey="precision" stroke="var(--primary)" strokeWidth={2} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </Panel>
    </div>
    <Panel title="Gemini verdict evaluation">
      {!live ? <p className="text-sm text-muted-foreground">No live Gemini evaluation has been recorded for this gold set.</p> : (
        <>
          <p className="text-sm text-muted-foreground">
            {live.model} · {formatDateTime(live.createdAt)} · {live.valid} valid results from {live.attempted} attempts
            {' '}({live.requested} requested) · {label(live.status)}
          </p>
          <dl className="grid gap-3 text-sm sm:grid-cols-3 lg:grid-cols-5">
            {([
              ['Verdict accuracy', live.verdictAccuracy], ['Verified citation accuracy', live.citationAccuracy],
              ['Correct refusals', live.correctRefusalRate], ['Schema validity', live.schemaValidity],
              ['Unverified conclusions', live.unverifiedConclusionRate],
            ] as const).map(([name, value]) => <div key={name}>
              <dt className="text-muted-foreground">{name}</dt><dd className="font-semibold tabular-nums">{rate(value)}</dd>
            </div>)}
          </dl>
          <div className="overflow-x-auto">
            <table aria-label="Gemini verdict confusion matrix" className="w-full min-w-96 text-left text-sm">
              <thead className="bg-muted"><tr>
                <th scope="col" className="p-3">Expected verdict</th>
                {Object.keys(live.confusion).map(verdict => <th key={verdict} scope="col" className="p-3 text-right">{label(verdict)}</th>)}
              </tr></thead>
              <tbody className="divide-y divide-border">{Object.entries(live.confusion).map(([expected, counts]) => <tr key={expected}>
                <th scope="row" className="p-3 font-normal">{label(expected)}</th>
                {Object.keys(live.confusion).map(predicted => <td key={predicted} className="p-3 text-right tabular-nums">{counts[predicted]}</td>)}
              </tr>)}</tbody>
            </table>
          </div>
        </>
      )}
    </Panel>
    <Panel title="Gold cases">
      <div className="overflow-x-auto">
        <table aria-label="Gold cases" className="w-full min-w-[42rem] text-left text-sm">
          <thead className="bg-muted text-muted-foreground"><tr>
            {['Scenario', 'Expected clause', 'Expected verdict', 'Retrieved clauses'].map(name =>
              <th key={name} scope="col" className="p-3">{name}</th>)}
          </tr></thead>
          <tbody className="divide-y divide-border">{retrieval.cases.map(item => <tr key={item.scenario}>
            <th scope="row" className="p-3 font-normal">{item.scenario}</th>
            <td className="p-3">{item.expectedClause ?? 'Out of scope'}</td>
            <td className="p-3">{label(item.expectedVerdict)}</td>
            <td className="p-3">{item.retrieved.join(', ') || 'Refused'}</td>
          </tr>)}</tbody>
        </table>
      </div>
    </Panel>
  </section>;
}
