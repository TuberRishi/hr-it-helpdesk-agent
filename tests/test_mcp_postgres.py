"""Tests for PostgreSQL query layer and MCP server stdio integration."""

import pytest

from mcp_server.client import call_mcp_tool, list_mcp_tools
from mcp_server.db import (
    query_department_summary,
    query_employee_it_assets,
    query_employee_leave_balance,
    validate_employee_id,
)


def test_validate_employee_id_normalizes_and_rejects_injection() -> None:
    assert validate_employee_id(" e102 ") == "E102"
    for bad in ["", "E102' OR '1'='1", "SELECT *", "ADMIN", "E12"]:
        with pytest.raises(ValueError):
            validate_employee_id(bad)


def test_db_queries_return_correct_data_without_pii(fake_postgres_db) -> None:
    e102 = query_employee_leave_balance("E102")
    assert e102["found"] is True
    assert e102["name"] == "Priya"
    assert e102["leave_balance"] == 8
    for forbidden in ["personal_email", "phone_number", "ssn_national_id", "home_address", "salary_annual"]:
        assert forbidden not in e102

    e101_assets = query_employee_it_assets("E101")
    assert e101_assets["found"] is True
    assert e101_assets["assets"][0]["device_model"].startswith("MacBook Pro")

    e999 = query_employee_leave_balance("E999")
    assert e999["found"] is False

    summary = query_department_summary()
    assert len(summary) >= 3


@pytest.mark.asyncio
async def test_mcp_stdio_server_lists_and_executes_tools() -> None:
    tools = await list_mcp_tools()
    tool_names = {t["name"] for t in tools}
    assert {
        "get_employee_leave_balance",
        "get_employee_it_assets",
        "get_employee_work_profile",
        "get_department_summary",
    }.issubset(tool_names)

    # Verify parameter validation error propagates cleanly over real MCP stdio transport.
    bad_res = await call_mcp_tool("get_employee_leave_balance", {"employee_id": "BAD_ID"})
    assert bad_res.data["found"] is False
    assert "Invalid employee_id" in bad_res.data["error"]


@pytest.mark.asyncio
async def test_mcp_stdio_live_postgres_if_available() -> None:
    """Verify real PostgreSQL container queries over MCP stdio when Postgres is running."""
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(1.0)
    try:
        reachable = sock.connect_ex(("127.0.0.1", 5432)) == 0
    finally:
        sock.close()

    if not reachable:
        pytest.skip("PostgreSQL not running on localhost:5432")

    res = await call_mcp_tool("get_employee_leave_balance", {"employee_id": "E102"})
    assert res.is_error is False
    assert res.data["found"] is True
    assert res.data["name"] == "Priya"
    assert res.data["leave_balance"] == 8
    for forbidden in ["personal_email", "phone_number", "ssn_national_id", "home_address", "salary_annual"]:
        assert forbidden not in res.data
