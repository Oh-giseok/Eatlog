"""Request-scoped AI workflow. Only model-selected, authorized tool batches can run."""
import asyncio
from dataclasses import dataclass, field
from typing import Callable

from fastapi import HTTPException
from pydantic_graph import GraphBuilder


# Each model cycle passes through prepare. Tool-only transitions consume a bounded batch.
# Terminal dicts are returned to the existing session/approval boundary.
_TOOLS = ("reads", "research", "preview")
_EDGES = {
    "classify": ("prepare",),
    "prepare": ("critique", "compose"),
    "critique": ("compose",),
    "compose": ("prepare", "plan", "economics", "synthesize"),
    "plan": ("validate", "prepare"),
    "economics": ("prepare",),
    "synthesize": ("validate", "prepare"),
    "validate": ("prepare", "publish", "authorize"),
    "authorize": ("prepare", "analysis_plan", "report", "reads", "research", "preview"),
    "analysis_plan": ("prepare", "reads", "research", "preview", "report"),
    "report": ("prepare",),
    **{role: ("prepare", *_TOOLS) for role in _TOOLS},
    "publish": (),
}
_TERMINAL = {"authorize", "report", "publish", "preview", "reads", "research"}
_MODEL = {"plan", "economics", "synthesize"}


MAX_BATCH = 4


def _limit():
    raise HTTPException(503, detail={"code": "AI_TOOL_LIMIT", "message": "요청 처리 한도에 도달했습니다."})


@dataclass
class ToolBatch:
    """One authorization per batch. Consume each tool ID at most once in model order."""
    research: str
    preview: str
    reports: frozenset[str]
    seen: set[str] = field(default_factory=set)
    pending: list[dict] = field(default_factory=list)

    def register(self, calls):
        if self.pending or any(call["call_id"] in self.seen for call in calls):
            raise ValueError("Reused or unfinished tool call")
        self.seen.update(call["call_id"] for call in calls)

    def route(self, calls):
        if any(call["name"] in self.reports for call in calls):
            return "report"
        if self.pending or len(calls) > MAX_BATCH:
            _limit()
        self.pending.extend(calls)
        return self.next_role()

    def next_role(self):
        if not self.pending:
            return "prepare"
        name = self.pending[0]["name"]
        if name == self.research:
            return "research"
        if name == self.preview:
            return "preview"
        return "reads"

    def take(self, role):
        if role not in _TOOLS or role != self.next_role():
            raise ValueError("Tool outside assigned role")
        return self.pending.pop(0)


@dataclass
class Turn:
    handlers: dict[str, Callable]
    rounds: int
    iteration: int = -1
    dispatched: int = 0

    def step(self, role):
        if role == "prepare":
            self.iteration += 1
            self.dispatched = 0
            if self.iteration >= self.rounds:
                _limit()
            return self.handlers[role](self.iteration)
        if role in _TOOLS:
            self.dispatched += 1
            if self.dispatched > MAX_BATCH:
                _limit()
        if role in _MODEL or role in _TOOLS:
            return self.handlers[role](role)
        return self.handlers[role]()


def _build():
    builder = GraphBuilder(name="eatlog_turn", state_type=Turn, output_type=dict, auto_instrument=False)

    def node(role):
        async def execute(ctx):
            # Existing sync providers own their asyncio.run boundaries. Keep them
            # outside this event loop, with the request's audit and approval context.
            if role in {"classify", "critique", "research"}:
                return await asyncio.to_thread(ctx.state.step, role)
            result = ctx.state.step(role)
            return await result if role in _MODEL else result
        return builder.step(execute, node_id=role)

    nodes = {role: node(role) for role in _EDGES}
    builder.add_edge(builder.start_node, nodes["classify"])
    for role, targets in _EDGES.items():
        route = builder.decision(node_id=f"after_{role}")
        for target in targets:
            route = route.branch(builder.match(str, matches=lambda value, name=target: value == name).to(nodes[target]))
        if role in _TERMINAL:
            route = route.branch(builder.match(dict).to(builder.end_node))
        builder.add_edge(nodes[role], route)
    return builder.build()


GRAPH = _build()


def run(rounds, **handlers):
    return asyncio.run(GRAPH.run(state=Turn(handlers, rounds), infer_name=False))
