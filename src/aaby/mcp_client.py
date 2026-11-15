import json
import os
import sys
from contextlib import asynccontextmanager
from datetime import timedelta

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from aaby.errors import AgentError
from aaby.contracts import ServiceStatus


class MCPKnowledge:
    """The only allowed tool is read-only instruction search on our local MCP server."""

    def __init__(self, session: ClientSession):
        self.session = session

    async def search(self, query: str) -> list[dict]:
        result = await self.session.call_tool("search_instructions", {"query": query})
        if result.isError:
            raise AgentError("knowledge_unavailable")
        try:
            # FastMCP represents list results as one JSON text content block per item.
            documents = []
            for block in result.content:
                if block.type == "text":
                    value = json.loads(block.text)
                    documents.extend(value if isinstance(value, list) else [value])
            if any(not isinstance(d, dict) or not isinstance(d.get("id"), str)
                   or not isinstance(d.get("text"), str) for d in documents):
                raise ValueError("Invalid instruction")
            return documents
        except (ValueError, TypeError) as error:
            raise AgentError("knowledge_invalid_response") from error

    async def read(self, instruction_id: str) -> dict:
        result = await self.session.call_tool("read_instruction", {"instruction_id": instruction_id})
        if result.isError:
            raise AgentError("knowledge_unavailable")
        try:
            value = json.loads(next(block.text for block in result.content if block.type == "text"))
            if not isinstance(value.get("id"), str) or not isinstance(value.get("text"), str):
                raise ValueError("Invalid instruction")
            return value
        except (ValueError, TypeError, StopIteration, AttributeError) as error:
            raise AgentError("knowledge_invalid_response") from error


class MCPService:
    def __init__(self, session):
        self.session = session

    async def status(self, request_id, session_id):
        result = await self.session.call_tool("get_access_request_status", {
            "request_id": request_id, "session_id": session_id,
        })
        if result.isError:
            raise AgentError("service_unavailable")
        try:
            value = json.loads(next(block.text for block in result.content if block.type == "text"))
            status = ServiceStatus.model_validate(value)
            if status.request_id != request_id or status.session_id != session_id:
                raise ValueError("Mismatched service response")
            return status.model_dump()
        except (ValueError, TypeError, StopIteration) as error:
            raise AgentError("service_invalid_response") from error


@asynccontextmanager
async def connect_service():
    parameters = StdioServerParameters(
        command=sys.executable, args=["-c", "from aaby.demo_mcp import main; main()"],
        env={key: os.environ[key] for key in ("AABY_DEMO_URL", "AABY_DEMO_TOKEN") if key in os.environ},
    )
    async with stdio_client(parameters) as (read, write):
        async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=15)) as session:
            await session.initialize()
            yield MCPService(session)


@asynccontextmanager
async def connect_knowledge():
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-c", "from aaby.mcp_server import main; main()"],
    )
    async with stdio_client(parameters) as (read, write):
        async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=15)) as session:
            await session.initialize()
            yield MCPKnowledge(session)
