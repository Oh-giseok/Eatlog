"""Store-scoped read API; role policy must be supplied explicitly by the team.

The reservation and waitlist detail routes are registered in main. The existing
visit detail route remains with store_visit_writes. Reads do not create records.
"""

from collections.abc import Callable, Mapping
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from eatlog_api.auth import connection, current_account
from eatlog_api.domains.store_reservation_writes import transaction


PermissionCheck = Callable[[str, Mapping[str, Any], str], bool]

READ_QUERIES = {
    "reservations": "SELECT id,store_id,party_size,scheduled_start,scheduled_end,status,policy_id FROM reservations WHERE store_id=%s AND id=%s",
    "waitlist": "SELECT id,store_id,party_size,service_date,queue_number,status,is_active,registered_at,called_at,admitted_at,policy_id FROM waitlist_entries WHERE store_id=%s AND id=%s",
    "visits": "SELECT id,store_id,reservation_id,waitlist_entry_id,party_size,entry_channel,arrived_at,completed_at,status FROM visits WHERE store_id=%s AND id=%s",
}


def read_booking_record(store_id: UUID, record_id: UUID, account_id: UUID, kind: str) -> dict:
    """Read a store booking with the registered list API's reservations.manage guard.

    This service is not a router. Existing HTTP routes and their policy injection
    remain unchanged; the common transaction rechecks active membership each call.
    """
    if kind not in ("reservations", "waitlist"):
        raise ValueError("Unsupported booking record kind")
    with transaction(store_id, account_id) as (conn, _):
        result = conn.execute(READ_QUERIES[kind], (store_id, record_id)).fetchone()
        if result is None:
            raise HTTPException(status_code=404, detail={"code": "RECORD_NOT_FOUND"})
        return dict(result)


def create_store_operations_router(
    permission_check: PermissionCheck,
    connection_factory: Callable = connection,
    *,
    include_visit_detail: bool = True,
) -> APIRouter:
    """Build scoped reads, using a caller-supplied role and permission policy.

    The application must provide the agreed permission policy before registering
    this router. Failure, unknown role, and missing permission must deny access.
    """
    if not callable(permission_check):
        raise ValueError("An explicit store permission policy is required")

    router = APIRouter(prefix="/stores/{store_id}", tags=["store-operations"])

    def read_record(store_id: UUID, record_id: UUID, account: dict, kind: str) -> dict:
        with connection_factory() as conn:
            staff = conn.execute(
                "SELECT ss.role_code,ss.permissions FROM store_staff ss "
                "JOIN stores s ON s.id=ss.store_id "
                "JOIN accounts a ON a.id=ss.account_id "
                "WHERE ss.account_id=%s AND ss.store_id=%s AND ss.status='active' "
                "AND ss.ended_at IS NULL AND s.status='active' AND a.status='active'",
                (account["id"], store_id),
            ).fetchone()
            if not staff or not permission_check(staff["role_code"], staff["permissions"], f"{kind}.read"):
                raise HTTPException(status_code=403, detail={"code": "STORE_ACCESS_DENIED"})
            result = conn.execute(READ_QUERIES[kind], (store_id, record_id)).fetchone()
            if not result:
                raise HTTPException(status_code=404, detail={"code": "RECORD_NOT_FOUND"})
            return dict(result)

    @router.get("/reservations/{reservation_id}")
    def get_reservation(store_id: UUID, reservation_id: UUID, account: Annotated[dict, Depends(current_account)]):
        return read_record(store_id, reservation_id, account, "reservations")

    @router.get("/waitlist/{entry_id}")
    def get_waitlist_entry(store_id: UUID, entry_id: UUID, account: Annotated[dict, Depends(current_account)]):
        return read_record(store_id, entry_id, account, "waitlist")

    if include_visit_detail:
        @router.get("/visits/{visit_id}")
        def get_visit(store_id: UUID, visit_id: UUID, account: Annotated[dict, Depends(current_account)]):
            return read_record(store_id, visit_id, account, "visits")

    return router
