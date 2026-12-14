"""Authenticated customer's store interests and independent promotion consent."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from eatlog_api import auth


router = APIRouter(prefix="/customer/me/store-interests", tags=["customer-store-interests"])


class InterestChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    promotion_consent: bool


def interest_row(conn, account_id: UUID, store_id: UUID) -> dict | None:
    return conn.execute(
        """SELECT i.store_id, s.name AS store_name,
                  (p.consented_at IS NOT NULL AND p.withdrawn_at IS NULL) AS promotion_consent,
                  i.interested_at
           FROM customer_store_interests i
           JOIN stores s ON s.id=i.store_id
           LEFT JOIN customer_store_promotion_consents p
             ON (p.account_id,p.store_id)=(i.account_id,i.store_id)
           WHERE i.account_id=%s AND i.store_id=%s""",
        (account_id, store_id),
    ).fetchone()


@router.get("")
def list_store_interests(account: Annotated[dict, Depends(auth.current_account)]) -> list[dict]:
    with auth.connection() as conn:
        return conn.execute(
            """SELECT i.store_id, s.name AS store_name,
                      (p.consented_at IS NOT NULL AND p.withdrawn_at IS NULL) AS promotion_consent,
                      i.interested_at
               FROM customer_store_interests i
               JOIN stores s ON s.id=i.store_id
               LEFT JOIN customer_store_promotion_consents p
                 ON (p.account_id,p.store_id)=(i.account_id,i.store_id)
               WHERE i.account_id=%s ORDER BY i.interested_at DESC,i.store_id""",
            (account["id"],),
        ).fetchall()


@router.put("/{store_id}")
def set_store_interest(store_id: UUID, choice: InterestChoice,
                       account: Annotated[dict, Depends(auth.current_account)]) -> dict:
    with auth.service_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
        store = conn.execute(
            "SELECT id FROM stores WHERE id=%s AND status='active' AND is_published FOR SHARE",
            (store_id,),
        ).fetchone()
        if store is None:
            raise HTTPException(404, detail={"code": "STORE_NOT_FOUND"})
        conn.execute(
            """INSERT INTO customer_store_interests(account_id,store_id)
               VALUES (%s,%s) ON CONFLICT DO NOTHING""",
            (account["id"], store_id),
        )
        if choice.promotion_consent:
            conn.execute(
                """INSERT INTO customer_store_promotion_consents(account_id,store_id)
                   VALUES (%s,%s)
                   ON CONFLICT (account_id,store_id) DO UPDATE SET
                       consented_at=CASE WHEN customer_store_promotion_consents.withdrawn_at IS NULL
                           THEN customer_store_promotion_consents.consented_at
                           ELSE statement_timestamp() END,
                       withdrawn_at=NULL""",
                (account["id"], store_id),
            )
        else:
            conn.execute(
                """UPDATE customer_store_promotion_consents SET withdrawn_at=statement_timestamp()
                   WHERE account_id=%s AND store_id=%s AND withdrawn_at IS NULL""",
                (account["id"], store_id),
            )
        return interest_row(conn, account["id"], store_id)


@router.delete("/{store_id}", status_code=204)
def delete_store_interest(store_id: UUID,
                          account: Annotated[dict, Depends(auth.current_account)]) -> None:
    with auth.service_connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
        conn.execute(
            "DELETE FROM customer_store_interests WHERE account_id=%s AND store_id=%s",
            (account["id"], store_id),
        )
