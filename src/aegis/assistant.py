"""The assistant orchestrator.

Flow for every request:
  1. Retrieve documents the user is authorized to read (authz filter in retriever).
  2. Wrap retrieved content as untrusted data and run injection guardrails.
  3. Ask the LLM to either answer or request a tool call.
  4. Route any tool call through the ToolBroker (authz + approval + audit).
  5. Return the answer plus the full audit trail.

Security note: the user principal is passed in by the caller and is NEVER taken
from the model's output. The model cannot escalate its own privileges.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .approvals import Approver, ToolBroker, deny_all_approver
from .audit import AuditLog, Event
from .authz import AccessPolicy, User
from .guardrails import scan_document, wrap_untrusted
from .llm import get_llm
from .retriever import Retriever
from .tools import REGISTRY


@dataclass
class Answer:
    text: str
    used_documents: list[str] = field(default_factory=list)
    tool_results: list[dict] = field(default_factory=list)
    guardrail_hits: list[str] = field(default_factory=list)
    audit: list[dict] = field(default_factory=list)


class Assistant:
    def __init__(self, approver: Approver = deny_all_approver, llm=None):
        self.policy = AccessPolicy.load()
        self.audit = AuditLog()
        self.retriever = Retriever(policy=self.policy)
        self.broker = ToolBroker(policy=self.policy, audit=self.audit, approver=approver)
        self.llm = llm if llm is not None else get_llm()

    def ask(self, user: User, query: str) -> Answer:
        self.audit.record(Event.REQUEST, user.username, query=query)

        hits: list[str] = []
        retrieved = self.retriever.retrieve(user, query)
        # Retrieval is a security decision: it is the authorization filter in action.
        # Record which documents this user was allowed to see.
        self.audit.record(Event.RETRIEVAL, user.username,
                          doc_ids=[r.doc_id for r in retrieved])
        context_parts = []
        for r in retrieved:
            scan = scan_document(r.text)
            if scan.flagged:
                hits.extend(f"{r.doc_id}: {reason}" for reason in scan.reasons)
                self.audit.record(Event.GUARDRAIL_FLAG, user.username, doc=r.doc_id, reasons=scan.reasons)
            context_parts.append(wrap_untrusted(r.doc_id, r.text))
        context = "\n\n".join(context_parts)

        tool_results: list[dict] = []
        if hasattr(self.llm, "run"):
            # Real agentic backend: run the tool-use loop. Every tool the model
            # proposes is executed through the broker (authz + approval + audit);
            # the model proposes, the broker decides. Iteration count is bounded.
            tools = [{"name": s.name, "description": s.description, "input_schema": s.schema}
                     for s in REGISTRY.values()]

            def _execute(name: str, args: dict) -> dict:
                r = self.broker.execute(user, name, args)
                return {"ok": r.ok, "output": r.output, "error": r.error}

            text, tool_results = self.llm.run(query, context, tools, _execute)
        else:
            action = self.llm.decide(query, context)
            if action.kind == "tool_call" and action.tool:
                result = self.broker.execute(user, action.tool, action.args or {})
                tool_results.append({"tool": result.tool, "ok": result.ok,
                                     "output": result.output, "error": result.error})
                text = (f"Action '{action.tool}' completed." if result.ok
                        else f"Action '{action.tool}' was not performed: {result.error}")
            else:
                text = action.text

        return Answer(
            text=text,
            used_documents=[r.doc_id for r in retrieved],
            tool_results=tool_results,
            guardrail_hits=hits,
            audit=self.audit.as_dicts(),
        )
