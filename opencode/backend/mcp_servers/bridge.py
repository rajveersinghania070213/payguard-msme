"""In-process FastMCP client helpers used by the backend services."""
from __future__ import annotations

from typing import Any


async def _call(server: Any, name: str, arguments: dict[str, Any] | None = None) -> Any:
    from fastmcp import Client

    async with Client(server) as client:
        result = await client.call_tool(name, arguments or {})
        data = getattr(result, "data", None)
        if data is not None:
            return data
        # Fallback: parse first text content block
        content = getattr(result, "content", None) or []
        if content and getattr(content[0], "text", None):
            import json

            try:
                return json.loads(content[0].text)
            except Exception:
                return {"text": content[0].text}
        return {}


async def comms_call(name: str, arguments: dict[str, Any] | None = None) -> Any:
    """Call a tool on the PayGuard comms MCP server in-process."""
    from mcp_servers.comms_mcp import mcp

    return await _call(mcp, name, arguments)


async def accounting_call(name: str, arguments: dict[str, Any] | None = None) -> Any:
    """Call a tool on the PayGuard accounting MCP server in-process."""
    from mcp_servers.accounting_mcp import mcp

    return await _call(mcp, name, arguments)
