"""JSON-safe checkpoint state; browser objects, pools and secrets stay outside it."""

from typing import TypedDict


class AgentState(TypedDict, total=False):
    thread_id: str
    dispute_id: str
    evidence: dict
    plans: list[dict]
    plan: dict
    replans: int
    feedback: str
    stalled: bool
    rule_result: dict
    decision: dict
    packet: dict
    packet_sha256: str
    approval: dict
    status: str
    confirmation: str
    prefs: dict
    lessons: list
    customer_history: dict | None
    budget: dict
    step_results: list[dict]
