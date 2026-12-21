"""Persistent MCP Client bridge connecting LangGraph Agents to EduSim MCP Server."""
from __future__ import annotations

import json
import sys
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agents.config import REPO_ROOT


class EduSimMCPBridge:
    """Thin async wrapper over an active MCP ClientSession for EduSim-Agent."""

    def __init__(self, session: ClientSession):
        self._session = session

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        res = await self._session.call_tool(name, arguments or {})
        text_payload = res.content[0].text if res.content else "{}"
        try:
            return json.loads(text_payload)
        except json.JSONDecodeError:
            return {"raw_text": text_payload}

    async def read_resource(self, uri: str) -> dict[str, Any]:
        res = await self._session.read_resource(uri)
        text_payload = res.contents[0].text if res.contents else "{}"
        try:
            return json.loads(text_payload)
        except json.JSONDecodeError:
            return {"raw_text": text_payload}

    async def get_prompt(self, name: str, arguments: dict[str, str] | None = None) -> str:
        res = await self._session.get_prompt(name, arguments or {})
        if not res.messages:
            return ""
        content = res.messages[0].content
        return content.text if hasattr(content, "text") else str(content)

    async def list_tools(self) -> list[str]:
        res = await self._session.list_tools()
        return [t.name for t in res.tools]


@asynccontextmanager
async def open_edusim_mcp() -> AsyncIterator[EduSimMCPBridge]:
    """Spawn EduSim-Agent MCP Server over stdio and keep a single session open."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_server.server"],
        cwd=str(REPO_ROOT),
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield EduSimMCPBridge(session)
