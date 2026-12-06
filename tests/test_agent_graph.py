"""LangGraph interrupt/resume and node flushing with explicit browser/model/database fakes."""

from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from data.generate import generate
from disputedesk.agent.approval import issue_approval
from disputedesk.agent.graph import build_graph
from disputedesk.browser.actor import ActorResult
from disputedesk.browser.extract import ExtractionResult
from disputedesk.config import Settings
from disputedesk.schemas import EvidenceKey as K
from disputedesk.schemas import Packet, PacketEvidence
from disputedesk.security.grounding import GroundingResult
from disputedesk.security.limits import RunBudget


class FakePool:
    @asynccontextmanager
    async def connection(self):
        yield self

    async def execute(self, *args):
        pass


async def test_interrupt_flushes_then_reject_resumes_without_submission(monkeypatch):
    case = generate()["dev"][0]
    settings = Settings(_env_file=None, memory="off")  # Unit fakes: no memory DB.
    flushes, submitted = [], []

    class FakeActor:
        def __init__(self, *args, **kwargs):
            pass

        async def run(self, *args, **kwargs):
            return ActorResult(
                success=True,
                actions=1,
                evidence=ExtractionResult(
                    key=K.DISPUTE,
                    source_url="http://localhost:8103/disputes/D-0001",
                    grounding=GroundingResult(data=case["dispute"], usable=True),
                ),
            )

    async def fake_plan(state, settings, **kwargs):
        p = {"version": 1, "revision_reason": "Unit fake", "steps": []}
        return {"plan": p, "plans": [p]}

    async def fake_execute(state, session):
        return {}

    def fake_verify(state):
        return {
            "rule_result": {
                "status": "satisfied",
                "strategy": "delivery",
                "missing": [],
                "contradictions": [],
                "explanation": "Unit fake",
            }
        }

    async def fake_decide(state, settings):
        return {"decision": {"decision": "fight", "rationale": "Unit fake", "confidence": 0.8}}

    async def fake_draft(state, settings):
        packet = Packet(
            dispute_id=case["dispute"]["dispute_id"],
            decision="fight",
            strategy="delivery",
            rationale="Unit fake",
            confidence=0.8,
            letter="Review [delivery_proof].",
            evidence=[
                PacketEvidence(
                    category="delivery_proof", facts="delivered", sources=[], text="Unit fake"
                )
            ],
        )
        return {"packet": packet.model_dump(mode="json")}

    async def fake_flush():
        flushes.append(True)

    async def fake_submit(*args):
        submitted.append(True)
        return {"status": "submitted"}

    for name, function in {
        "BrowserActor": FakeActor,
        "plan_evidence": fake_plan,
        "execute_plan": fake_execute,
        "verify_evidence": fake_verify,
        "explain_decision": fake_decide,
        "draft_packet": fake_draft,
        "flush_current": fake_flush,
        "submit_packet": fake_submit,
    }.items():
        monkeypatch.setattr("disputedesk.agent.graph." + name, function)
    graph = build_graph(
        settings, FakePool(), SimpleNamespace(), RunBudget(), checkpointer=InMemorySaver()
    )
    config = {"configurable": {"thread_id": "test-interrupt"}}
    state = await graph.ainvoke(
        {"thread_id": "test-interrupt", "dispute_id": case["dispute"]["dispute_id"]}, config
    )
    assert state["__interrupt__"] and state["status"] == "awaiting_approval"
    assert not submitted and len(flushes) >= 9
    response = issue_approval(state, settings, action="reject")
    final = await graph.ainvoke(Command(resume=response), config)
    assert final["status"] == "rejected_by_merchant" and not submitted


@pytest.mark.postgres
async def test_postgres_interrupt_survives_new_pool_and_graph():
    """Real checkpoint persistence; synthetic packet, no model or browser calls."""
    from uuid import uuid4

    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from langgraph.graph import END, START, StateGraph

    from disputedesk.agent.approval import approval_node
    from disputedesk.agent.state import AgentState
    from disputedesk.db import init_db, open_pool
    from disputedesk.security.approval_token import packet_hash

    settings = Settings()
    await init_db(settings)
    thread = "unit-persistence-" + uuid4().hex
    config = {"configurable": {"thread_id": thread}}
    packet = Packet(
        dispute_id="D-unit",
        decision="accept",
        strategy="delivery",
        rationale="Synthetic checkpoint test",
        confidence=0.8,
        letter="We accept this dispute.",
        evidence=[],
    )

    def compile_graph(pool):
        builder = StateGraph(AgentState)
        builder.add_node("approval", lambda s: approval_node(s, settings))
        builder.add_edge(START, "approval")
        builder.add_edge("approval", END)
        return builder.compile(checkpointer=AsyncPostgresSaver(pool))

    async with open_pool(settings) as pool:
        paused = await compile_graph(pool).ainvoke(
            {
                "thread_id": thread,
                "status": "awaiting_approval",
                "packet": packet.model_dump(mode="json"),
                "packet_sha256": packet_hash(packet),
                "decision": {"decision": "accept"},
            },
            config,
        )
        assert paused["__interrupt__"]
    async with open_pool(settings) as pool:
        graph = compile_graph(pool)
        stored = await graph.aget_state(config)
        response = issue_approval(stored.values, settings)
        resolved = await graph.ainvoke(Command(resume=response), config)
        assert resolved["status"] == "approved"


async def test_budget_exhaustion_records_case_and_never_reaches_approval(monkeypatch):
    """Unit fakes: the replanner hits a resource cap; the run ends cleanly at `record`."""
    from disputedesk.security.limits import BudgetExceeded

    case = generate()["dev"][0]
    settings = Settings(_env_file=None, memory="off")  # Unit fakes: no memory DB.
    visited, approvals, submitted = [], [], []

    class FakeActor:
        def __init__(self, *args, **kwargs):
            pass

        async def run(self, *args, **kwargs):
            return ActorResult(
                success=True,
                actions=1,
                evidence=ExtractionResult(
                    key=K.DISPUTE,
                    source_url="http://localhost:8103/disputes/D-0001",
                    grounding=GroundingResult(data=case["dispute"], usable=True),
                ),
            )

    async def fake_plan(state, settings, revise=False):
        visited.append("replan" if revise else "plan")
        if revise:
            raise BudgetExceeded("Run LLM-call limit reached")
        p = {"version": 1, "revision_reason": "Unit fake", "steps": []}
        return {"plan": p, "plans": [p], "replans": 0}

    async def fake_execute(state, session):
        return {}

    def fake_verify(state):
        return {
            "rule_result": {
                "status": "missing",
                "strategy": "compelling_evidence",
                "missing": ["prior_transactions"],
                "contradictions": [],
                "explanation": "Unit fake",
            }
        }

    async def fail(*args, **kwargs):
        raise AssertionError("must not run after budget exhaustion")

    def fake_approval(state, settings):
        approvals.append(True)
        return {}

    async def fake_submit(*args):
        submitted.append(True)
        return {"status": "submitted"}

    async def fake_flush():
        pass

    for name, function in {
        "BrowserActor": FakeActor,
        "plan_evidence": fake_plan,
        "execute_plan": fake_execute,
        "verify_evidence": fake_verify,
        "explain_decision": fail,
        "draft_packet": fail,
        "approval_node": fake_approval,
        "submit_packet": fake_submit,
        "flush_current": fake_flush,
    }.items():
        monkeypatch.setattr("disputedesk.agent.graph." + name, function)
    graph = build_graph(
        settings, FakePool(), SimpleNamespace(), RunBudget(), checkpointer=InMemorySaver()
    )
    state = await graph.ainvoke(
        {"thread_id": "test-budget", "dispute_id": case["dispute"]["dispute_id"]},
        config={"configurable": {"thread_id": "test-budget"}},
    )
    assert visited == ["plan", "replan"]
    assert state["status"] == "budget_exhausted"
    assert not approvals and not submitted
    assert "__interrupt__" not in state


async def test_stalled_verdict_goes_to_decide_without_another_replan(monkeypatch):
    """Unit fakes: an unchanged unsatisfiable verdict routes to decide, not replan."""
    case = generate()["dev"][0]
    settings = Settings(_env_file=None, memory="off")  # Unit fakes: no memory DB.
    visited = []

    class FakeActor:
        def __init__(self, *args, **kwargs):
            pass

        async def run(self, *args, **kwargs):
            return ActorResult(
                success=True,
                actions=1,
                evidence=ExtractionResult(
                    key=K.DISPUTE,
                    source_url="http://localhost:8103/disputes/D-0001",
                    grounding=GroundingResult(data=case["dispute"], usable=True),
                ),
            )

    async def fake_plan(state, settings, revise=False):
        visited.append("replan" if revise else "plan")
        p = {"version": len(visited), "revision_reason": "Unit fake", "steps": []}
        return {"plan": p, "plans": [p], "replans": state.get("replans", 0) + int(revise)}

    async def fake_execute(state, session):
        return {}

    def fake_verify(state):
        visited.append("verify")
        result = {
            "status": "unsatisfiable",
            "strategy": "compelling_evidence",
            "missing": [],
            "contradictions": ["Unit fake"],
            "explanation": "Unit fake",
        }
        return {"rule_result": result, "feedback": "Unit fake", "stalled": "rule_result" in state}

    async def stop_at_decide(state, settings):
        visited.append("decide")
        raise RuntimeError("stop here")

    async def fake_flush():
        pass

    for name, function in {
        "BrowserActor": FakeActor,
        "plan_evidence": fake_plan,
        "execute_plan": fake_execute,
        "verify_evidence": fake_verify,
        "explain_decision": stop_at_decide,
        "flush_current": fake_flush,
    }.items():
        monkeypatch.setattr("disputedesk.agent.graph." + name, function)
    graph = build_graph(
        settings, FakePool(), SimpleNamespace(), RunBudget(), checkpointer=InMemorySaver()
    )
    with pytest.raises(RuntimeError, match="stop here"):
        await graph.ainvoke(
            {"thread_id": "test-stall", "dispute_id": case["dispute"]["dispute_id"]},
            config={"configurable": {"thread_id": "test-stall"}},
        )
    assert visited == ["plan", "verify", "replan", "verify", "decide"]
