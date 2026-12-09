"""Structured, append-only audit logging.

Every security-relevant decision — retrieval, guardrail hit, tool authorization,
approval, and tool execution — is recorded as a JSON line. This is the "logging
and monitoring" control and the evidence trail you walk an interviewer through.
"""
from __future__ import annotations

import json
import sys
import time
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class AuditEvent:
    event: str
    user: str
    detail: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)


class Event:
    """Every audit event name, in one place.

    A name is a value with a meaning: it is written into the JSON trail, read by
    operators and asserted by tests. Spelling one as a bare string at each call site is
    how a rename silently changes the trail.
    """
    REQUEST = "request"
    RETRIEVAL = "retrieval"
    GUARDRAIL_FLAG = "guardrail.flag"
    TOOL_UNKNOWN = "tool.unknown"
    TOOL_DENIED = "tool.denied"
    TOOL_ALLOWED = "tool.allowed"
    TOOL_APPROVAL = "tool.approval"
    TOOL_EXEC = "tool.exec"
    TOOL_BADARGS = "tool.badargs"


class AuditLog:
    def __init__(self, stream=None):
        self._stream = stream if stream is not None else sys.stderr
        self.events: list[AuditEvent] = []

    def record(self, event: str, user: str, **detail: Any) -> AuditEvent:
        ev = AuditEvent(event=event, user=user, detail=detail)
        self.events.append(ev)
        line = json.dumps({"ts": round(ev.ts, 3), "event": ev.event, "user": ev.user, **ev.detail})
        print(line, file=self._stream, flush=True)
        return ev

    def as_dicts(self) -> list[dict]:
        return [asdict(e) for e in self.events]
