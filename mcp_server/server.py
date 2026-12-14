"""Official Model Context Protocol (MCP) server exposing read-only PostgreSQL HR/IT tools."""

from __future__ import annotations

import logging
import sys
from typing import Any

from mcp.server.fastmcp import FastMCP

from mcp_server.db import (
    query_department_summary,
    query_employee_it_assets,
    query_employee_leave_balance,
    query_employee_work_profile,
)

# Log strictly to stderr so stdout remains clean for JSON-RPC MCP stdio frames.
logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("hr_it_mcp_server")

mcp = FastMCP("hr-it-helpdesk-postgres")


@mcp.tool()
def get_employee_leave_balance(employee_id: str) -> dict[str, Any]:
    """Look up an employee's remaining annual leave days, sick leave balance, and recent leave requests.

    Args:
        employee_id: Corporate employee ID such as E101, E102, or E103.
    """
    logger.info("MCP tool get_employee_leave_balance called for %s", employee_id)
    try:
        return query_employee_leave_balance(employee_id)
    except ValueError as exc:
        return {"found": False, "error": str(exc)}
    except Exception as exc:  # pragma: no cover - surfaced gracefully to MCP client
        logger.exception("Database error in get_employee_leave_balance")
        return {"found": False, "error": f"Database query failed: {exc}"}


@mcp.tool()
def get_employee_it_assets(employee_id: str) -> dict[str, Any]:
    """Look up an employee's assigned corporate laptop, OS version, MFA, VPN, and disk encryption status.

    Args:
        employee_id: Corporate employee ID such as E101, E102, or E103.
    """
    logger.info("MCP tool get_employee_it_assets called for %s", employee_id)
    try:
        return query_employee_it_assets(employee_id)
    except ValueError as exc:
        return {"found": False, "error": str(exc)}
    except Exception as exc:  # pragma: no cover
        logger.exception("Database error in get_employee_it_assets")
        return {"found": False, "error": f"Database query failed: {exc}"}


@mcp.tool()
def get_employee_work_profile(employee_id: str) -> dict[str, Any]:
    """Look up non-sensitive work profile (department, role, office location, WFH eligibility, hire date).

    Sensitive PII (personal email, phone, SSN, home address, salary) is never exposed.

    Args:
        employee_id: Corporate employee ID such as E101, E102, or E103.
    """
    logger.info("MCP tool get_employee_work_profile called for %s", employee_id)
    try:
        return query_employee_work_profile(employee_id)
    except ValueError as exc:
        return {"found": False, "error": str(exc)}
    except Exception as exc:  # pragma: no cover
        logger.exception("Database error in get_employee_work_profile")
        return {"found": False, "error": f"Database query failed: {exc}"}


@mcp.tool()
def get_department_summary() -> list[dict[str, Any]]:
    """Return aggregate department headcount, WFH eligibility counts, and average leave balance."""
    logger.info("MCP tool get_department_summary called")
    try:
        return query_department_summary()
    except Exception as exc:  # pragma: no cover
        logger.exception("Database error in get_department_summary")
        return [{"error": f"Database query failed: {exc}"}]


@mcp.resource("postgres://helpdesk/schema")
def describe_helpdesk_schema() -> str:
    """Describe the least-privilege schema exposed by this MCP server."""
    return (
        "Read-only HR & IT Helpdesk PostgreSQL views:\n"
        "- employees(employee_id, name, department, role, work_location, manager_id, "
        "leave_balance, sick_leave_balance, wfh_eligible, hire_date)\n"
        "- it_assets(asset_id, employee_id, device_model, os_version, mfa_enabled, "
        "vpn_provisioned, disk_encrypted, assigned_date)\n"
        "- leave_requests(request_id, employee_id, leave_type, start_date, end_date, "
        "days_count, status)\n"
        "Restricted PII columns (personal_email, phone_number, ssn_national_id, "
        "home_address, salary_annual) are blocked at the query layer."
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
