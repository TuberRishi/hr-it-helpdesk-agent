"""Read-only, least-privilege PostgreSQL queries for the HR & IT Helpdesk MCP server."""

from __future__ import annotations

import os
import re
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from typing import Any, Callable, Iterator

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

from guardrails.pii_redactor import sanitize_record

load_dotenv()

_EMPLOYEE_ID_RE = re.compile(r"^E\d{3,6}$")

# Optional connection factory override for isolated unit tests.
_CONNECTION_FACTORY: Callable[[], Any] | None = None


def set_connection_factory(factory: Callable[[], Any] | None) -> None:
    """Override the PostgreSQL connection factory (used by unit tests)."""
    global _CONNECTION_FACTORY
    _CONNECTION_FACTORY = factory


def get_database_url() -> str:
    """Resolve PostgreSQL connection URL from environment variables."""
    explicit = os.getenv("DATABASE_URL", "").strip()
    if explicit:
        return explicit

    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "helpdesk_db")
    user = os.getenv("POSTGRES_USER", "helpdesk_user")
    password = os.getenv("POSTGRES_PASSWORD", "helpdesk_password")
    return f"postgresql://{user}:{password}@{host}:{port}/{db}"


def validate_employee_id(employee_id: str) -> str:
    """Strictly validate employee IDs (e.g., E101) to prevent injection."""
    normalized = (employee_id or "").strip().upper()
    if not _EMPLOYEE_ID_RE.match(normalized):
        raise ValueError(
            f"Invalid employee_id '{employee_id}'. Expected format like E101 or E102."
        )
    return normalized


def _serialize_value(val: Any) -> Any:
    if isinstance(val, date):
        return val.isoformat()
    if isinstance(val, Decimal):
        return float(val)
    return val


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    converted = {k: _serialize_value(v) for k, v in row.items()}
    return sanitize_record(converted)


@contextmanager
def _get_readonly_connection() -> Iterator[Any]:
    if _CONNECTION_FACTORY is not None:
        conn = _CONNECTION_FACTORY()
        try:
            yield conn
        finally:
            conn.close()
        return

    conn = psycopg.connect(
        get_database_url(),
        row_factory=dict_row,
        connect_timeout=5,
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY;")
        conn.commit()
        yield conn
    finally:
        conn.close()


def query_employee_leave_balance(employee_id: str) -> dict[str, Any]:
    """Fetch an employee's leave balance and recent leave requests (no sensitive PII)."""
    emp_id = validate_employee_id(employee_id)
    with _get_readonly_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT employee_id, name, department, role, leave_balance, sick_leave_balance
                FROM employees
                WHERE employee_id = %s
                """,
                (emp_id,),
            )
            emp_row = cur.fetchone()
            if not emp_row:
                return {
                    "found": False,
                    "employee_id": emp_id,
                    "message": f"No employee record found for {emp_id}.",
                }

            cur.execute(
                """
                SELECT request_id, leave_type, start_date, end_date, days_count, status
                FROM leave_requests
                WHERE employee_id = %s
                ORDER BY start_date DESC
                LIMIT 5
                """,
                (emp_id,),
            )
            requests_rows = cur.fetchall()

    result = _serialize_row(dict(emp_row))
    result["found"] = True
    result["recent_leave_requests"] = [_serialize_row(dict(r)) for r in requests_rows]
    return result


def query_employee_it_assets(employee_id: str) -> dict[str, Any]:
    """Fetch assigned IT equipment and security compliance flags for an employee."""
    emp_id = validate_employee_id(employee_id)
    with _get_readonly_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT employee_id, name, department, role
                FROM employees
                WHERE employee_id = %s
                """,
                (emp_id,),
            )
            emp_row = cur.fetchone()
            if not emp_row:
                return {
                    "found": False,
                    "employee_id": emp_id,
                    "message": f"No employee record found for {emp_id}.",
                }

            cur.execute(
                """
                SELECT asset_id, device_model, os_version, mfa_enabled,
                       vpn_provisioned, disk_encrypted, assigned_date
                FROM it_assets
                WHERE employee_id = %s
                ORDER BY assigned_date DESC
                """,
                (emp_id,),
            )
            asset_rows = cur.fetchall()

    result = _serialize_row(dict(emp_row))
    result["found"] = True
    result["assets"] = [_serialize_row(dict(r)) for r in asset_rows]
    return result


def query_employee_work_profile(employee_id: str) -> dict[str, Any]:
    """Fetch non-sensitive HR/IT work profile (excludes personal email, phone, SSN, salary, address)."""
    emp_id = validate_employee_id(employee_id)
    with _get_readonly_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT employee_id, name, department, role, work_location,
                       manager_id, wfh_eligible, hire_date,
                       leave_balance, sick_leave_balance
                FROM employees
                WHERE employee_id = %s
                """,
                (emp_id,),
            )
            emp_row = cur.fetchone()

    if not emp_row:
        return {
            "found": False,
            "employee_id": emp_id,
            "message": f"No employee record found for {emp_id}.",
        }

    result = _serialize_row(dict(emp_row))
    result["found"] = True
    return result


def query_department_summary() -> list[dict[str, Any]]:
    """Return aggregate department-level headcount and WFH eligibility (zero PII)."""
    with _get_readonly_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT department,
                       COUNT(*) AS headcount,
                       SUM(CASE WHEN wfh_eligible THEN 1 ELSE 0 END) AS wfh_eligible_count,
                       ROUND(AVG(leave_balance), 1) AS avg_leave_balance
                FROM employees
                GROUP BY department
                ORDER BY department ASC
                """
            )
            rows = cur.fetchall()

    return [_serialize_row(dict(r)) for r in rows]
