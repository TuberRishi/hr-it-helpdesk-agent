"""Shared pytest fixtures for HR & IT Helpdesk Agent tests."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

import pytest
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings

from mcp_server import db as mcp_db

SYNTHETIC_EMPLOYEES: dict[str, dict[str, Any]] = {
    "E101": {
        "employee_id": "E101",
        "name": "Rahul",
        "department": "Engineering",
        "role": "Senior Backend Engineer",
        "work_location": "Bengaluru",
        "manager_id": "E104",
        "leave_balance": 12,
        "sick_leave_balance": 8,
        "wfh_eligible": True,
        "hire_date": "2023-03-15",
        "personal_email": "rahul.sharma.personal@example.com",
        "phone_number": "+91-98765-43210",
        "ssn_national_id": "ABCDE1234F",
        "home_address": "42 Indiranagar 12th Main, Bengaluru 560038",
        "salary_annual": 2400000,
    },
    "E102": {
        "employee_id": "E102",
        "name": "Priya",
        "department": "Product",
        "role": "Product Manager",
        "work_location": "Hyderabad",
        "manager_id": "E104",
        "leave_balance": 8,
        "sick_leave_balance": 9,
        "wfh_eligible": True,
        "hire_date": "2022-07-01",
        "personal_email": "priya.nair.home@example.com",
        "phone_number": "+91-91234-56789",
        "ssn_national_id": "FGHIJ5678K",
        "home_address": "18 Jubilee Hills Road No 5, Hyderabad 500033",
        "salary_annual": 2800000,
    },
    "E103": {
        "employee_id": "E103",
        "name": "Amit",
        "department": "IT Security",
        "role": "Systems Administrator",
        "work_location": "Pune",
        "manager_id": "E106",
        "leave_balance": 15,
        "sick_leave_balance": 10,
        "wfh_eligible": True,
        "hire_date": "2021-11-10",
        "personal_email": "amit.verma.private@example.com",
        "phone_number": "+91-99887-76655",
        "ssn_national_id": "KLMNO9012L",
        "home_address": "77 Koregaon Park Lane 4, Pune 411001",
        "salary_annual": 1950000,
    },
}

SYNTHETIC_ASSETS: dict[str, list[dict[str, Any]]] = {
    "E101": [
        {
            "asset_id": "AST-1001",
            "employee_id": "E101",
            "device_model": "MacBook Pro 16-inch (M3 Pro, 32GB)",
            "os_version": "macOS 15.2",
            "mfa_enabled": True,
            "vpn_provisioned": True,
            "disk_encrypted": True,
            "assigned_date": "2024-04-10",
        }
    ],
    "E102": [
        {
            "asset_id": "AST-1002",
            "employee_id": "E102",
            "device_model": "MacBook Air 14-inch (M3, 16GB)",
            "os_version": "macOS 15.2",
            "mfa_enabled": True,
            "vpn_provisioned": True,
            "disk_encrypted": True,
            "assigned_date": "2023-08-14",
        }
    ],
    "E103": [
        {
            "asset_id": "AST-1003",
            "employee_id": "E103",
            "device_model": "Lenovo ThinkPad X1 Carbon Gen 12 (32GB)",
            "os_version": "Ubuntu 24.04 LTS",
            "mfa_enabled": True,
            "vpn_provisioned": True,
            "disk_encrypted": True,
            "assigned_date": "2024-01-22",
        }
    ],
}

SYNTHETIC_LEAVE_REQUESTS: dict[str, list[dict[str, Any]]] = {
    "E101": [
        {
            "request_id": "LR-201",
            "leave_type": "Annual Paid Leave",
            "start_date": "2026-11-12",
            "end_date": "2026-11-13",
            "days_count": 2,
            "status": "Approved",
        }
    ],
    "E102": [
        {
            "request_id": "LR-202",
            "leave_type": "Annual Paid Leave",
            "start_date": "2026-12-24",
            "end_date": "2026-12-25",
            "days_count": 2,
            "status": "Pending",
        }
    ],
    "E103": [],
}


class _FakeCursor:
    def __init__(self) -> None:
        self._rows: list[dict[str, Any]] = []

    def __enter__(self) -> "_FakeCursor":
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> None:
        normalized = " ".join(sql.split()).lower()
        emp_id = params[0] if params else None

        if "from employees" in normalized and "group by department" in normalized:
            by_dept: dict[str, list[dict[str, Any]]] = {}
            for row in SYNTHETIC_EMPLOYEES.values():
                by_dept.setdefault(row["department"], []).append(row)
            self._rows = [
                {
                    "department": dept,
                    "headcount": len(items),
                    "wfh_eligible_count": sum(1 for i in items if i["wfh_eligible"]),
                    "avg_leave_balance": round(
                        sum(i["leave_balance"] for i in items) / len(items), 1
                    ),
                }
                for dept, items in sorted(by_dept.items())
            ]
        elif "from employees" in normalized and emp_id is not None:
            row = SYNTHETIC_EMPLOYEES.get(emp_id)
            if not row:
                self._rows = []
            else:
                # Honor exact SELECT columns so tests verify SQL-level projection too.
                select_part = normalized.split(" from ")[0].replace("select ", "")
                cols = [c.strip() for c in select_part.split(",")]
                self._rows = [{c: row[c] for c in cols}]
        elif "from leave_requests" in normalized and emp_id is not None:
            self._rows = list(SYNTHETIC_LEAVE_REQUESTS.get(emp_id, []))
        elif "from it_assets" in normalized and emp_id is not None:
            self._rows = list(SYNTHETIC_ASSETS.get(emp_id, []))
        else:
            self._rows = []

    def fetchone(self) -> dict[str, Any] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[dict[str, Any]]:
        return list(self._rows)


class _FakeConnection:
    def cursor(self) -> _FakeCursor:
        return _FakeCursor()

    def close(self) -> None:
        return None


class DeterministicTestEmbeddingFunction(EmbeddingFunction[Documents]):
    """Fast local bag-of-words + bigram hashing embedder for offline unit tests."""

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim

    @staticmethod
    def name() -> str:
        return "deterministic-test-hash"

    def get_config(self) -> dict[str, Any]:
        return {"dim": self.dim}

    @classmethod
    def build_from_config(cls, config: dict[str, Any]) -> "DeterministicTestEmbeddingFunction":
        return cls(dim=int(config.get("dim", 256)))

    def __call__(self, input: Documents) -> Embeddings:  # noqa: A002
        vectors: list[list[float]] = []
        for doc in input:
            vec = [0.0] * self.dim
            tokens = re.findall(r"[a-z0-9]+", doc.lower())
            features = list(tokens) + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
            for feat in features:
                digest = hashlib.sha256(feat.encode("utf-8")).digest()
                idx = int.from_bytes(digest[:4], "little") % self.dim
                sign = 1.0 if (digest[4] & 1) == 0 else -1.0
                vec[idx] += sign
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors


@pytest.fixture()
def fake_postgres_db():
    """Patch mcp_server.db connection factory to use synthetic in-memory PostgreSQL tables."""
    mcp_db.set_connection_factory(lambda: _FakeConnection())
    try:
        yield
    finally:
        mcp_db.set_connection_factory(None)
