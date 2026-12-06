"""Persistent LangGraph workflow with verification-driven revisions and human interruption."""

from uuid import uuid4

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from disputedesk.agent.approval import approval_node, issue_approval
from disputedesk.agent.decider import explain_decision, pattern_features
from disputedesk.agent.drafter import draft_packet
from disputedesk.agent.executor import execute_plan
from disputedesk.agent.planner import plan_evidence
from disputedesk.agent.state import AgentState
from disputedesk.agent.submitter import submit_packet
from disputedesk.agent.verifier import verify_evidence
from disputedesk.browser.actor import BrowserActor
from disputedesk.browser.session import BrowserSession
from disputedesk.config import Settings, get_settings
from disputedesk.db import open_pool
from disputedesk.events import emit, event_run, flush_current
from disputedesk.memory.lessons import describe
from disputedesk.memory.store import MemoryStore
from disputedesk.schemas import EvidenceBundle, EvidenceKey, Packet
from disputedesk.security.approval_token import packet_hash
from disputedesk.security.limits import BudgetExceeded, RunBudget, use_budget
from disputedesk.security.memory_policy import MemoryWriteRejected
from disputedesk.security.output_check import check_output


def budget_state(budget: RunBudget) -> dict:
    return {
        "calls": budget.calls,
        "prompt_tokens": budget.prompt_tokens,
        "completion_tokens": budget.completion_tokens,
        "latency_seconds": budget.latency_seconds,
        "browser_actions": dict(budget.browser_actions),
        "rate_limited": budget.rate_limited,
        "cost_usd": budget.cost_usd,
        "active_seconds": budget.max_seconds - budget.remaining_seconds,
    }


def restore_budget(settings: Settings, state: dict) -> RunBudget:
    budget = RunBudget.from_settings(settings)
    saved = state.get("budget", {})
    for name in (
        "calls",
        "prompt_tokens",
        "completion_tokens",
        "latency_seconds",
        "browser_actions",
        "rate_limited",
        "cost_usd",
    ):
        if name in saved:
            setattr(budget, name, saved[name])
    budget.started_at -= saved.get("active_seconds", 0)
    return budget


async def save_case(pool, state: dict, update: dict) -> None:
    merged = {**state, **update}
    evidence = merged.get("evidence")
    if not evidence:
        return
    dispute = evidence["dispute"]
    async with pool.connection() as connection:
        await connection.execute(
            "INSERT INTO cases(case_id,dispute_id,reason_code,amount,status,thread_id) "
            "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(case_id) DO UPDATE SET "
            "status=EXCLUDED.status, thread_id=EXCLUDED.thread_id,updated_at=now()",
            (
                state["dispute_id"],
                state["dispute_id"],
                dispute["reason_code"],
                dispute["amount"],
                merged.get("status", "running"),
                state["thread_id"],
            ),
        )


# A run that hits a resource cap skips every remaining node (never approval or submit)
# and goes straight to `record`, so the case is saved with an honest terminal status.
STOPPED = {"budget_exhausted"}


def unless_stopped(router):
    def route(state: dict) -> str:
        return "record" if state.get("status") in STOPPED else router(state)

    return route


def build_graph(
    settings: Settings, pool, session: BrowserSession, budget: RunBudget, *, checkpointer=None
):
    async def intake(state):
        try:
            result = await BrowserActor(session, step_id="intake").run(
                "Read dispute " + state["dispute_id"] + " and extract its details.",
                site="payport",
                extract_key=EvidenceKey.DISPUTE,
            )
        except Exception as error:
            emit("intake.failed", {"reason": type(error).__name__})
            return {"status": "intake_failed"}
        if not result.success or not result.evidence:
            emit("intake.failed", {"dispute_id": state["dispute_id"]})
            return {"status": "intake_failed"}
        bundle = EvidenceBundle(dispute=result.evidence.grounding.data)
        if bundle.dispute.dispute_id != state["dispute_id"]:
            return {"status": "intake_failed"}
        emit("intake.completed", {"dispute_id": bundle.dispute.dispute_id})
        return {
            "evidence": bundle.model_dump(mode="json"),
            "status": "running",
            "plans": [],
            "replans": 0,
        }

    store = MemoryStore(pool, settings)

    async def recall(state):
        # F4: merchant preferences and lessons learned from earlier portal verdicts.
        if settings.memory == "off":
            emit("memory.recalled", {"enabled": False})
            return {"prefs": {}, "lessons": []}
        reason_code = state["evidence"]["dispute"]["reason_code"]
        prefs = (await store.preferences()).model_dump(mode="json")
        lessons = await store.lessons(reason_code)
        emit(
            "memory.recalled",
            {"enabled": True, "preferences": prefs, "lessons": [describe(r) for r in lessons]},
        )
        return {"prefs": prefs, "lessons": lessons}

    async def plan(state):
        return await plan_evidence(state, settings)

    async def replan(state):
        return await plan_evidence(state, settings, revise=True)

    async def execute(state):
        return await execute_plan(state, session)

    async def verify(state):
        return verify_evidence(state)

    async def decide(state):
        history = None
        customer = (state["evidence"].get("order_details") or {}).get("customer_id")
        if settings.memory == "on" and customer:
            history = await store.customer_history(customer)
            emit("memory.customer_history", {"known": history is not None, **(history or {})})
        update = await explain_decision({**state, "customer_history": history}, settings)
        return {**update, "customer_history": history}

    async def draft(state):
        return await draft_packet(state, settings)

    async def output(state):
        packet = Packet.model_validate(state["packet"])
        check_output(packet, state["decision"]["decision"], enabled=settings.guardrails == "on")
        digest = packet_hash(packet)
        emit(
            "approval.requested",
            {"packet_sha256": digest, "packet": packet.model_dump(mode="json")},
        )
        return {"packet_sha256": digest, "status": "awaiting_approval"}

    async def approval(state):
        return approval_node(state, settings)

    async def submit(state):
        return await submit_packet(state, settings, pool)

    async def record(state):
        # F4: remember the verified pattern of a submitted case; sync-outcomes adds the verdict.
        if settings.memory == "off" or state.get("status") != "submitted":
            emit("record.completed", {"status": state.get("status"), "memory_write": "skipped"})
            return {}
        bundle = EvidenceBundle.model_validate(state["evidence"])
        strategy = state["rule_result"]["strategy"]
        collected = bundle.model_dump(exclude={"dispute", "sources"}, exclude_none=True)
        try:
            await store.remember_case(
                bundle.dispute.dispute_id,
                customer=bundle.order_details.customer_id if bundle.order_details else None,
                strategy=strategy,
                decision=state["decision"]["decision"],
                evidence_keys=sorted(collected),
                features=pattern_features(bundle, strategy),
                source="verified_evidence",
            )
            written = "case_features"
        except MemoryWriteRejected:
            written = "rejected"
        emit("record.completed", {"status": state["status"], "memory_write": written})
        return {}

    def node(name, function):
        async def wrapped(state):
            try:
                try:
                    update = await function(state)
                except BudgetExceeded as error:
                    emit("budget.exhausted", {"node": name, "reason": str(error)})
                    update = {"status": "budget_exhausted"}
                update["budget"] = budget_state(budget)
                await save_case(pool, state, update)
                emit("node.completed", {"node": name})
                return update
            finally:
                # Also flush when interrupt unwinds; UI sees approval before this process exits.
                await flush_current()

        return wrapped

    # Adapted from https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/graph-api.mdx
    # — explicit nodes/conditional edges, with state saved by the Postgres checkpointer.
    graph = StateGraph(AgentState)
    functions = {
        "intake": intake,
        "recall_memory": recall,
        "plan": plan,
        "execute_steps": execute,
        "verify": verify,
        "replan": replan,
        "decide": decide,
        "draft": draft,
        "output_check": output,
        "approval": approval,
        "submit": submit,
        "record": record,
    }
    for name, function in functions.items():
        graph.add_node(name, node(name, function))
    graph.add_edge(START, "intake")
    graph.add_conditional_edges(
        "intake", unless_stopped(lambda s: "recall_memory" if s.get("evidence") else END)
    )
    for left, right in (
        ("recall_memory", "plan"),
        ("plan", "execute_steps"),
        ("execute_steps", "verify"),
        ("replan", "execute_steps"),
        ("decide", "draft"),
        ("draft", "output_check"),
        ("output_check", "approval"),
    ):
        graph.add_conditional_edges(left, unless_stopped(lambda s, right=right: right))
    graph.add_edge("submit", "record")
    graph.add_edge("record", END)
    graph.add_conditional_edges(
        "verify",
        unless_stopped(
            lambda s: (
                "replan"
                if settings.self_correction == "on"
                and s["replans"] < settings.max_replans
                and not s.get("stalled")
                and (s["rule_result"]["status"] == "missing" or s["rule_result"]["contradictions"])
                else "decide"
            )
        ),
    )
    graph.add_conditional_edges(
        "approval",
        unless_stopped(lambda s: END if s["status"] == "rejected_by_merchant" else "submit"),
    )
    return graph.compile(checkpointer=checkpointer or AsyncPostgresSaver(pool))


def new_thread_id(dispute_id: str) -> str:
    """One checkpoint thread per attempt: dispute ID plus a random suffix."""
    return f"{dispute_id}-{uuid4().hex[:12]}"


async def run_case(
    dispute_id: str | None = None,
    *,
    thread_id: str | None = None,
    auto_approve: bool = False,
    reject: bool = False,
    edited_letter: str | None = None,
    settings: Settings | None = None,
    start_thread_id: str | None = None,
) -> dict:
    """Start a fresh attempt, or resume a persisted human interrupt by thread ID.

    start_thread_id lets the web UI name a new attempt before it starts, to link to it.
    """
    settings = settings or get_settings()
    resume = thread_id is not None
    thread_id = thread_id or start_thread_id or new_thread_id(dispute_id)
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 100}
    async with open_pool(settings) as pool:
        saver = AsyncPostgresSaver(pool)
        prior = await saver.aget_tuple(config) if resume else None
        saved = prior.checkpoint["channel_values"] if prior else {}
        if resume and not saved:
            raise ValueError("Unknown checkpoint thread")
        budget = restore_budget(settings, saved)
        async with event_run(thread_id, pool):
            with use_budget(budget):
                async with BrowserSession(settings, thread_id=thread_id) as session:
                    graph = build_graph(settings, pool, session, budget, checkpointer=saver)
                    if resume:
                        response = issue_approval(
                            saved,
                            settings,
                            action="reject"
                            if reject
                            else "edit"
                            if edited_letter is not None
                            else "approve",
                            edited_letter=edited_letter,
                        )
                        value = Command(resume=response)
                    else:
                        value = {"thread_id": thread_id, "dispute_id": dispute_id}
                    result = await graph.ainvoke(value, config=config)
                    if result.get("__interrupt__") and auto_approve:
                        response = issue_approval(result, settings)
                        result = await graph.ainvoke(Command(resume=response), config=config)
                    return {k: v for k, v in result.items() if k != "__interrupt__"}
