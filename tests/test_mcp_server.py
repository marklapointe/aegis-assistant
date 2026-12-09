"""The MCP server's authorization boundary, tested without the MCP SDK.

The handler registered by ``build_server`` cannot be imported without the SDK, so the
enforcement lives in ``authorize_tool_call`` and is tested directly. The handler is then
a thin caller of it, which keeps the security decision under test rather than the
transport.
"""
import pytest
from mcp_server.server import SENSITIVE, authorize_tool_call

from aegis.authz import AccessPolicy, User
from aegis.capability import mint_capability

policy = AccessPolicy.load()

SECRET = "capability-signing-secret"
APPROVAL = "out-of-band-approval-token"


def capability(user: User, secret: str = SECRET, ttl: int = 300) -> str:
    return mint_capability(user, policy, secret, ttl=ttl)


def env(**overrides) -> dict:
    base = {"AEGIS_CAPABILITY_SECRET": SECRET, "AEGIS_APPROVAL_TOKEN": APPROVAL}
    base.update(overrides)
    return base


# --- capability layer ---------------------------------------------------------

def test_missing_capability_secret_is_a_misconfiguration_not_a_pass():
    result = authorize_tool_call(
        "search_knowledge_base", capability(User("alice", {"employee"})), None,
        {"AEGIS_APPROVAL_TOKEN": APPROVAL},
    )
    assert result is not None
    assert "AEGIS_CAPABILITY_SECRET" in result["error"]


def test_missing_capability_token_is_refused():
    result = authorize_tool_call("search_knowledge_base", None, None, env())
    assert result is not None
    assert "authorization failed" in result["error"]


def test_capability_not_listing_the_tool_is_refused():
    # a support capability must not open an admin-only tool
    result = authorize_tool_call(
        "export_customer_data", capability(User("sam", {"support"})), APPROVAL, env()
    )
    assert result is not None
    assert "authorization failed" in result["error"]


def test_expired_capability_is_refused():
    result = authorize_tool_call(
        "create_support_ticket", capability(User("alice", {"employee"}), ttl=-1), None, env()
    )
    assert result is not None
    assert "expired" in result["error"]


# --- approval layer -----------------------------------------------------------
# The fail-open: with AEGIS_APPROVAL_TOKEN unset, `None != None` is False, so the old
# check let every sensitive tool through on a capability token alone.

@pytest.mark.parametrize("name", sorted(SENSITIVE))
def test_sensitive_tool_refused_when_approval_secret_is_unset(name):
    result = authorize_tool_call(name, capability(User("root", {"admin"})), None,
                                 {"AEGIS_CAPABILITY_SECRET": SECRET})
    assert result is not None, f"{name} ran with no approval secret configured"
    assert "AEGIS_APPROVAL_TOKEN" in result["error"]


@pytest.mark.parametrize("name", sorted(SENSITIVE))
def test_sensitive_tool_refused_when_approval_secret_is_empty(name):
    result = authorize_tool_call(name, capability(User("root", {"admin"})), "",
                                 env(AEGIS_APPROVAL_TOKEN=""))
    assert result is not None
    assert "AEGIS_APPROVAL_TOKEN" in result["error"]


@pytest.mark.parametrize("name", sorted(SENSITIVE))
def test_sensitive_tool_refused_when_approval_token_is_missing(name):
    result = authorize_tool_call(name, capability(User("root", {"admin"})), None, env())
    assert result is not None
    assert "approval required" in result["error"]


@pytest.mark.parametrize("name", sorted(SENSITIVE))
def test_sensitive_tool_refused_when_approval_token_is_wrong(name):
    result = authorize_tool_call(name, capability(User("root", {"admin"})), "not-the-token", env())
    assert result is not None
    assert "approval required" in result["error"]


@pytest.mark.parametrize("name", sorted(SENSITIVE))
def test_sensitive_tool_allowed_with_capability_and_matching_approval(name):
    result = authorize_tool_call(name, capability(User("root", {"admin"})), APPROVAL, env())
    assert result is None, f"{name} refused a correctly approved call: {result}"


# --- non-sensitive tools ------------------------------------------------------

def test_non_sensitive_tool_needs_no_approval():
    result = authorize_tool_call(
        "create_support_ticket", capability(User("alice", {"employee"})), None, env()
    )
    assert result is None


def test_mcp_server_imports_from_the_repo_root():
    # Why pythonpath includes ".": the MCP boundary is tested without the MCP SDK,
    # because build_server() defers the SDK import to run time.
    import mcp_server.server as server

    assert callable(server.authorize_tool_call)
