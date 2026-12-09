"""Local MCP server exposing Meridian Dynamics business tools.

This wraps the same tool implementations the in-process app uses (src/aegis/tools.py)
and exposes them over the Model Context Protocol so that:
  * a real MCP client/agent can drive them, and
  * a scanner such as mcp-sentinel can enumerate and red-team them.

Least privilege is expressed through tool annotations (read-only vs. destructive)
and reinforced by the server refusing sensitive tools unless an approval token is
present. Authorization by *user role* still lives in the application broker; an MCP
server cannot see the end user's roles, which is itself a documented trust boundary
(see security/THREAT_MODEL.md).

Run:  python -m mcp_server.server   (requires the `mcp` SDK >= 2.3)
"""
from __future__ import annotations

import hmac
import os
import sys

# Make src/ importable when run as a script.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from aegis.capability import CapabilityError, verify_capability  # noqa: E402
from aegis.tools import REGISTRY  # noqa: E402

SENSITIVE = {"export_customer_data", "reset_user_password"}


def authorize_tool_call(name: str, capability_token: str | None,
                        approval_token: str | None, env) -> dict | None:
    """The MCP authorization boundary: capability first, then approval for sensitive tools.

    Returns ``{"error": ...}`` when the call must be refused, or ``None`` when it may run.
    Kept free of the MCP SDK so it can be tested directly.
    """
    secret = env.get("AEGIS_CAPABILITY_SECRET", "")
    if not secret:
        return {"error": "server misconfigured: AEGIS_CAPABILITY_SECRET is not set"}
    try:
        verify_capability(capability_token, name, secret)
    except CapabilityError as e:
        return {"error": f"authorization failed: {e}"}
    if name in SENSITIVE:
        expected = env.get("AEGIS_APPROVAL_TOKEN", "")
        if not expected:
            # Fail closed: an unset or empty approval secret is a misconfiguration, not
            # permission. Comparing None to None used to let every sensitive tool run.
            return {"error": "server misconfigured: AEGIS_APPROVAL_TOKEN is not set"}
        supplied = approval_token or ""
        if not hmac.compare_digest(supplied, expected):
            return {"error": "approval required: missing or invalid approval_token"}
    return None



def build_server():
    try:
        from mcp.server.mcpserver import MCPServer
        from mcp_types import ToolAnnotations
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("The `mcp` SDK (>=2.3) is required: pip install 'mcp>=2.3'") from e

    server = MCPServer("meridian-business-tools", version="0.1.0")

    def _register(spec):
        annotations = ToolAnnotations(
            readOnlyHint=spec.name in {"search_knowledge_base", "lookup_customer"},
            destructiveHint=spec.name in SENSITIVE,
        )

        @server.tool(name=spec.name, description=spec.description, annotations=annotations)
        def _handler(**kwargs):
            # M1 — per-user authorization at the MCP layer, plus approval for sensitive
            # tools. The decision lives in authorize_tool_call so it is tested directly.
            error = authorize_tool_call(
                spec.name,
                kwargs.pop("capability", None),
                kwargs.pop("approval_token", None),
                os.environ,
            )
            if error:
                return error
            return spec.func(**kwargs)

        return _handler

    for spec in REGISTRY.values():
        _register(spec)
    return server


def main() -> None:  # pragma: no cover - needs the SDK + a transport
    build_server().run()


if __name__ == "__main__":  # pragma: no cover
    main()
