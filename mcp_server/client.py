"""Async and sync MCP stdio client connecting the LangGraph agent to mcp_server.server."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)


@dataclass(frozen=True)
class MCPToolResult:
    """Structured result returned from an MCP tool invocation."""

    tool_name: str
    arguments: dict[str, Any]
    data: Any
    is_error: bool = False


def _server_params() -> StdioServerParameters:
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{_PROJECT_ROOT}{os.pathsep}{existing_pp}" if existing_pp else _PROJECT_ROOT
    )
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_server.server"],
        env=env,
    )


def _extract_payload(result: Any) -> Any:
    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        if isinstance(structured, dict) and "result" in structured and len(structured) == 1:
            return structured["result"]
        return structured

    texts: list[str] = []
    for item in getattr(result, "content", []) or []:
        text = getattr(item, "text", None)
        if text is not None:
            texts.append(text)
    if not texts:
        return {}
    if len(texts) == 1:
        try:
            return json.loads(texts[0])
        except json.JSONDecodeError:
            return texts[0]
    parsed: list[Any] = []
    for t in texts:
        try:
            parsed.append(json.loads(t))
        except json.JSONDecodeError:
            parsed.append(t)
    return parsed


async def list_mcp_tools() -> list[dict[str, str]]:
    """Spawn the MCP stdio server briefly and list its registered tools."""
    async with stdio_client(_server_params()) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            response = await session.list_tools()
            return [
                {"name": tool.name, "description": tool.description or ""}
                for tool in response.tools
            ]


async def call_mcp_tool(tool_name: str, arguments: dict[str, Any] | None = None) -> MCPToolResult:
    """Invoke a named tool on the PostgreSQL MCP server over stdio."""
    args = arguments or {}
    async with stdio_client(_server_params()) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            result = await session.call_tool(tool_name, arguments=args)
            payload = _extract_payload(result)
            return MCPToolResult(
                tool_name=tool_name,
                arguments=args,
                data=payload,
                is_error=bool(getattr(result, "isError", False)),
            )


def call_mcp_tool_sync(
    tool_name: str,
    arguments: dict[str, Any] | None = None,
) -> MCPToolResult:
    """Run ``call_mcp_tool`` safely from either sync code or an active event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(call_mcp_tool(tool_name, arguments))

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(asyncio.run, call_mcp_tool(tool_name, arguments))
        return future.result(timeout=30)
