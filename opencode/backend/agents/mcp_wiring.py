"""ADK ↔ MCP wiring: connects agents to FastMCP servers over stdio via McpToolset."""
from __future__ import annotations

import os
import sys

from config import BACKEND_DIR, settings
from workspaces import active_accounting_csv_dir, active_data_dir, current_workspace

# Tool allow-lists exposed to agents. `approve_and_dispatch` and `reject_queued_message`
# are intentionally NEVER exposed to any agent — only the supplier's approval endpoint
# can call them (strict Human-in-the-Loop guardrail).
AGENT_COMMS_TOOLS = ["fetch_buyer_replies", "queue_outbound_message", "fetch_outbox"]
AGENT_ACCOUNTING_TOOLS = ["sync_sales_invoices", "fetch_ledger_summary"]


def _subprocess_env() -> dict[str, str]:
    """Environment for stdio MCP subprocesses — pinned to the caller's workspace data dir."""
    env = dict(os.environ)
    ws = current_workspace()
    workspace_id = ws.id if ws is not None else "global"
    env.update({
        # The MCP subprocess resolves its comms/accounting stores inside the workspace folder.
        "PAYGUARD_DATA_DIR": str(active_data_dir()),
        "PAYGUARD_ACCOUNTING_CSV_DIR": str(active_accounting_csv_dir()),
        "PAYGUARD_WORKSPACE_ID": workspace_id,
        "PAYGUARD_AI_MODE": "offline",  # MCP servers never call an LLM themselves
        "PYTHONPATH": str(BACKEND_DIR) + os.pathsep + env.get("PYTHONPATH", ""),
        "PYTHONUTF8": "1",
        "PYTHONUNBUFFERED": "1",
    })
    return env


def comms_toolset(tool_filter: list[str] | None = None, timeout: float = 45.0):
    """McpToolset connected to `mcp_servers.comms_mcp` over stdio (filtered to safe tools)."""
    from google.adk.tools.mcp_tool import McpToolset, StdioConnectionParams
    from mcp.client.stdio import StdioServerParameters

    return McpToolset(
        connection_params=StdioConnectionParams(
            server_params=StdioServerParameters(
                command=sys.executable,
                args=["-m", "mcp_servers.comms_mcp"],
                env=_subprocess_env(),
                cwd=str(BACKEND_DIR),
            ),
            timeout=timeout,
        ),
        tool_filter=list(tool_filter or AGENT_COMMS_TOOLS),
    )


def accounting_toolset(tool_filter: list[str] | None = None, timeout: float = 45.0):
    """McpToolset connected to `mcp_servers.accounting_mcp` over stdio."""
    from google.adk.tools.mcp_tool import McpToolset, StdioConnectionParams
    from mcp.client.stdio import StdioServerParameters

    return McpToolset(
        connection_params=StdioConnectionParams(
            server_params=StdioServerParameters(
                command=sys.executable,
                args=["-m", "mcp_servers.accounting_mcp"],
                env=_subprocess_env(),
                cwd=str(BACKEND_DIR),
            ),
            timeout=timeout,
        ),
        tool_filter=list(tool_filter or AGENT_ACCOUNTING_TOOLS),
    )
