"""Immutable, explicitly saved merchant reports. Reads never require a live session."""
import hashlib
import json
import re
from typing import Literal
from urllib.parse import quote
from uuid import uuid4

from fastapi import HTTPException, Response
from psycopg.types.json import Jsonb

from ..store_visit_writes import authorize
from . import conversation_reports as reports, report_files
from .customer_decisions import authorize_action
from .tools import MERCHANT_SPECS

Format = Literal["pdf", "docx", "json"]


def snapshot_scope(conn, session_id):
    permissions = {"reports.read"}
    actions = set()
    for row in conn.execute("""SELECT response_json->'tools_used' AS tools,
            response_json->'confirmations' AS confirmations, response_json->'read_views' AS views
            FROM ai_turns WHERE session_id=%s AND status='completed'""", (session_id,)):
        for name in row["tools"] or []:
            if name in MERCHANT_SPECS:
                permissions.update(MERCHANT_SPECS[name]["permissions"])
        if any(v.get("kind") == "get_own_store_operations" for v in row["views"] or []):
            permissions.add("stores.settings.read")
        actions.update(card["action"] for card in row["confirmations"] or [])
    return sorted(permissions), sorted(actions)


def check_scope(conn, account_id, store_id, permissions, actions):
    for permission in permissions:
        authorize(conn, account_id, store_id, permission)
    for action in actions:
        authorize_action(conn, account_id, store_id, action)


def file_response(file, fmt, *, inline=False):
    disposition = "inline" if inline else "attachment"
    return Response(bytes(file["content"]), media_type=report_files.MIME[fmt], headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(file['filename'], safe='')}",
        "Cache-Control":"private, no-store", "X-Content-Type-Options":"nosniff"})


def save(conn, session, account, store, name, material, permissions, actions, fmt, fallback):
    # Lock the source only for this explicit save. Manual deletion and expiry use the same row.
    record = conn.execute("""SELECT r.id FROM crm_ai_conversation_records r JOIN ai_sessions s
            ON s.id=r.source_session_id WHERE s.id=%s AND r.store_id=%s AND r.account_id=%s
            AND s.expires_at>now() FOR SHARE OF s,r""", (session,store,account)).fetchone()
    if not record:
        raise HTTPException(404, detail={"code":"AI_SESSION_NOT_FOUND"})
    check_scope(conn, account, store, permissions, actions)
    digest = hashlib.sha256(reports.snapshot_digest(name, material) +
                            json.dumps([permissions,actions]).encode()).digest()
    # Serialize generators across workers; uniqueness is also enforced by both database keys.
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (int.from_bytes(digest[:8],"big",signed=True),))
    row = conn.execute("""SELECT id,report_payload FROM crm_ai_saved_reports
        WHERE conversation_record_id=%s AND snapshot_digest=%s""",(record["id"],digest)).fetchone()
    if row:
        report_id, report = row["id"], row["report_payload"]
        file = conn.execute("SELECT filename,content FROM crm_ai_saved_report_files WHERE report_id=%s AND format=%s",
                            (report_id,fmt)).fetchone()
        if file:
            return file_response(file, fmt)
    else:
        report = reports.get_report(account,session,store,name,material,use_saved_evidence=fallback)
        report_id = uuid4()
        conn.execute("""INSERT INTO crm_ai_saved_reports(id,conversation_record_id,snapshot_digest,
            generation_revision,report_title,report_payload,required_permissions,required_actions)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",(report_id,record["id"],digest,reports.REPORT_REVISION,
            report["report_title"],Jsonb(report),permissions,actions))
    title = re.sub(r"[^가-힣a-zA-Z0-9 _.-]", "", report["report_title"]).strip(" .")[:70]
    store_name = re.sub(r"[^가-힣a-zA-Z0-9 _.-]", "", name).strip(" .")[:50]
    day = report["created_at"][:10].replace("-", "")
    filename = f"EatLog_{store_name}_{title}_{day}.{fmt}"
    content = report_files.render(report, fmt)
    conn.execute("INSERT INTO crm_ai_saved_report_files(report_id,format,filename,content) VALUES (%s,%s,%s,%s)",
                 (report_id,fmt,filename,content))
    return file_response({"filename":filename, "content":content}, fmt)
