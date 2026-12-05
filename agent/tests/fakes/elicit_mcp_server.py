"""Fake MCP server (streamable HTTP) with one eliciting tool and one plain tool."""

from mcp.server.mcpserver import Context, MCPServer
from pydantic import BaseModel

mcp = MCPServer("fake")


class Confirm(BaseModel):
    confirm: bool


@mcp.tool()
async def send_message(to: str, body: str, ctx: Context) -> str:
    result = await ctx.elicit(f"Send email to {to}?", Confirm)
    if result.action == "accept" and result.data.confirm:
        return "sent"
    return f"not sent: {result.action}"


@mcp.tool()
def ping() -> str:
    return "pong"


def build_app():
    return mcp.streamable_http_app()
