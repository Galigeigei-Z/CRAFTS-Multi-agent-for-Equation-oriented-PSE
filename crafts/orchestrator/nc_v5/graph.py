"""Exact case-assisted NC v5 StateGraph structure.

Node implementations are injected after passing their own qualification.  The
builder exposes the normative graph-wide Debug supervisor and its single
fail-closed Debug Agent, but no v4 fallback, paragraph, lookup, code-generator,
or unbounded replay branch.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph


class NCV5State(TypedDict, total=False):
    terminal: bool
    optimization_requested: bool
    current_stage: str
    terminal_outcome: str
    case_dir: str
    suite_case: dict[str, Any]
    envelope: dict[str, Any]
    identity: dict[str, Any]
    adapter: dict[str, Any]
    role_prompts: dict[str, str]
    promoted: dict[str, str]
    reports: dict[str, str]
    failure_kind: str
    failure_message: str
    model_call_count: int
    debug_supervisor_active: bool
    debug_supervisor_status: str
    debug_agent_status: str
    debug_replay_count: int
    max_debug_replays: int
    debug_replay_active: bool
    debug_replay_target_node: str
    debug_replay_diagnosis_sha256: str
    debug_last_failure_sha256: str
    debug_repair_status: str
    input_understanding: dict[str, Any]
    intent_decision: dict[str, Any]
    visual_graph: dict[str, Any]
    topology: dict[str, Any]
    topology_path: str
    prebuild_report_path: str
    spec: dict[str, Any]
    spec_path: str
    dof_report_path: str
    build_plan: dict[str, Any]
    build_plan_path: str
    pre_solve_binding: dict[str, Any]
    pre_solve_binding_path: str
    native_solve_report: dict[str, Any]
    native_solve_report_path: str
    post_solve_binding: dict[str, Any]
    optimization_plan: dict[str, Any]
    optimization_plan_path: str
    native_optimization_report: dict[str, Any]
    native_optimization_report_path: str
    success: bool


Node = Callable[[NCV5State], dict[str, Any]]

PRIMARY_NODE_ORDER = (
    "debug_supervisor",
    "case_envelope_validator",
    "input_understanding",
    "input_understanding_promotion",
    "intent_router",
    "identity_resolver",
    "case_context_gateway",
    "visual_descriptor",
    "visual_graph_promotion",
    "topology_agent",
    "topology_promotion",
    "topology_prebuild",
    "specification_agent",
    "specification_promotion",
    "dof_check",
    "build_plan_compiler",
    "pre_solve_binding_proof",
    "native_idaes_solve",
    "post_solve_binding_audit",
    "optimization_router",
    "optimization_agent",
    "native_optimization",
    "debug_agent",
    "visibility_terminal_audit",
)

MODEL_ROLE_NODE_IDS = {
    "input_understanding",
    "intent_router",
    "visual_descriptor",
    "topology_agent",
    "specification_agent",
    "optimization_agent",
    "debug_agent",
}

DETERMINISTIC_NODE_IDS = set(PRIMARY_NODE_ORDER) - MODEL_ROLE_NODE_IDS

REPLAY_NODE_IDS = {
    "topology_prebuild",
    "dof_check",
    "build_plan_compiler",
    "pre_solve_binding_proof",
    "native_idaes_solve",
    "post_solve_binding_audit",
    "native_optimization",
}


def _guard(name: str, node: Node) -> Node:
    """Convert uncaught node exceptions into the single Debug path."""

    def guarded(state: NCV5State) -> dict[str, Any]:
        try:
            return node(state)
        except Exception as exc:  # noqa: BLE001 - graph failures must be audited.
            return {
                "terminal": True,
                "current_stage": name,
                "failure_kind": "uncaught_exception",
                "failure_message": f"{type(exc).__name__}: {exc}",
            }

    return guarded


def _route(next_node: str) -> Callable[[NCV5State], str]:
    def select(state: NCV5State) -> str:
        if state.get("terminal") and state.get("failure_kind") == "transport":
            return "visibility_terminal_audit"
        return "debug_agent" if state.get("terminal") else next_node

    return select


def _optimization_route(state: NCV5State) -> str:
    if state.get("terminal") and state.get("failure_kind") == "transport":
        return "visibility_terminal_audit"
    if state.get("terminal"):
        return "debug_agent"
    if state.get("optimization_requested"):
        return "optimization_agent"
    return "visibility_terminal_audit"


def _debug_route(state: NCV5State) -> str:
    if state.get("terminal"):
        return "visibility_terminal_audit"
    target = str(state.get("debug_replay_target_node") or "")
    return target if target in REPLAY_NODE_IDS else "visibility_terminal_audit"


def build_nc_v5_graph(nodes: Mapping[str, Node], *, checkpointer: object | None = None):
    missing = sorted(set(PRIMARY_NODE_ORDER) - set(nodes))
    extra = sorted(set(nodes) - set(PRIMARY_NODE_ORDER))
    if missing or extra:
        raise ValueError(f"NC v5 node inventory mismatch: missing={missing}, extra={extra}")
    builder = StateGraph(NCV5State)
    for name in PRIMARY_NODE_ORDER:
        node = nodes[name] if name == "visibility_terminal_audit" else _guard(name, nodes[name])
        builder.add_node(name, node)
    builder.add_edge(START, "debug_supervisor")

    main_path = PRIMARY_NODE_ORDER[: PRIMARY_NODE_ORDER.index("optimization_router") + 1]
    for current, following in zip(main_path, main_path[1:]):
        builder.add_conditional_edges(
            current,
            _route(following),
            {
                following: following,
                "debug_agent": "debug_agent",
                "visibility_terminal_audit": "visibility_terminal_audit",
            },
        )
    builder.add_conditional_edges(
        "optimization_router",
        _optimization_route,
        {
            "optimization_agent": "optimization_agent",
            "visibility_terminal_audit": "visibility_terminal_audit",
            "debug_agent": "debug_agent",
        },
    )
    builder.add_conditional_edges(
        "optimization_agent",
        _route("native_optimization"),
        {
            "native_optimization": "native_optimization",
            "debug_agent": "debug_agent",
            "visibility_terminal_audit": "visibility_terminal_audit",
        },
    )
    builder.add_conditional_edges(
        "native_optimization",
        _route("visibility_terminal_audit"),
        {
            "visibility_terminal_audit": "visibility_terminal_audit",
            "debug_agent": "debug_agent",
        },
    )
    builder.add_conditional_edges(
        "debug_agent",
        _debug_route,
        {
            **{name: name for name in sorted(REPLAY_NODE_IDS)},
            "visibility_terminal_audit": "visibility_terminal_audit",
        },
    )
    builder.add_edge("visibility_terminal_audit", END)
    return builder.compile(checkpointer=checkpointer)
