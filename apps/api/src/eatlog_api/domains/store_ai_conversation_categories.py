"""Store CRM folder labels for the current account's merchant AI conversations."""

from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, field_validator
from psycopg.errors import UniqueViolation

from eatlog_api import auth
from .ai import report_artifacts as artifacts
from eatlog_api.domains.store_visit_writes import authorize


router = APIRouter(prefix="/stores/{store_id}/crm/ai-conversations", tags=["store-crm"])


class CategoryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category_id: UUID


class FolderBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str

    @field_validator("name")
    @classmethod
    def valid_name(cls, value: str) -> str:
        name = value.strip()
        if not 1 <= len(name) <= 60 or any(ord(char) < 32 for char in name):
            raise ValueError("category name must contain 1 to 60 printable characters")
        return name


class TitleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str

    @field_validator("title")
    @classmethod
    def valid_title(cls, value: str) -> str:
        title = value.strip()
        if not 1 <= len(title) <= 80 or any(ord(char) < 32 for char in title):
            raise ValueError("title must contain 1 to 80 printable characters")
        return title


def require_owner(conn, account_id: UUID, store_id: UUID):
    staff = authorize(conn, account_id, store_id, "reports.read")
    if staff["role_code"] != "owner":
        raise HTTPException(403, detail={"code": "STORE_ACCESS_DENIED"})


def require_folder(conn, category_id: UUID, store_id: UUID):
    row = conn.execute(
        "SELECT id FROM crm_ai_categories WHERE id=%s AND store_id=%s",
        (category_id, store_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "AI_CATEGORY_NOT_FOUND"})


@router.get("/folders")
def list_folders(store_id: UUID, account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "reports.read")
        return conn.execute(
            """SELECT id,name,created_at,updated_at FROM crm_ai_categories
               WHERE store_id=%s ORDER BY lower(name),id""", (store_id,),
        ).fetchall()


@router.post("/folders", status_code=201)
def create_folder(store_id: UUID, body: FolderBody,
                  account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        require_owner(conn, account["id"], store_id)
        row = conn.execute(
            """INSERT INTO crm_ai_categories(id,store_id,name,created_by_account_id)
               VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING
               RETURNING id,name,created_at,updated_at""",
            (uuid4(), store_id, body.name, account["id"]),
        ).fetchone()
        if row is None:
            raise HTTPException(409, detail={"code": "AI_CATEGORY_NAME_CONFLICT"})
        return row


@router.patch("/folders/{category_id}")
def rename_folder(store_id: UUID, category_id: UUID, body: FolderBody,
                  account: Annotated[dict, Depends(auth.current_account)]):
    try:
        with auth.connection() as conn, conn.transaction():
            require_owner(conn, account["id"], store_id)
            row = conn.execute(
                """UPDATE crm_ai_categories SET name=%s,updated_at=now()
                   WHERE id=%s AND store_id=%s
                   RETURNING id,name,created_at,updated_at""",
                (body.name, category_id, store_id),
            ).fetchone()
            if row is None:
                raise HTTPException(404, detail={"code": "AI_CATEGORY_NOT_FOUND"})
            return row
    except UniqueViolation as exc:
        raise HTTPException(409, detail={"code": "AI_CATEGORY_NAME_CONFLICT"}) from exc


@router.delete("/folders/{category_id}", status_code=204)
def delete_folder(store_id: UUID, category_id: UUID,
                  account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        require_owner(conn, account["id"], store_id)
        result = conn.execute(
            "DELETE FROM crm_ai_categories WHERE id=%s AND store_id=%s",
            (category_id, store_id),
        )
        if result.rowcount == 0:
            raise HTTPException(404, detail={"code": "AI_CATEGORY_NOT_FOUND"})
    return Response(status_code=204)


def require_record(conn, session_id: UUID, account_id: UUID, store_id: UUID):
    row = conn.execute(
        """SELECT id FROM crm_ai_conversation_records
           WHERE id=%s AND account_id=%s AND store_id=%s""",
        (session_id, account_id, store_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail={"code": "AI_SESSION_NOT_FOUND"})


@router.get("/records")
def list_records(store_id: UUID, account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "reports.read")
        return conn.execute(
            """SELECT r.id,r.category_id,r.title,r.created_at,r.has_messages,
                      (s.id IS NOT NULL AND s.expires_at>now()) AS conversation_available
               FROM crm_ai_conversation_records r
               LEFT JOIN ai_sessions s ON s.id=r.source_session_id
               WHERE r.account_id=%s AND r.store_id=%s AND r.has_messages
               ORDER BY r.created_at DESC,r.id DESC LIMIT 500""",
            (account["id"], store_id),
        ).fetchall()


@router.patch("/records/{session_id}/title")
def rename_record(store_id: UUID, session_id: UUID, body: TitleBody,
                  account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "reports.read")
        row = conn.execute(
            """UPDATE crm_ai_conversation_records SET title=%s
               WHERE id=%s AND account_id=%s AND store_id=%s AND has_messages
               RETURNING id,title""",
            (body.title, session_id, account["id"], store_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail={"code": "AI_SESSION_NOT_FOUND"})
        return row


@router.get("/categories")
def list_categories(store_id: UUID, account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "reports.read")
        rows = conn.execute(
            """SELECT r.id AS session_id,r.category_id,r.created_at AS assigned_at
               FROM crm_ai_conversation_records r
               WHERE r.account_id=%s AND r.store_id=%s AND r.category_id IS NOT NULL
               ORDER BY r.created_at DESC""",
            (account["id"], store_id),
        ).fetchall()
        return rows


@router.put("/{session_id}/category")
def put_category(store_id: UUID, session_id: UUID, body: CategoryBody,
                 account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "reports.read")
        require_record(conn, session_id, account["id"], store_id)
        require_folder(conn, body.category_id, store_id)
        return conn.execute(
            """UPDATE crm_ai_conversation_records SET category_id=%s
               WHERE id=%s AND account_id=%s AND store_id=%s
               RETURNING id AS session_id,category_id,created_at AS assigned_at""",
            (body.category_id, session_id, account["id"], store_id),
        ).fetchone()


@router.delete("/{session_id}/category", status_code=204)
def remove_category(store_id: UUID, session_id: UUID,
                    account: Annotated[dict, Depends(auth.current_account)]):
    with auth.connection() as conn, conn.transaction():
        authorize(conn, account["id"], store_id, "reports.read")
        require_record(conn, session_id, account["id"], store_id)
        conn.execute(
            """UPDATE crm_ai_conversation_records SET category_id=NULL
               WHERE id=%s AND account_id=%s AND store_id=%s""",
            (session_id, account["id"], store_id),
        )
    return Response(status_code=204)


@router.get("/records/{record_id}/artifacts")
def list_artifacts(store_id: UUID, record_id: UUID, account: Annotated[dict, Depends(auth.current_account)], response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    with auth.connection() as conn, conn.transaction():
        require_record(conn, record_id, account["id"], store_id)
        authorize(conn, account["id"], store_id, "reports.read")
        rows = conn.execute("""SELECT r.id AS report_id, f.format, f.filename, f.created_at,
            r.required_permissions,r.required_actions FROM crm_ai_saved_reports r
            JOIN crm_ai_saved_report_files f ON f.report_id=r.id WHERE r.conversation_record_id=%s
            ORDER BY f.created_at DESC,r.id DESC,f.format""",(record_id,)).fetchall()
        visible = []
        for row in rows:
            try:
                artifacts.check_scope(conn, account["id"], store_id, row.pop("required_permissions"), row.pop("required_actions"))
            except HTTPException as exc:
                if exc.status_code != 403:
                    raise
            else:
                visible.append(row)
        if rows and not visible:
            raise HTTPException(403, detail={"code":"STORE_ACCESS_DENIED"})
        return visible


@router.get("/records/{record_id}/artifacts/{report_id}/{fmt}")
def get_artifact(store_id: UUID, record_id: UUID, report_id: UUID, fmt: artifacts.Format,
                 account: Annotated[dict, Depends(auth.current_account)], preview: bool = False):
    with auth.connection() as conn, conn.transaction():
        require_record(conn, record_id, account["id"], store_id)
        authorize(conn, account["id"], store_id, "reports.read")
        row = conn.execute("""SELECT r.required_permissions,r.required_actions FROM crm_ai_saved_reports r
            JOIN crm_ai_saved_report_files f ON r.id=f.report_id
            WHERE r.conversation_record_id=%s AND r.id=%s AND f.format=%s""",(record_id,report_id,fmt)).fetchone()
        if row is None:
            raise HTTPException(404, detail={"code":"AI_ARTIFACT_NOT_FOUND"})
        artifacts.check_scope(conn, account["id"], store_id, row["required_permissions"], row["required_actions"])
        if preview and fmt == "docx":
            from fastapi.responses import JSONResponse
            report = conn.execute("SELECT report_payload FROM crm_ai_saved_reports WHERE id=%s",(report_id,)).fetchone()
            return JSONResponse(report["report_payload"], headers={"Cache-Control":"private, no-store"})
        file = conn.execute("SELECT filename,content FROM crm_ai_saved_report_files WHERE report_id=%s AND format=%s",
                            (report_id,fmt)).fetchone()
        return artifacts.file_response(file, fmt, inline=preview)
