"""Human-entered review evidence and caller information, outside the model boundary."""
import json
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PositiveInt

from ... import auth
from .. import reviews, store_reservation_writes as bookings
from ..booking.reservation_reads import available_floor_plan
from ..store_memberships import phone_key


class ReviewForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["create_review"]
    visit_id: UUID
    rating: int = Field(ge=1, le=5)
    body: str = Field(min_length=1, max_length=4000)
    receipt_asset_id: UUID
    photo_asset_ids: list[UUID] = Field(min_length=1, max_length=8)


class PhoneForm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["create_phone_reservation"]
    store_id: UUID
    contact_name: str = Field(min_length=1, max_length=120)
    contact_phone: str = Field(min_length=5, max_length=40)
    scheduled_start: AwareDatetime
    table_id: UUID
    party_size: PositiveInt


def phone_form_read(account_id, store_id):
    with auth.connection() as conn:
        bookings.authorize_manager(conn, account_id, store_id)
        row = conn.execute("SELECT name,timezone FROM stores WHERE id=%s", (store_id,)).fetchone()
    return {"status":"ok","store_id":str(store_id),"store_name":row["name"],"timezone":row["timezone"]}


def private_request(conn, form, account_id, store_id):
    if isinstance(form, ReviewForm) and store_id is None:
        return form.model_dump(mode="json")
    if not isinstance(form, PhoneForm) or form.store_id != store_id:
        raise HTTPException(403, detail={"code":"AI_FORM_SCOPE"})
    bookings.authorize_manager(conn, account_id, store_id)
    contact = json.dumps([form.contact_name.strip(), form.contact_phone.strip()],ensure_ascii=False)
    cipher = conn.execute("SELECT pgp_sym_encrypt(%s,%s) AS sealed", (contact,phone_key())).fetchone()["sealed"]
    return {**form.model_dump(mode="json",exclude={"contact_name","contact_phone"}),"sealed_contact":bytes(cipher).hex()}


def phone_input(conn, request, key):
    contact = conn.execute("SELECT pgp_sym_decrypt(decode(%s,'hex'),%s) AS value",
                           (request["sealed_contact"],phone_key())).fetchone()
    name, phone = json.loads(contact["value"])
    if not name.strip() or not phone.strip():
        raise HTTPException(422, detail={"code":"RESERVATION_CONTACT_REQUIRED"})
    return bookings.PhoneReservationRequest(request_key=key,contact_name=name,contact_phone=phone,
        **{k:request[k] for k in ("table_id","scheduled_start","party_size")})


def review_input(request, key):
    return reviews.ReviewWrite(request_key=key, **{k:request[k] for k in ("rating","body","receipt_asset_id","photo_asset_ids")})


def snapshot(conn, request, account_id, session_id, store_id):
    if request["action"] == "create_review" and store_id is None:
        visit_id = UUID(request["visit_id"])
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (visit_id,))
        visit = conn.execute("""SELECT v.store_id,v.arrived_at,s.name,s.timezone FROM visits v JOIN stores s ON s.id=v.store_id
                                WHERE v.id=%s""",(visit_id,)).fetchone()
        if not visit or not reviews.owns_visit(conn,account_id,visit["store_id"],visit_id):
            raise HTTPException(404,detail={"code":"VISIT_NOT_FOUND"})
        if conn.execute("SELECT 1 FROM reviews WHERE visit_id=%s",(visit_id,)).fetchone():
            raise HTTPException(409,detail={"code":"VISIT_ALREADY_REVIEWED"})
        data = review_input(request,session_id)
        reviews.validate_assets(conn,account_id,visit["store_id"],visit_id,data)
        fields = {"store_name":visit["name"],"registered_at":visit["arrived_at"].isoformat(),"rating":data.rating,
                  "body":reviews.clean_body(data.body),"evidence_label":f"영수증 1장 · 현장 사진 {len(data.photo_asset_ids)}장"}
        scope = {"store_id":str(visit["store_id"]),"timezone":visit["timezone"]}
        title = "리뷰 등록"
    elif request["action"] == "create_phone_reservation" and str(store_id)==request["store_id"]:
        bookings.authorize_manager(conn,account_id,store_id)
        data = phone_input(conn,request,session_id)
        plan = available_floor_plan(conn,store_id,data.scheduled_start,data.party_size,public_only=False)
        table = next((r for r in plan.tables if r.table_id==data.table_id and r.is_available),None) if plan else None
        if not table:
            raise HTTPException(409,detail={"code":"TABLE_UNAVAILABLE"})
        store = conn.execute("SELECT name,timezone FROM stores WHERE id=%s",(store_id,)).fetchone()
        fields = {"store_name":store["name"],"contact_label":data.contact_name[:1]+"* · 끝 "+data.contact_phone[-4:],
                  "scheduled_start":data.scheduled_start.isoformat(),"party_size":data.party_size,"table_label":table.label}
        scope = {"store_id":str(store_id),"timezone":store["timezone"],"plan_id":str(plan.id),"policy_id":str(bookings.booking_schedule.active_policy_id(conn,store_id))}
        title = "전화 예약 등록"
    else:
        raise HTTPException(403,detail={"code":"AI_FORM_SCOPE"})
    return {"action":request["action"],"title":title,"after":fields,"confirmation_id":None,
            "availability_is_snapshot":True,"execution_available":False},scope


def execute(conn, request, account_id, store_id, turn_id):
    if request["action"]=="create_review":
        review = reviews.create_review(UUID(request["visit_id"]),review_input(request,turn_id),{"id":account_id})
        return {"status":review["status"]}
    result = bookings.create_phone_reservation(store_id,phone_input(conn,request,turn_id),{"id":account_id})
    return {"status":result.status}
