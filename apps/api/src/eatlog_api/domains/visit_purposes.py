"""Optional visit purposes for the current customer and public store profiles."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from .. import auth

router = APIRouter(prefix="/customer/me/visit-purposes", tags=["customer-preferences"])
Purpose = Literal["데이트", "혼밥", "회식", "가족 외식", "간단한 식사", "친구 모임"]


def unique_choices(values: list[Purpose]) -> list[Purpose]:
    if len(values) != len(set(values)):
        raise ValueError("Duplicate visit purpose")
    return values


Choices = Annotated[list[Purpose], Field(max_length=6), AfterValidator(unique_choices)]


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    visit_purposes: Choices


def store_purposes_sql(store_id_column: str) -> str:
    return f"""ARRAY(SELECT sp.purpose FROM store_visit_purposes sp
                     JOIN visit_purposes vp ON vp.name=sp.purpose
                     WHERE sp.store_id={store_id_column}
                     ORDER BY vp.display_order) AS visit_purposes"""


def read_preferences(conn, account_id):
    rows = conn.execute(
        """SELECT ap.purpose FROM account_visit_purposes ap
           JOIN visit_purposes vp ON vp.name=ap.purpose
           WHERE ap.account_id=%s ORDER BY vp.display_order""", (account_id,),
    ).fetchall()
    return Preferences(visit_purposes=[row["purpose"] for row in rows])


@router.get("")
def get_preferences(response: Response, account: Annotated[dict, Depends(auth.current_account)]) -> Preferences:
    response.headers["Cache-Control"] = "private, no-store"
    with auth.connection() as conn:
        return read_preferences(conn, account["id"])


@router.put("")
def set_preferences(request: Preferences, account: Annotated[dict, Depends(auth.current_account)]) -> Preferences:
    with auth.connection() as conn, conn.transaction():
        account_id = account["id"]
        if not conn.execute("SELECT id FROM accounts WHERE id=%s AND status='active' FOR UPDATE",
                            (account_id,)).fetchone():
            raise HTTPException(401, detail={"code": "AUTH_REQUIRED"})
        conn.execute("DELETE FROM account_visit_purposes WHERE account_id=%s", (account_id,))
        conn.execute(
            "INSERT INTO account_visit_purposes(account_id,purpose) SELECT %s,unnest(%s::text[])",
            (account_id, request.visit_purposes),
        )
        return read_preferences(conn, account_id)
