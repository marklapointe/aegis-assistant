"""Human-in-the-loop approval gate for sensitive tool actions.

The ToolBroker ties authorization (authz), approval, execution, and audit
together so that no sensitive action runs without (a) the user holding the role
and (b) a human approving. The model can *request* a sensitive action but can
never cause it to execute on its own.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .audit import AuditLog, Event
from .authz import AccessPolicy, ToolDenied, User
from .config import settings
from .tools import REGISTRY


class Approver(Protocol):
    def __call__(self, user: User, tool: str, args: dict) -> bool: ...


def deny_all_approver(user: User, tool: str, args: dict) -> bool:  # NOSONAR -- signature fixed by the Approver protocol; the broker calls all three
    """Safe default for automated/offline runs: sensitive actions are not approved."""
    return False


def auto_approver(user: User, tool: str, args: dict) -> bool:  # NOSONAR -- signature fixed by the Approver protocol; the broker calls all three
    """For demos/tests only — approves everything. Never use in production."""
    return True


class ApprovalRequired(Exception):
    def __init__(self, tool: str):
        super().__init__(f"tool '{tool}' requires human approval")
        self.tool = tool


@dataclass
class ToolResult:
    tool: str
    ok: bool
    output: object = None
    error: str | None = None


class ToolBroker:
    def __init__(
        self,
        policy: AccessPolicy | None = None,
        audit: AuditLog | None = None,
        approver: Approver = deny_all_approver,
    ):
        self.policy = policy or AccessPolicy.load()
        self.audit = audit or AuditLog()
        self.approver = approver

    def execute(self, user: User, tool: str, args: dict) -> ToolResult:
        spec = REGISTRY.get(tool)
        if spec is None:
            self.audit.record(Event.TOOL_UNKNOWN, user.username, tool=tool)
            return ToolResult(tool, ok=False, error="unknown tool")

        # 1) Authorization — outside the LLM, default-deny.
        try:
            self.policy.authorize_tool(user, tool)
        except ToolDenied as e:
            self.audit.record(Event.TOOL_DENIED, user.username, tool=tool, reason=str(e))
            return ToolResult(tool, ok=False, error=str(e))
        # The decision is recorded both ways, so the trail shows an allow as clearly as
        # a denial; a trail that only records refusals cannot prove what ran.
        self.audit.record(Event.TOOL_ALLOWED, user.username, tool=tool)

        # 2) Human approval for sensitive actions.
        if settings.require_approval and self.policy.tool_requires_approval(tool):
            approved = self.approver(user, tool, args)
            self.audit.record(Event.TOOL_APPROVAL, user.username, tool=tool, approved=approved)
            if not approved:
                return ToolResult(tool, ok=False, error="approval required and not granted")

        # 3) Execute.
        try:
            output = spec.func(**args)
            self.audit.record(Event.TOOL_EXEC, user.username, tool=tool, args=args)
            return ToolResult(tool, ok=True, output=output)
        except TypeError as e:
            self.audit.record(Event.TOOL_BADARGS, user.username, tool=tool, error=str(e))
            return ToolResult(tool, ok=False, error=f"bad arguments: {e}")
