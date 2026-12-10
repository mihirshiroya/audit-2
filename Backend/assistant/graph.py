"""The assistant's LangGraph workflow (PRD §11).

    plan → gather → retrieve → compose → verify ─┬─→ finalize
                                   ↑             │
                                   └── retry ────┘   (at most MAX_RETRIES)

Every node is wrapped by `traced`, which writes one AgentStep per node (and per tool call), so
GET /api/v1/ai/runs/{id}/trace can replay exactly what ran, in order, with timings.
"""

import time
from functools import cache
from typing import Any, TypedDict

from django.utils import timezone
from langgraph.graph import END, START, StateGraph

from ai.models import AIStatus
from ai.provider import ProviderError, get_provider
from common.pii import mask_text

from .answer import RESPONSE_SCHEMA, build_prompt, build_sources, deterministic_answer, verify_answer
from .models import AgentRun, AgentStep
from .planner import plan_question
from .tools import ToolError, call_tool

MAX_RETRIES = 2
MAX_POLICY_SOURCES = 4


class State(TypedDict, total=False):
    run: Any
    organization: Any
    question: str
    finding_id: str | None
    plan: dict
    results: list[dict]
    sources: list[dict]
    draft: dict | None
    problems: list[dict]
    attempts: int
    ai_status: str
    model: str
    final: dict
    _recorder: Any
    _retry: bool


class _Recorder:
    def __init__(self, run: AgentRun):
        self.run = run
        self.position = run.steps.count()

    def step(self, node, *, status, started, output=None, tool="", arguments=None, error=""):
        self.position += 1
        AgentStep.objects.create(
            run=self.run,
            position=self.position,
            node=node,
            tool=tool,
            arguments=arguments or {},
            status=status,
            output=output or {},
            error=error[:300],
            duration_ms=round((time.monotonic() - started) * 1000),
            started_at=timezone.now(),
        )


def traced(name, summarize):
    def wrap(fn):
        def node(state: State) -> dict:
            started = time.monotonic()
            try:
                update = fn(state)
            except Exception as error:
                state["_recorder"].step(
                    name, status=AgentStep.Status.FAILED, started=started, error=error.__class__.__name__
                )
                raise
            state["_recorder"].step(name, status=AgentStep.Status.COMPLETED, started=started, output=summarize(update))
            return update

        node.__name__ = name
        return node

    return wrap


# Nodes. --------------------------------------------------------------------------------------------------------
@traced("plan", lambda u: {"intents": u["plan"]["intents"], "tools": [c["tool"] for c in u["plan"]["calls"]]})
def plan_node(state: State) -> dict:
    plan = plan_question(state["organization"], state["question"], finding_id=state.get("finding_id"))
    return {"plan": {"intents": plan.intents, "calls": plan.calls, "department": plan.department}}


def _run_tool(state: State, call: dict) -> dict:
    started = time.monotonic()
    recorder = state["_recorder"]
    try:
        data = call_tool(state["organization"], call["tool"], call["arguments"])
    except ToolError as error:
        recorder.step(
            "tool", tool=call["tool"], arguments=call["arguments"], status=AgentStep.Status.FAILED,
            started=started, error=str(error),
        )
        return {**call, "error": str(error)}
    recorder.step(
        "tool", tool=call["tool"], arguments=call["arguments"], status=AgentStep.Status.COMPLETED,
        started=started, output={"keys": sorted(data)[:12]},
    )
    return {**call, "data": data}


@traced("gather", lambda u: {"calls": len(u["results"]), "failed": sum(1 for r in u["results"] if r.get("error"))})
def gather_node(state: State) -> dict:
    return {"results": [_run_tool(state, call) for call in state["plan"]["calls"]]}


@traced("retrieve", lambda u: {"sources": [s["id"] for s in u["sources"]]})
def retrieve_node(state: State) -> dict:
    policy = _run_tool(state, {"tool": "search_policy_clauses", "arguments": {"query": state["question"][:500]}})
    if "data" in policy:
        policy["data"]["clauses"] = policy["data"]["clauses"][:MAX_POLICY_SOURCES]
    results = [*state["results"], policy]
    return {"results": results, "sources": build_sources(results)}


def _compose_summary(update):
    return {
        "aiStatus": update["ai_status"],
        "attempt": update["attempts"],
        "mode": "gemini" if update.get("draft") is not None and update["ai_status"] == AIStatus.OK else "deterministic",
    }


@traced("compose", _compose_summary)
def compose_node(state: State) -> dict:
    attempts = state.get("attempts", 0) + 1
    provider = get_provider()
    if provider is None or state.get("ai_status") in (AIStatus.UNAVAILABLE, AIStatus.QUOTA_EXCEEDED):
        status = state.get("ai_status") if provider is not None else AIStatus.DISABLED
        return {"draft": None, "ai_status": status, "attempts": attempts, "model": ""}
    prompt = build_prompt(state["question"], state["sources"], feedback=state.get("problems"))
    try:
        raw = provider.generate(prompt, RESPONSE_SCHEMA)
    except ProviderError as error:
        return {"draft": None, "ai_status": error.status, "attempts": attempts, "model": provider.model}
    draft, problems = verify_answer(raw, state["sources"])
    return {"draft": draft, "problems": problems, "ai_status": AIStatus.OK, "attempts": attempts, "model": provider.model}


@traced("verify", lambda u: {"problems": [p["code"] for p in u.get("problems", [])], "retry": u.get("_retry", False)})
def verify_node(state: State) -> dict:
    problems = state.get("problems", []) if state.get("draft") is not None else []
    retry = bool(problems) and state["ai_status"] == AIStatus.OK and state["attempts"] <= MAX_RETRIES
    return {"problems": problems, "_retry": retry}


@traced("finalize", lambda u: {"citations": [c["id"] for c in u["final"]["citations"]], "review": len(u["final"]["review"])})
def finalize_node(state: State) -> dict:
    draft, problems = state.get("draft"), list(state.get("problems", []))
    review = []
    if draft is None or (problems and not draft["citations"]):
        plan = state["plan"]
        fallback = deterministic_answer(
            state["question"], state["sources"], intents=plan["intents"], department=plan["department"]
        )
        if draft is not None:
            review.append({"code": "fallback", "message": "The AI answer failed citation checks; showing the data summary."})
        draft = fallback
    review.extend(problems if draft is state.get("draft") else [])
    if draft["insufficientEvidence"]:
        review.append({"code": "insufficient_evidence", "message": "The gathered sources do not fully answer this."})
    failed = [r["tool"] for r in state["results"] if r.get("error")]
    if failed:
        review.append({"code": "tool_failed", "message": f"Some lookups returned nothing: {', '.join(failed)}."})
    return {"final": {**draft, "answer": mask_text(draft["answer"]), "review": review}}


def _after_verify(state: State) -> str:
    return "compose" if state.get("_retry") else "finalize"


def build_graph():
    graph = StateGraph(State)
    graph.add_node("plan", plan_node)
    graph.add_node("gather", gather_node)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("compose", compose_node)
    graph.add_node("verify", verify_node)
    graph.add_node("finalize", finalize_node)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "gather")
    graph.add_edge("gather", "retrieve")
    graph.add_edge("retrieve", "compose")
    graph.add_edge("compose", "verify")
    graph.add_conditional_edges("verify", _after_verify, {"compose": "compose", "finalize": "finalize"})
    graph.add_edge("finalize", END)
    return graph.compile()


@cache
def workflow():
    return build_graph()


def graph_layout() -> dict:
    """Nodes and edges of the compiled graph, for drawing the trace."""
    drawable = workflow().get_graph()
    nodes = [{"id": node_id, "label": node_id.strip("_")} for node_id in drawable.nodes]
    edges = [
        {"source": edge.source, "target": edge.target, "conditional": bool(edge.conditional)}
        for edge in drawable.edges
    ]
    return {"nodes": nodes, "edges": edges}


def run_assistant(*, organization, user, question: str, finding=None) -> AgentRun:
    started = time.monotonic()
    run = AgentRun.objects.create(organization=organization, user=user, question=question, finding=finding)
    state: State = {
        "run": run,
        "organization": organization,
        "question": question,
        "finding_id": str(finding.pk) if finding else None,
        "_recorder": _Recorder(run),
    }
    try:
        result = workflow().invoke(state, {"recursion_limit": 20})
    except Exception as error:
        run.status, run.error = AgentRun.Status.FAILED, error.__class__.__name__
    else:
        final = result["final"]
        run.status = AgentRun.Status.COMPLETED
        run.answer = final["answer"]
        run.citations = final["citations"]
        run.review_reasons = final["review"]
        run.ai_status = result.get("ai_status", AIStatus.DISABLED)
        run.model = result.get("model", "")
    run.latency_ms = round((time.monotonic() - started) * 1000)
    run.finished_at = timezone.now()
    run.save()
    return run
