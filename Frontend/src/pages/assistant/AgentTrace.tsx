import { useQuery } from '@tanstack/react-query';
import { Background, Controls, MarkerType, Position, ReactFlow, type Edge, type Node } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { useMemo } from 'react';
import { useParams } from 'react-router-dom';
import { assistantApi, assistantKeys, type AgentTrace as Trace, type TraceNode } from '../../api/assistant';
import { AnswerCard } from '../../components/assistant/AnswerCard';
import { ErrorState, PageSkeleton } from '../../components/workspace/Feedback';
import { StatusBadge } from '../../components/workspace/StatusBadge';
import { Header, Panel } from '../assurance/AssuranceLayout';

const ORDER = ['__start__', 'plan', 'gather', 'retrieve', 'compose', 'verify', 'finalize', '__end__'];
const STATUS_TONE = { completed: 'success', failed: 'danger', skipped: 'neutral' } as const;
const NODE_STYLE: Record<TraceNode['status'], string> = {
  completed: 'border-primary bg-card text-foreground',
  failed: 'border-destructive bg-card text-destructive',
  skipped: 'border-dashed border-border bg-muted text-muted-foreground',
};

function layout(trace: Trace) {
  const rank = (id: string) => (ORDER.indexOf(id) === -1 ? ORDER.length : ORDER.indexOf(id));
  const nodes: Node[] = [...trace.graph.nodes].sort((a, b) => rank(a.id) - rank(b.id)).map((node, index) => ({
    id: node.id,
    position: { x: index * 170, y: node.id === 'compose' || node.id === 'verify' ? 60 : 0 },
    sourcePosition: Position.Right,
    targetPosition: Position.Left,
    draggable: false,
    connectable: false,
    data: {
      label: (
        <div className="grid gap-0.5 text-left">
          <span className="text-sm font-semibold">{node.label}</span>
          <span className="font-mono text-[10px] opacity-80">
            {node.id.startsWith('__') ? node.status : `${node.visits}× · ${node.durationMs} ms`}
          </span>
        </div>
      ),
    },
    className: `!w-32 !rounded-md !border-2 !px-3 !py-2 !shadow-none ${NODE_STYLE[node.status]}`,
    ariaLabel: `${node.label}: ${node.status}, ${node.visits} visits`,
  }));
  const edges: Edge[] = trace.graph.edges.map(edge => ({
    id: `${edge.source}-${edge.target}`,
    source: edge.source,
    target: edge.target,
    animated: edge.conditional,
    label: edge.source === 'verify' ? (edge.target === 'compose' ? 'retry' : 'pass') : undefined,
    style: { stroke: 'var(--muted-foreground)', strokeDasharray: edge.conditional ? '4 4' : undefined },
    markerEnd: { type: MarkerType.ArrowClosed, color: 'var(--muted-foreground)' },
  }));
  return { nodes, edges };
}

export default function AgentTrace() {
  const { id = '' } = useParams();
  const trace = useQuery({ queryKey: assistantKeys.trace(id), queryFn: ({ signal }) => assistantApi.trace(id, signal) });
  const graph = useMemo(() => (trace.data ? layout(trace.data) : null), [trace.data]);

  if (trace.isPending) return <PageSkeleton label="Loading trace" />;
  if (trace.isError || !graph) return <ErrorState title="Unable to load this trace" onRetry={() => void trace.refetch()} />;
  const { run, steps } = trace.data;

  return (
    <section className="grid gap-6">
      <Header title="Agent trace" description="Every node the workflow ran, in order, with the read-only tool calls it made." />
      <Panel title="Workflow graph">
        <div className="h-64 w-full overflow-hidden rounded-md border border-border bg-background" role="img" aria-label="Assistant workflow graph with node status">
          <ReactFlow
            nodes={graph.nodes}
            edges={graph.edges}
            fitView
            nodesDraggable={false}
            nodesConnectable={false}
            elementsSelectable={false}
            proOptions={{ hideAttribution: true }}
          >
            <Background color="var(--border)" gap={18} />
            <Controls showInteractive={false} />
          </ReactFlow>
        </div>
        <p className="text-xs text-muted-foreground">Dashed edges are conditional: verify sends the draft back to compose when a citation fails its check.</p>
      </Panel>
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <AnswerCard run={run} />
        <Panel title={`Steps (${steps.length})`}>
          <ol className="grid gap-2">
            {steps.map(step => (
              <li key={step.position} className="grid gap-1 rounded-md border border-border p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs text-muted-foreground">#{step.position}</span>
                  <span className="font-medium">{step.tool ? `tool · ${step.tool}` : step.node}</span>
                  <StatusBadge tone={STATUS_TONE[step.status]}>{step.status}</StatusBadge>
                  <span className="ml-auto font-mono text-xs text-muted-foreground">{step.durationMs} ms</span>
                </div>
                {step.tool && Object.keys(step.arguments).length > 0 && (
                  <code className="break-all font-mono text-xs text-muted-foreground">{JSON.stringify(step.arguments)}</code>
                )}
                {Object.keys(step.output).length > 0 && (
                  <code className="break-all font-mono text-xs text-foreground">{JSON.stringify(step.output)}</code>
                )}
                {step.error && <p className="text-xs text-destructive">{step.error}</p>}
              </li>
            ))}
          </ol>
        </Panel>
      </div>
    </section>
  );
}
