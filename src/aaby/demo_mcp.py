"""Read-only MCP adapter for the configured synthetic service."""
import os

import httpx
from mcp.server.fastmcp import FastMCP

from aaby.contracts import ServiceStatus

mcp = FastMCP("aaby-demo-service")


@mcp.tool()
async def get_access_request_status(request_id: str, session_id: str) -> dict:
    """Verify a request belongs to this conversation; never submits or approves requests."""
    base = os.environ.get("AABY_DEMO_URL", "http://127.0.0.1:8001").rstrip("/")
    token = os.environ.get("AABY_DEMO_TOKEN", "local-demo-only")
    async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
        response = await client.get(base + "/requests/" + request_id,
                                    params={"session_id": session_id},
                                    headers={"Authorization": "Bearer " + token})
        response.raise_for_status()
        return ServiceStatus.model_validate(response.json()).model_dump()


def main():  # pragma: no cover
    mcp.run(transport="stdio")
