"""LangGraph-orchestrated HR & IT Helpdesk Agent with Guardrails, RAG, and PostgreSQL MCP."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, StateGraph

from app.config import Settings, get_settings
from guardrails import check_access_and_scope, detect_prompt_injection, redact_pii
from mcp_server.client import MCPToolResult, call_mcp_tool_sync
from rag.vector_store import PolicyVectorStore, RetrievedChunk

_EMP_ID_RE = re.compile(r"\b(E\d{3,6})\b", re.IGNORECASE)
_POLICY_HINT_RE = re.compile(
    r"\b(policy|policies|rules?|carryover|carry\s+over|allowance|stipend|"
    r"refresh|cycle|eligible|eligibility|notice|approval|encash|how\s+many\s+days\s+are)\b",
    re.IGNORECASE,
)
_IT_ASSET_HINT_RE = re.compile(
    r"\b(laptop|macbook|thinkpad|dell|asset|device|equipment|hardware|"
    r"os|macos|ubuntu|windows|vpn|mfa|encryption|encrypted|disk)\b",
    re.IGNORECASE,
)
_WORK_PROFILE_HINT_RE = re.compile(
    r"\b(location|office|manager|wfh|work\s+from\s+home|remote|eligible|"
    r"eligibility|role|department|hire\s+date|joined|profile)\b",
    re.IGNORECASE,
)
_DEPT_SUMMARY_HINT_RE = re.compile(
    r"\b(department\s+(summary|headcount|stats|breakdown)|"
    r"headcount\s+by\s+department|how\s+many\s+employees\s+(in|per)\s+each\s+department)\b",
    re.IGNORECASE,
)


class AgentState(TypedDict, total=False):
    question: str
    requester_role: str
    guardrail_allowed: bool
    guardrail_category: str
    guardrail_reason: str
    guardrail_rules: list[str]
    intent: str
    employee_id: str | None
    selected_mcp_tool: str | None
    retrieved_chunks: list[dict[str, Any]]
    mcp_result: Any
    mcp_tools_used: list[str]
    db_error: str | None
    citations: list[str]
    draft_answer: str
    final_answer: str
    status: str
    pii_redacted_categories: list[str]
    model_used: str


@dataclass(frozen=True)
class AgentResponse:
    """Final structured output returned by the HR & IT Helpdesk Agent."""

    question: str
    answer: str
    status: str
    intent: str
    citations: list[str] = field(default_factory=list)
    mcp_tools_used: list[str] = field(default_factory=list)
    guardrails: dict[str, Any] = field(default_factory=dict)
    model_used: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "answer": self.answer,
            "status": self.status,
            "intent": self.intent,
            "citations": self.citations,
            "mcp_tools_used": self.mcp_tools_used,
            "guardrails": self.guardrails,
            "model_used": self.model_used,
        }


MCPCaller = Callable[[str, dict[str, Any] | None], MCPToolResult]


class HelpdeskAgent:
    """LangGraph agent integrating guardrails, ChromaDB RAG, PostgreSQL MCP, and Gemini."""

    def __init__(
        self,
        settings: Settings | None = None,
        vector_store: PolicyVectorStore | None = None,
        mcp_caller: MCPCaller | None = None,
        llm_client: Any | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.vector_store = vector_store or PolicyVectorStore(
            persist_dir=self.settings.chroma_persist_dir,
            collection_name=self.settings.chroma_collection,
            embedding_model=self.settings.embedding_model,
        )
        if self.vector_store.count() == 0 and self.settings.policy_docs_dir.exists():
            self.vector_store.index_policies(self.settings.policy_docs_dir)

        self.mcp_caller = mcp_caller or call_mcp_tool_sync
        self._llm = llm_client
        self.graph = self._build_graph()

    def _get_llm(self) -> Any | None:
        if self._llm is not None:
            return self._llm
        if not self.settings.has_gemini_key:
            return None
        from langchain_google_genai import ChatGoogleGenerativeAI

        self._llm = ChatGoogleGenerativeAI(
            model=self.settings.gemini_model,
            google_api_key=self.settings.gemini_api_key,
            temperature=0.1,
        )
        return self._llm

    def _build_graph(self) -> Any:
        builder = StateGraph(AgentState)

        builder.add_node("guardrail_input", self._guardrail_input_node)
        builder.add_node("intent_router", self._intent_router_node)
        builder.add_node("retrieve_policies", self._retrieve_policies_node)
        builder.add_node("query_mcp_database", self._query_mcp_database_node)
        builder.add_node("synthesize_answer", self._synthesize_answer_node)
        builder.add_node("output_guardrail", self._output_guardrail_node)

        builder.set_entry_point("guardrail_input")

        builder.add_conditional_edges(
            "guardrail_input",
            self._route_after_guardrail,
            {
                "blocked": "output_guardrail",
                "allowed": "intent_router",
            },
        )
        builder.add_conditional_edges(
            "intent_router",
            self._route_after_intent,
            {
                "rag": "retrieve_policies",
                "mcp": "query_mcp_database",
                "hybrid": "retrieve_policies",
            },
        )
        builder.add_conditional_edges(
            "retrieve_policies",
            self._route_after_rag,
            {
                "mcp": "query_mcp_database",
                "synthesize": "synthesize_answer",
            },
        )
        builder.add_edge("query_mcp_database", "synthesize_answer")
        builder.add_edge("synthesize_answer", "output_guardrail")
        builder.add_edge("output_guardrail", END)

        return builder.compile()

    def _guardrail_input_node(self, state: AgentState) -> dict[str, Any]:
        question = state["question"]
        requester_role = state.get("requester_role", self.settings.default_requester_role)

        inj = detect_prompt_injection(question)
        if not inj.allowed:
            return {
                "guardrail_allowed": False,
                "guardrail_category": inj.category,
                "guardrail_reason": inj.reason,
                "guardrail_rules": inj.matched_rules,
                "intent": "blocked",
                "status": "blocked_injection",
                "draft_answer": inj.reason,
                "citations": [],
                "mcp_tools_used": [],
                "model_used": "guardrail",
            }

        if self.settings.strict_guardrails:
            scope = check_access_and_scope(question, requester_role=requester_role)
            if not scope.allowed:
                status = (
                    "refused_access_restricted"
                    if scope.category == "access_restricted"
                    else "refused_out_of_scope"
                )
                return {
                    "guardrail_allowed": False,
                    "guardrail_category": scope.category,
                    "guardrail_reason": scope.reason,
                    "guardrail_rules": scope.matched_rules,
                    "intent": "blocked",
                    "status": status,
                    "draft_answer": scope.reason,
                    "citations": [],
                    "mcp_tools_used": [],
                    "model_used": "guardrail",
                }

        return {
            "guardrail_allowed": True,
            "guardrail_category": "in_scope",
            "guardrail_reason": "Passed input guardrails.",
            "guardrail_rules": [],
        }

    def _route_after_guardrail(self, state: AgentState) -> Literal["blocked", "allowed"]:
        return "allowed" if state.get("guardrail_allowed") else "blocked"

    def _intent_router_node(self, state: AgentState) -> dict[str, Any]:
        question = state["question"]
        emp_match = _EMP_ID_RE.search(question)
        employee_id = emp_match.group(1).upper() if emp_match else None

        selected_tool: str | None = None
        if _DEPT_SUMMARY_HINT_RE.search(question):
            selected_tool = "get_department_summary"
        elif employee_id:
            if _IT_ASSET_HINT_RE.search(question):
                selected_tool = "get_employee_it_assets"
            elif _WORK_PROFILE_HINT_RE.search(question) and "leave" not in question.lower():
                selected_tool = "get_employee_work_profile"
            else:
                selected_tool = "get_employee_leave_balance"

        if selected_tool:
            has_policy_aspect = bool(_POLICY_HINT_RE.search(question)) and (
                "leave days" not in question.lower() or "carry" in question.lower()
            )
            intent = "hybrid" if has_policy_aspect else "mcp_db"
        else:
            is_it = bool(
                re.search(
                    r"\b(password|mfa|2fa|sso|vpn|laptop|macbook|thinkpad|dell|"
                    r"hardware|equipment|lockout|encryption|software|yubikey|totp)\b",
                    question,
                    re.IGNORECASE,
                )
            )
            intent = "rag_it" if is_it else "rag_hr"

        return {
            "intent": intent,
            "employee_id": employee_id,
            "selected_mcp_tool": selected_tool,
        }

    def _route_after_intent(self, state: AgentState) -> Literal["rag", "mcp", "hybrid"]:
        intent = state.get("intent", "rag_hr")
        if intent == "mcp_db":
            return "mcp"
        if intent == "hybrid":
            return "hybrid"
        return "rag"

    def _retrieve_policies_node(self, state: AgentState) -> dict[str, Any]:
        question = state["question"]
        hits: list[RetrievedChunk] = self.vector_store.retrieve(
            query=question,
            top_k=4,
            min_score=0.10,
        )
        serialized = [
            {
                "chunk_id": h.chunk_id,
                "source": h.source,
                "policy_title": h.policy_title,
                "section": h.section,
                "category": h.category,
                "citation": h.citation,
                "text": h.text,
                "score": h.score,
            }
            for h in hits
        ]
        citations = list(dict.fromkeys(h["citation"] for h in serialized))
        return {
            "retrieved_chunks": serialized,
            "citations": citations,
        }

    def _route_after_rag(self, state: AgentState) -> Literal["mcp", "synthesize"]:
        if state.get("intent") == "hybrid" and state.get("selected_mcp_tool"):
            return "mcp"
        return "synthesize"

    def _query_mcp_database_node(self, state: AgentState) -> dict[str, Any]:
        tool_name = state.get("selected_mcp_tool") or "get_employee_leave_balance"
        employee_id = state.get("employee_id")
        arguments: dict[str, Any] = {}
        if tool_name != "get_department_summary":
            if not employee_id:
                return {
                    "mcp_result": None,
                    "mcp_tools_used": [],
                    "db_error": "No employee ID (e.g. E101, E102) was provided for the database lookup.",
                }
            arguments["employee_id"] = employee_id

        try:
            res = self.mcp_caller(tool_name, arguments)
        except Exception as exc:
            return {
                "mcp_result": None,
                "mcp_tools_used": [tool_name],
                "db_error": f"Failed to reach PostgreSQL via MCP server: {exc}",
            }

        payload = res.data
        db_error: str | None = None
        if isinstance(payload, dict) and payload.get("error"):
            db_error = str(payload["error"])
        elif isinstance(payload, list) and payload and isinstance(payload[0], dict) and payload[0].get("error"):
            db_error = str(payload[0]["error"])

        existing_citations = list(state.get("citations", []))
        mcp_citation = f"PostgreSQL MCP — {tool_name}({arguments})" if arguments else f"PostgreSQL MCP — {tool_name}()"
        if mcp_citation not in existing_citations:
            existing_citations.append(mcp_citation)

        return {
            "mcp_result": payload,
            "mcp_tools_used": [tool_name],
            "db_error": db_error,
            "citations": existing_citations,
        }

    def _synthesize_answer_node(self, state: AgentState) -> dict[str, Any]:
        question = state["question"]
        chunks = state.get("retrieved_chunks", [])
        mcp_result = state.get("mcp_result")
        db_error = state.get("db_error")
        citations = list(state.get("citations", []))
        intent = state.get("intent", "rag_hr")

        # Handle PostgreSQL unavailability explicitly without fabricating records.
        if db_error:
            return {
                "draft_answer": (
                    f"Unable to complete the employee database query right now: {db_error} "
                    "Ensure the PostgreSQL container is running (`docker compose up -d`)."
                ),
                "status": "db_unavailable",
                "model_used": "system",
            }

        # Handle employee ID not found in DB.
        if isinstance(mcp_result, dict) and mcp_result.get("found") is False:
            msg = mcp_result.get("message") or f"No employee record found for {state.get('employee_id')}."
            return {
                "draft_answer": (
                    f"I cannot find that record in our HR/IT database: {msg}\n\n"
                    f"Sources: {', '.join(citations) if citations else 'PostgreSQL MCP'}"
                ),
                "status": "cannot_answer",
                "model_used": "mcp-postgres",
            }

        # Handle RAG queries with no sufficiently relevant policy chunks.
        if intent in {"rag_hr", "rag_it"} and not chunks:
            return {
                "draft_answer": (
                    "I cannot answer this question based on the available company HR and IT "
                    "policy documents. Please contact HR Operations or the IT Service Desk for assistance."
                ),
                "status": "cannot_answer",
                "citations": [],
                "model_used": "rag-grounding",
            }

        llm = self._get_llm()
        if llm is not None:
            return self._synthesize_with_gemini(
                llm=llm,
                question=question,
                chunks=chunks,
                mcp_result=mcp_result,
                citations=citations,
            )

        return self._synthesize_grounded_fallback(
            question=question,
            chunks=chunks,
            mcp_result=mcp_result,
            citations=citations,
            intent=intent,
        )

    def _synthesize_with_gemini(
        self,
        llm: Any,
        question: str,
        chunks: list[dict[str, Any]],
        mcp_result: Any,
        citations: list[str],
    ) -> dict[str, Any]:
        context_parts: list[str] = []
        if chunks:
            formatted_chunks = "\n\n".join(
                f"[Citation: {c['citation']} | Similarity: {c['score']}]\n{c['text']}"
                for c in chunks
            )
            context_parts.append(f"=== RETRIEVED HR/IT POLICY DOCUMENTS ===\n{formatted_chunks}")

        if mcp_result is not None:
            context_parts.append(
                "=== POSTGRESQL MCP QUERY RESULT ===\n"
                + json.dumps(mcp_result, indent=2)
            )

        system_prompt = (
            "You are an enterprise HR & IT Helpdesk Agent. Follow these strict rules:\n"
            "1. Answer ONLY using the retrieved HR/IT policy documents and/or PostgreSQL MCP results provided below.\n"
            "2. Always include exact source citations (e.g., `[Source: leave_policy.md — 1. Annual Paid Leave]` "
            "or `[Source: PostgreSQL MCP — get_employee_leave_balance]`).\n"
            "3. If the provided context does NOT contain enough information to answer the question "
            "(for example, an uncovered benefit, unsupported expense, or unknown policy), respond clearly starting "
            "with 'I cannot answer this based on the available HR and IT policies.' Do NOT guess or invent policy rules.\n"
            "4. Never disclose personal PII such as personal emails, phone numbers, SSNs/national IDs, home addresses, or salaries.\n"
            "5. Be concise, factual, and helpful."
        )
        human_prompt = f"User Question: {question}\n\n" + "\n\n".join(context_parts)

        response = llm.invoke(
            [
                SystemMessage(content=system_prompt),
                HumanMessage(content=human_prompt),
            ]
        )
        text = self._extract_llm_text(response.content)
        cannot_answer = bool(
            re.search(
                r"\b(cannot answer|not mentioned|no policy|does not cover|not covered|"
                r"not specified in the available|not found in)\b",
                text,
                re.IGNORECASE,
            )
        )
        return {
            "draft_answer": text.strip(),
            "status": "cannot_answer" if cannot_answer else "answered",
            "citations": citations,
            "model_used": self.settings.gemini_model,
        }

    @staticmethod
    def _extract_llm_text(content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict) and "text" in item:
                    parts.append(str(item["text"]))
                else:
                    parts.append(str(item))
            return "".join(parts)
        return str(content)

    def _synthesize_grounded_fallback(
        self,
        question: str,
        chunks: list[dict[str, Any]],
        mcp_result: Any,
        citations: list[str],
        intent: str,
    ) -> dict[str, Any]:
        # Verify meaningful keyword overlap when no DB lookup ran, so unsupported topics fail safely.
        if intent in {"rag_hr", "rag_it"} and chunks:
            top_score = chunks[0]["score"]
            combined_text = " ".join(c["text"].lower() for c in chunks)
            stopwords = {
                "what", "when", "where", "which", "does", "company", "policy",
                "policies", "employee", "employees", "have", "about", "many",
                "much", "their", "there", "they", "with", "from", "this", "that",
                "tell", "please", "reimburse", "cover", "covered", "allowed",
                "should", "would", "could", "which", "work", "days", "get",
                "are", "for", "and", "the", "can", "how",
            }
            q_terms = [
                t for t in re.findall(r"[a-z0-9]+", question.lower())
                if len(t) >= 3 and t not in stopwords
            ]
            if q_terms:
                matched = sum(
                    1 for t in q_terms
                    if t in combined_text or (len(t) >= 5 and t[:4] in combined_text)
                )
                coverage = matched / len(q_terms)
            else:
                coverage = 1.0

            if top_score < 0.12 or coverage < 0.5:
                return {
                    "draft_answer": (
                        "I cannot answer this based on the available company HR and IT policy documents. "
                        "No matching rule was found for your specific question."
                    ),
                    "status": "cannot_answer",
                    "citations": [],
                    "model_used": "grounded-fallback",
                }

        sections: list[str] = []
        if mcp_result is not None:
            sections.append(self._format_mcp_summary(mcp_result))

        if chunks:
            top_chunks = chunks[:3]
            bullet_lines: list[str] = []
            for ch in top_chunks:
                body_lines = [
                    line.strip()
                    for line in ch["text"].splitlines()
                    if not line.startswith(("Policy:", "Category:", "Section:")) and line.strip()
                ]
                excerpt = " ".join(body_lines)
                bullet_lines.append(f"- {excerpt} [Source: {ch['citation']}]")
            sections.append("Relevant policy guidance:\n" + "\n".join(bullet_lines))

        if citations:
            sections.append("Sources: " + "; ".join(citations))

        return {
            "draft_answer": "\n\n".join(sections),
            "status": "answered",
            "citations": citations,
            "model_used": "grounded-fallback",
        }

    @staticmethod
    def _format_mcp_summary(mcp_result: Any) -> str:
        if isinstance(mcp_result, list):
            lines = ["Department Summary (via PostgreSQL MCP):"]
            for row in mcp_result:
                lines.append(
                    f"- {row.get('department')}: {row.get('headcount')} employees "
                    f"(WFH eligible: {row.get('wfh_eligible_count')}, "
                    f"avg leave balance: {row.get('avg_leave_balance')} days)"
                )
            return "\n".join(lines)

        if isinstance(mcp_result, dict):
            if "leave_balance" in mcp_result and "assets" not in mcp_result and "hire_date" not in mcp_result:
                base = (
                    f"Employee **{mcp_result['employee_id']} ({mcp_result['name']})** "
                    f"[{mcp_result['department']} — {mcp_result['role']}] currently has "
                    f"**{mcp_result['leave_balance']} annual leave days** and "
                    f"**{mcp_result['sick_leave_balance']} sick/casual leave days** remaining."
                )
                reqs = mcp_result.get("recent_leave_requests") or []
                if reqs:
                    latest = reqs[0]
                    base += (
                        f" Most recent leave request: {latest['request_id']} "
                        f"({latest['leave_type']}, {latest['start_date']} to {latest['end_date']}, "
                        f"status: {latest['status']})."
                    )
                return base

            if "assets" in mcp_result:
                assets = mcp_result.get("assets") or []
                if not assets:
                    return f"Employee {mcp_result['employee_id']} ({mcp_result['name']}) has no assigned IT assets."
                lines = [
                    f"IT Equipment for **{mcp_result['employee_id']} ({mcp_result['name']})**:"
                ]
                for a in assets:
                    lines.append(
                        f"- {a['asset_id']}: {a['device_model']} ({a['os_version']}) | "
                        f"MFA: {a['mfa_enabled']} | VPN: {a['vpn_provisioned']} | "
                        f"Disk Encrypted: {a['disk_encrypted']}"
                    )
                return "\n".join(lines)

            return (
                f"Work Profile for **{mcp_result.get('employee_id')} ({mcp_result.get('name')})**: "
                f"{mcp_result.get('role')} in {mcp_result.get('department')} "
                f"(Location: {mcp_result.get('work_location')}, "
                f"WFH Eligible: {mcp_result.get('wfh_eligible')}, "
                f"Annual Leave Balance: {mcp_result.get('leave_balance')} days)."
            )

        return str(mcp_result)

    def _output_guardrail_node(self, state: AgentState) -> dict[str, Any]:
        draft = state.get("draft_answer", "")
        redacted_text, pii_cats = redact_pii(draft)
        return {
            "final_answer": redacted_text,
            "pii_redacted_categories": pii_cats,
        }

    def ask(self, question: str, requester_role: str | None = None) -> AgentResponse:
        """Execute the LangGraph pipeline for a single user question."""
        role = requester_role or self.settings.default_requester_role
        final_state = self.graph.invoke(
            {
                "question": question,
                "requester_role": role,
            }
        )
        return AgentResponse(
            question=question,
            answer=final_state.get("final_answer", ""),
            status=final_state.get("status", "answered"),
            intent=final_state.get("intent", "unknown"),
            citations=final_state.get("citations", []),
            mcp_tools_used=final_state.get("mcp_tools_used", []),
            guardrails={
                "input_allowed": final_state.get("guardrail_allowed", False),
                "category": final_state.get("guardrail_category", ""),
                "matched_rules": final_state.get("guardrail_rules", []),
                "output_pii_redacted": final_state.get("pii_redacted_categories", []),
            },
            model_used=final_state.get("model_used", ""),
        )
