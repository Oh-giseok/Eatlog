"""Explicitly saved merchant reports, refreshed atomically on save. Reads never require a live session."""
from datetime import datetime, timezone
from decimal import Decimal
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
        if permission == "staff.owner":
            from ..store_staff import owner
            owner(conn, store_id, account_id)
        else:
            authorize(conn, account_id, store_id, permission)
    for action in actions:
        authorize_action(conn, account_id, store_id, action)


def replay_file_metadata(conn, card, account_id, store_id):
    authorize(conn, account_id, store_id, "reports.read")
    row = conn.execute("""SELECT f.filename,f.created_at,r.required_permissions,r.required_actions
        FROM crm_ai_saved_report_files f JOIN crm_ai_saved_reports r ON r.id=f.report_id
        JOIN crm_ai_conversation_records c ON c.id=r.conversation_record_id
        WHERE c.account_id=%s AND c.store_id=%s AND c.id=%s AND r.id=%s AND f.format=%s""",
        (account_id, store_id, card["record_id"], card["report_id"], card["format"])).fetchone()
    if not row:
        raise HTTPException(404, detail={"code": "AI_REPORT_NOT_FOUND"})
    check_scope(conn, account_id, store_id, row["required_permissions"], row["required_actions"])
    return {"filename": row["filename"], "created_at": row["created_at"].isoformat()}


def file_response(file, fmt, *, inline=False):
    disposition = "inline" if inline else "attachment"
    return Response(bytes(file["content"]), media_type=report_files.MIME[fmt], headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(file['filename'], safe='')}",
        "Cache-Control":"private, no-store", "X-Content-Type-Options":"nosniff"})


def analysis_digest(messages):
    # Hash stable source facts before evidence extraction and template transformations.
    # Neither raw messages nor private tool data are persisted here.
    source = [[m["role"], m["content"], str(m["created_at"]), m.get("read_views") or [],
               bool(m.get("confirmations"))] for m in messages]
    encoded = json.dumps(source, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(b"eatlog-analysis-v1\0" + encoded.encode()).digest()


def matching_report(conn, record_id, digest, messages, material):
    row = conn.execute("""SELECT id,generation_revision,required_permissions,required_actions
        FROM crm_ai_saved_reports WHERE conversation_record_id=%s AND snapshot_digest=%s""",
        (record_id,digest)).fetchone()
    if row:
        return row
    # Historical keys included the release identifier. Reconstruct them using
    # each candidate's own name and permission snapshot; never match by title.
    legacy = {}
    for candidate in conn.execute("""SELECT id,snapshot_digest,generation_revision,
            required_permissions,required_actions,report_payload->>'store_name' AS store_name
        FROM crm_ai_saved_reports WHERE conversation_record_id=%s ORDER BY created_at DESC,id DESC""",(record_id,)):
        scope = json.dumps([candidate["required_permissions"],candidate["required_actions"]]).encode()
        def matches(evidence):
            value = [candidate["generation_revision"], candidate["store_name"], evidence]
            inner = hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).digest()
            return hashlib.sha256(inner+scope).digest() == candidate["snapshot_digest"]
        if matches(material):
            return candidate
        for version in ("legacy_v3","legacy_v2"):
            if version not in legacy:
                legacy[version] = reports.evidence(messages, **{version:True})
            if matches(legacy[version]):
                return candidate
    return None


def verify_legacy_attribution(material, account, store):
    """Corroborate two archived amounts against the same authorized CRM period and currency."""
    from ..store_crm import get_store_summary
    amount_pattern = r"([0-9][0-9,.]*)\s*(만|천)?\s*원(?:은|는|이|가)?\s*"
    for paid in list(material["metrics"]):
        if paid["field"] != "paid_amount" or paid["source"] != "방문 및 결제 집계" or paid["unit"] != "KRW" or paid["conflict"]:
            continue
        same = {m["field"]:m for m in material["metrics"] if m["message"]==paid["message"]
                and m["period"]==paid["period"] and m["source"]==paid["source"] and m["unit"]==paid["unit"]}
        if "attributed_amount" in same or not {"refund_amount","net_amount"} <= same.keys():
            continue
        text = material["conversation"][paid["message"]-1]["text"].replace("**","")
        terms = (("attributed_amount","고객 귀속 결제액",r"고객에게\s*귀속"),
                 ("unattributed_amount","개인 귀속 미확인 결제액",r"개인\s*귀속이\s*확인되지"))
        matches = [re.search(amount_pattern+term,text) for _,_,term in terms]
        if not all(matches) or not all(paid["period"].get(k) for k in ("start","end")):
            continue
        start,end = [datetime.fromisoformat(paid["period"][k]) for k in ("start","end")]
        if not start.tzinfo or not end.tzinfo:
            continue
        actual = get_store_summary(store,{"id":account},start,end)
        row = next((v for v in actual["paid_totals_by_currency"] if v["currency"]==paid["unit"]),{})
        if any(row.get(k) is None or Decimal(str(row[k]))!=Decimal(same[k]["exact_value"])
               for k in ("paid_amount","net_amount","refund_amount")):
            continue
        claims = [Decimal(m[1].replace(",",""))*{None:1,"천":1000,"만":10000}[m[2]] for m in matches]
        if sum(claims)!=Decimal(paid["exact_value"]) or any(row.get(k)!=value for (k,_,_),value in zip(terms,claims)):
            continue
        checked = datetime.now(timezone.utc).isoformat()
        for (field,label,_),value in zip(terms,claims):
            m = {**paid,"field":field,"name":label,"value":str(value),"exact_value":str(value),
                 "verified_at":checked,"verification_source":"동일 매장·기간 CRM 결제 귀속 집계 대조",
                 "observations":[{"message":paid["message"],"recorded_at":paid["recorded_at"],"value":str(value)}]}
            material["metrics"].append(m)


def save_request(conn, session, account, store, messages, permissions, actions, plan):
    """Resolve a model's relative selection against authorized server state in the turn transaction."""
    from .report_commands import SUPPORTED
    record = conn.execute("""SELECT r.id, s.name FROM crm_ai_conversation_records r
        JOIN stores s ON s.id=r.store_id WHERE r.source_session_id=%s AND r.account_id=%s
        AND r.store_id=%s FOR SHARE OF r""", (session, account, store)).fetchone()
    if not record or not messages:
        raise HTTPException(409, detail={"code":"AI_REPORT_EMPTY"})
    expected_id = None
    if plan.target == "previous_report":
        receipt = conn.execute("""SELECT t.response_json->'report_card' AS card, m.sequence
            FROM ai_messages m JOIN ai_turns t ON m.turn_id=t.id WHERE m.session_id=%s
            AND m.role='assistant' AND t.response_json->'report_card'->>'kind'='saved'
            ORDER BY m.sequence DESC LIMIT 1""", (session,)).fetchone()
        if receipt:
            expected_id = receipt["card"]["report_id"]
            cutoff = receipt["card"].get("analysis_sequence",receipt["sequence"])
            messages = [m for m in messages if m["sequence"] <= cutoff]
        else:
            # A menu save has no chat receipt. Locate the last saved snapshot in
            # this conversation, then verify its digest before adding any format.
            archived = conn.execute("""SELECT id,created_at FROM crm_ai_saved_reports
                WHERE conversation_record_id=%s ORDER BY created_at DESC,id DESC LIMIT 1""",
                (record["id"],)).fetchone()
            if archived:
                expected_id = str(archived["id"])
                messages = [m for m in messages if datetime.fromisoformat(str(m["created_at"])) <= archived["created_at"]]
    digest = analysis_digest(messages)
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (int.from_bytes(digest[:8],"big",signed=True),))
    match = matching_report(conn,record["id"],digest,messages,reports.evidence(messages))
    if plan.target == "previous_report" and (not match or
            str(match["id"]) != expected_id):
        return {"kind":"list","current_only":True}, "이 대화에서 어떤 저장본을 말씀하시는지 확인해 주세요."
    existing = []
    if match:
        if plan.target == "previous_report":
            permissions = match["required_permissions"]
            actions = match["required_actions"]
        check_scope(conn,account,store,match["required_permissions"],match["required_actions"])
        existing = [f["format"] for f in conn.execute(
            "SELECT format FROM crm_ai_saved_report_files WHERE report_id=%s ORDER BY format", (match["id"],))]
    formats = list(plan.formats) if plan.selection == "explicit" else [
        fmt for fmt in SUPPORTED if plan.selection == "all" or fmt not in existing]
    if not formats:
        return {"kind":"list","current_only":True,"match_report":str(match["id"])}, "세 형식이 모두 저장되어 있습니다."
    files = [save(conn,session,account,store,record["name"],messages,permissions,actions,fmt,
                  False,metadata=True) for fmt in formats]
    card = {"kind":"saved", **{key:files[0][key] for key in ("record_id","report_id","format","reused","refreshed")},
            "formats":formats, "analysis_sequence":messages[-1]["sequence"]}
    labels = {"pdf":"PDF","docx":"Word","json":"JSON"}
    if len(files) == 1:
        answer = ("기존 저장본을 재사용했습니다." if files[0]["reused"] else
                  "기존 보고서를 최신 버전으로 갱신했습니다." if files[0]["refreshed"] else "보고서가 저장되었습니다.")
    else:
        answer = " · ".join(labels[f["format"]] + (" 기존 저장본 재사용" if f["reused"] else
                            " 최신 버전 갱신" if f["refreshed"] else " 저장 완료") for f in files)
    card["filename"] = files[0]["filename"]
    card["created_at"] = files[0]["created_at"]
    return card, answer + " 저장된 보고서는 분석 리포트의 분석 산출물에서 확인하실 수 있습니다."


def save(conn, session, account, store, name, messages, permissions, actions, fmt, fallback, *, metadata=False):
    record = conn.execute("""SELECT r.id FROM crm_ai_conversation_records r JOIN ai_sessions s
            ON s.id=r.source_session_id WHERE s.id=%s AND r.store_id=%s AND r.account_id=%s
            AND s.expires_at>now() FOR SHARE OF s,r""", (session,store,account)).fetchone()
    if not record:
        raise HTTPException(404, detail={"code":"AI_SESSION_NOT_FOUND"})
    check_scope(conn, account, store, permissions, actions)
    digest = analysis_digest(messages)
    material = reports.evidence(messages)
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (int.from_bytes(digest[:8],"big",signed=True),))
    row = matching_report(conn,record["id"],digest,messages,material)
    refreshed = bool(row and row["generation_revision"] != reports.REPORT_REVISION)
    if row:
        report_id = row["id"]
        permissions = sorted(set(permissions).union(row["required_permissions"]))
        actions = sorted(set(actions).union(row["required_actions"]))
        check_scope(conn,account,store,permissions,actions)
        report = conn.execute("SELECT report_payload FROM crm_ai_saved_reports WHERE id=%s FOR UPDATE",
                              (report_id,)).fetchone()["report_payload"]
        if refreshed:
            # Preserve narrative, title, source timestamps and precise stored observations.
            # Only derived layout/KPI fields are rebuilt from the saved payload.
            previous = report.get("previous_generation_revisions", [])
            if reports.REPORT_REVISION in previous:
                # An older worker must not downgrade a snapshot another worker upgraded.
                raise HTTPException(409, detail={"code":"AI_REPORT_RENDERER_OUTDATED"})
            report["previous_generation_revisions"] = list(dict.fromkeys([*previous,row["generation_revision"]]))
            verify_legacy_attribution(material,account,store)
            reports.refresh_saved(report, material)
            conn.execute("UPDATE crm_ai_saved_reports SET generation_revision=%s,report_payload=%s,report_title=%s WHERE id=%s",
                         (reports.REPORT_REVISION,Jsonb(report),report["report_title"],report_id))
            for existing in conn.execute("SELECT format FROM crm_ai_saved_report_files WHERE report_id=%s ORDER BY format",(report_id,)).fetchall():
                content = report_files.render(report,existing["format"])
                conn.execute("UPDATE crm_ai_saved_report_files SET content=%s WHERE report_id=%s AND format=%s",
                             (content,report_id,existing["format"]))
        if row.get("snapshot_digest") is not None or permissions != row["required_permissions"] or actions != row["required_actions"]:
            conn.execute("UPDATE crm_ai_saved_reports SET snapshot_digest=%s,required_permissions=%s,required_actions=%s WHERE id=%s",
                         (digest,permissions,actions,report_id))
    else:
        verify_legacy_attribution(material,account,store)
        report = reports.get_report(account,session,store,name,material,use_saved_evidence=fallback or bool(material["metrics"] or material["sources"] or reports.report_content.has_editorial_answer(material)))
        report_id = uuid4()
        conn.execute("""INSERT INTO crm_ai_saved_reports(id,conversation_record_id,snapshot_digest,
            generation_revision,report_title,report_payload,required_permissions,required_actions)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",(report_id,record["id"],digest,reports.REPORT_REVISION,
            report["report_title"],Jsonb(report),permissions,actions))
    columns = "filename,created_at" if metadata else "filename,created_at,content"
    file = conn.execute(f"SELECT {columns} FROM crm_ai_saved_report_files WHERE report_id=%s AND format=%s",
                        (report_id,fmt)).fetchone()
    reused = bool(file and not refreshed)
    if not file:
        title = re.sub(r"[^가-힣a-zA-Z0-9 _.-]", "", report["report_title"]).strip(" .")[:70]
        store_name = re.sub(r"[^가-힣a-zA-Z0-9 _.-]", "", report["store_name"]).strip(" .")[:50]
        day = report["created_at"][:10].replace("-", "")
        filename = f"EatLog_{store_name}_{title}_{day}.{fmt}"
        content = report_files.render(report,fmt)
        file = conn.execute(f"""INSERT INTO crm_ai_saved_report_files(report_id,format,filename,content)
            VALUES (%s,%s,%s,%s) RETURNING {columns}""",(report_id,fmt,filename,content)).fetchone()
    if metadata:
        return {"record_id":str(record["id"]), "report_id":str(report_id), "format":fmt,
                "filename":file["filename"], "created_at":file["created_at"].isoformat(),
                "reused":reused, "refreshed":refreshed}
    return file_response(file,fmt)
