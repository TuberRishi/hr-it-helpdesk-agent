"""PostgreSQL Model Context Protocol (MCP) server and client integration."""

from mcp_server.client import MCPToolResult, call_mcp_tool, call_mcp_tool_sync, list_mcp_tools
from mcp_server.db import (
    get_database_url,
    query_department_summary,
    query_employee_it_assets,
    query_employee_leave_balance,
    query_employee_work_profile,
    validate_employee_id,
)

__all__ = [
    "MCPToolResult",
    "call_mcp_tool",
    "call_mcp_tool_sync",
    "list_mcp_tools",
    "get_database_url",
    "validate_employee_id",
    "query_employee_leave_balance",
    "query_employee_it_assets",
    "query_employee_work_profile",
    "query_department_summary",
]
