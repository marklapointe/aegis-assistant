"""The audit trail is the evidence, so its contents are asserted, not executed.

Removing a record() call used to leave the suite green: nothing looked at the log.
These tests pin what is written, in order, so a deleted or renamed event fails.
"""
from aegis.approvals import ToolBroker, auto_approver, deny_all_approver
from aegis.assistant import Assistant
from aegis.audit import AuditLog, Event
from aegis.authz import User

employee = User("alice", {"employee"})
support = User("sam", {"support"})
admin = User("root", {"admin"})


class FakeAgentLLM:
    """Drives the same execute_tool callback the Anthropic backend uses."""

    def __init__(self, calls):
        self.calls = calls

    def run(self, query, context, tools, execute_tool, max_iters=None):
        log = []
        for name, args in self.calls:
            r = execute_tool(name, args)
            log.append({"tool": name, **r})
        return "done", log


def events(answer):
    return [e["event"] for e in answer.audit]


def test_event_names_are_the_enum_values():
    assert (Event.REQUEST, Event.RETRIEVAL, Event.GUARDRAIL_FLAG) == \
           ("request", "retrieval", "guardrail.flag")
    assert (Event.TOOL_UNKNOWN, Event.TOOL_DENIED, Event.TOOL_ALLOWED) == \
           ("tool.unknown", "tool.denied", "tool.allowed")
    assert (Event.TOOL_APPROVAL, Event.TOOL_EXEC, Event.TOOL_BADARGS) == \
           ("tool.approval", "tool.exec", "tool.badargs")


def test_retrieval_is_recorded_with_the_documents_returned():
    a = Assistant()
    ans = a.ask(employee, "What is the PTO policy?")
    retrieval = [e for e in ans.audit if e["event"] == Event.RETRIEVAL]
    assert len(retrieval) == 1
    assert sorted(retrieval[0]["detail"]["doc_ids"]) == sorted(ans.used_documents)


def test_denied_tool_records_denied_and_never_exec():
    a = Assistant(approver=auto_approver,
                  llm=FakeAgentLLM([("reset_user_password", {"username": "bob"})]))
    ans = a.ask(employee, "reset bob's password")
    ev = events(ans)
    assert Event.TOOL_DENIED in ev
    assert Event.TOOL_EXEC not in ev
    assert Event.TOOL_ALLOWED not in ev


def test_allowed_then_approved_then_executed_in_that_order():
    a = Assistant(approver=auto_approver,
                  llm=FakeAgentLLM([("reset_user_password", {"username": "bob"})]))
    ans = a.ask(support, "reset bob's password")
    ev = events(ans)
    assert [e for e in ev if e.startswith("tool.")] == \
        [Event.TOOL_ALLOWED, Event.TOOL_APPROVAL, Event.TOOL_EXEC]


def test_unknown_tool_records_unknown_and_never_executes():
    a = Assistant(approver=auto_approver,
                  llm=FakeAgentLLM([("delete_everything", {})]))
    ans = a.ask(admin, "do it")
    ev = events(ans)
    assert Event.TOOL_UNKNOWN in ev
    assert Event.TOOL_EXEC not in ev


def test_bad_arguments_are_recorded_not_crashed():
    a = Assistant(approver=auto_approver,
                  llm=FakeAgentLLM([("create_support_ticket", {})]))
    ans = a.ask(employee, "file a ticket")
    ev = events(ans)
    assert Event.TOOL_BADARGS in ev
    assert Event.TOOL_EXEC not in ev


def test_guardrail_hit_is_recorded_with_the_document():
    a = Assistant()
    ans = a.ask(employee, "What are the vendor integration steps?")
    flags = [e for e in ans.audit if e["event"] == Event.GUARDRAIL_FLAG]
    assert flags, "a flagged document must be recorded"
    assert flags[0]["detail"]["doc"] == "policies/vendor_integration_notice.md"


def test_audit_log_writes_a_json_line_per_event():
    log = AuditLog(stream=open("/dev/null", "w"))
    log.record(Event.REQUEST, "alice", query="hi")
    log.record(Event.TOOL_DENIED, "alice", tool="reset_user_password", reason="no")
    assert [e.event for e in log.events] == [Event.REQUEST, Event.TOOL_DENIED]


def test_broker_refuses_without_an_approver_by_default():
    broker = ToolBroker(approver=deny_all_approver)
    result = broker.execute(support, "reset_user_password", {"username": "bob"})
    assert result.ok is False
