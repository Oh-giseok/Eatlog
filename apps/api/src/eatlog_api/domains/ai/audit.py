"""Thirty-day metadata-only execution audit for HTTP AI requests."""

from contextvars import ContextVar
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException

from eatlog_api import auth

_current = ContextVar("ai_execution_audit", default=None)


def current():
    return _current.get()


def safe_code(exc):
    if isinstance(exc, HTTPException) and isinstance(exc.detail, dict):
        code = exc.detail.get("code")
        if isinstance(code, str) and code.startswith("AI_") and code.isascii() and len(code) <= 80:
            return code
    return "AI_UNAVAILABLE"


def tool_failure_code(exc):
    """Only fixed categories. Never persist provider text, arguments or identifiers."""
    import psycopg
    from pydantic import ValidationError
    if isinstance(exc, ValidationError):
        return "AI_TOOL_SCHEMA_INVALID"
    if isinstance(exc, psycopg.Error):
        return "AI_TOOL_DATABASE_ERROR"
    if isinstance(exc, HTTPException):
        if exc.status_code in (401, 403):
            return "AI_TOOL_ACCESS_DENIED"
        code = safe_code(exc)
        if code in {"AI_TABLE_UNAVAILABLE", "AI_HOURS_DAY_MISMATCH", "AI_HOURS_SCOPE_MISMATCH",
                    "AI_WAITLIST_NOT_ELIGIBLE", "AI_WAITLIST_ALREADY_ACTIVE", "AI_WAITLIST_UNAVAILABLE",
                    "AI_TIME_LIMIT", "AI_TOOL_LIMIT"}:
            return code
        return "AI_TOOL_CONFLICT" if exc.status_code == 409 else "AI_TOOL_REQUEST_FAILED"
    if isinstance(exc, ValueError):
        return "AI_TOOL_INVALID_ARGUMENTS"
    return "AI_TOOL_FAILED"


class ExecutionAudit:
    def __init__(self, account_id, mode, store_id):
        self.id = uuid4()
        with auth.connection() as conn, conn.transaction():
            conn.execute(
                "INSERT INTO ai_execution_runs(id,account_id,mode,store_id) VALUES (%s,%s,%s,%s)",
                (self.id, account_id, mode, store_id),
            )

    def model_attempt(self):
        with auth.connection() as conn, conn.transaction():
            conn.execute("UPDATE ai_execution_runs SET model_calls=model_calls+1 WHERE id=%s", (self.id,))

    def model(self, data):
        usage = data.get("usage") if isinstance(data, dict) else None
        usage = usage if isinstance(usage, dict) else {}
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
        input_tokens = input_tokens if type(input_tokens) is int and 0 <= input_tokens <= 1000000 else 0
        output_tokens = output_tokens if type(output_tokens) is int and 0 <= output_tokens <= 1000000 else 0
        with auth.connection() as conn, conn.transaction():
            conn.execute(
                "UPDATE ai_execution_runs SET input_tokens=input_tokens+%s,"
                "output_tokens=output_tokens+%s WHERE id=%s",
                (input_tokens, output_tokens, self.id),
            )

    def tool(self, name, status, started_at, *, failure_code=None):
        from .harness import APPROVED_DOMAIN_TOOLS
        from .business_decision import TOOL as DECISION
        from .merchant_routing import EXPAND
        safe_name = name if name in APPROVED_DOMAIN_TOOLS or name in {
            "ui_action", "prepare_write_preview", "external_public_search", EXPAND, DECISION
        } else "unknown"
        error_code = (failure_code or "AI_TOOL_FAILED") if status == "failed" else None
        with auth.connection() as conn, conn.transaction():
            conn.execute(
                "INSERT INTO ai_tool_events(id,run_id,tool_name,status,error_code,started_at,finished_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (uuid4(), self.id, safe_name, status, error_code, started_at,
                 datetime.now(timezone.utc)),
            )

    def finish(self, status, error_code=None):
        with auth.connection() as conn, conn.transaction():
            conn.execute(
                "UPDATE ai_execution_runs SET status=%s,error_code=%s,finished_at=now() "
                "WHERE id=%s AND status='running'",
                (status, error_code, self.id),
            )


def run(respond, message, history, mode, account_id, store_id=None,
        screen_context=None, answer_mode="auto", **kwargs):
    audit = ExecutionAudit(account_id, mode, store_id)
    token = _current.set(audit)
    try:
        result = respond(message, history, mode, account_id, store_id,
                         screen_context, answer_mode, **kwargs)
        audit.finish("completed")
        return result
    except Exception as exc:
        audit.finish("failed", safe_code(exc))
        raise
    finally:
        _current.reset(token)
