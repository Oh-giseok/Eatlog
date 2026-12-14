"""Staff confirmation adapters for individual records, with scoped snapshots."""
from typing import Annotated, Literal
from uuid import UUID
from datetime import timedelta

from fastapi import HTTPException
from pydantic import Field, TypeAdapter
from .. import complaints, review_replies as replies, store_crm as crm, store_visit_writes as visits
from .. import store_reservation_writes as reservations, store_waitlist_calls as waiting
from ..store_visit_writes import authorize
from .merchant_settings import Proposal


class InquiryMessage(Proposal):
    action: Literal["add_store_message"]
    complaint_id: UUID
    visibility: Literal["public","internal"]
    body: str = Field(min_length=1,max_length=4000)


class Resolve(Proposal):
    action: Literal["resolve_complaint"]
    complaint_id: UUID


class Reply(Proposal):
    action: Literal["create_reply","edit_reply"]
    review_id: UUID
    body: str = Field(min_length=1,max_length=4000)


class DeleteReply(Proposal):
    action: Literal["delete_reply"]
    review_id: UUID


class AddNote(Proposal):
    action: Literal["create_note"]
    customer_id: UUID
    body: str = Field(min_length=1,max_length=2000)


class EditNote(Proposal):
    action: Literal["update_note"]
    customer_id: UUID
    note_id: UUID
    body: str = Field(min_length=1,max_length=2000)


class Depart(Proposal):
    action: Literal["depart_visit"]
    visit_id: UUID


class RegisterWaiting(Proposal):
    action: Literal["create_walk_in_waitlist"]
    party_size: int = Field(gt=0)
    contact_name: str | None = Field(default=None,max_length=120)


class EditWaiting(Proposal):
    action: Literal["edit_waitlist_entry"]
    entry_id: UUID
    changes: waiting.WaitlistEditRequest


class ExpireCall(Proposal):
    action: Literal["expire_waitlist_call"]
    entry_id: UUID


class ExpireArrival(Proposal):
    action: Literal["expire_reservation_grace"]
    reservation_id: UUID


class SeatWalkIn(Proposal):
    action: Literal["seat_walk_in"]
    table_id: UUID
    party_size: int = Field(gt=0)


class NewOrder(Proposal):
    action: Literal["create_order"]
    visit_id: UUID
    items: list[visits.OrderItemRequest] = Field(min_length=1)


class ChangeOrder(Proposal):
    action: Literal["update_order","append_order_items"]
    order_id: UUID
    visit_id: UUID
    items: list[visits.OrderItemRequest] = Field(min_length=1)


class CancelOrder(Proposal):
    action: Literal["cancel_order"]
    order_id: UUID
    visit_id: UUID


adapter=TypeAdapter(Annotated[InquiryMessage|Resolve|Reply|DeleteReply|AddNote|EditNote|SeatWalkIn|NewOrder|ChangeOrder|CancelOrder|Depart|RegisterWaiting|EditWaiting|ExpireCall|ExpireArrival,Field(discriminator="action")])
ACTIONS={
    "seat_walk_in":("seating.manage","현장 고객 입장이 완료되었습니다."),
    "create_order":("pos.manage","주문이 등록되었습니다."),
    "update_order":("pos.manage","주문이 변경되었습니다."),
    "append_order_items":("pos.manage","추가 주문이 등록되었습니다."),
    "cancel_order":("pos.manage","주문이 취소되었습니다."),
    "add_store_message":("complaints.manage","문의 메시지가 등록되었습니다."),
    "resolve_complaint":("complaints.manage","문의를 처리 완료했습니다."),
    "create_reply":("reviews.manage","리뷰 답변이 등록되었습니다."),"edit_reply":("reviews.manage","리뷰 답변이 수정되었습니다."),
    "delete_reply":("reviews.manage","리뷰 답변이 삭제되었습니다."),
    "create_note":("crm.notes.write","고객 메모가 등록되었습니다."),"update_note":("crm.notes.write","고객 메모가 수정되었습니다."),
    "depart_visit":("seating.manage","방문 완료 처리가 완료되었습니다."),
    "create_walk_in_waitlist":("reservations.manage","현장 웨이팅이 등록되었습니다."),
    "edit_waitlist_entry":("reservations.manage","웨이팅 정보가 변경되었습니다."),
    "expire_waitlist_call":("reservations.manage","호출 유예가 만료 처리되었습니다."),
    "expire_reservation_grace":("reservations.manage","예약 도착 유예가 만료 처리되었습니다."),
}


def conflict():
    raise HTTPException(409,detail={"code":"AI_RECORD_CHANGED"})


def prepare(conn, store, account, request):
    from .write_prepare import existing_preview
    p=adapter.validate_python(request)
    staff=authorize(conn,account,store,ACTIONS[p.action][0])
    row=conn.execute("SELECT name,statement_timestamp() AS now FROM stores WHERE id=%s",(store,)).fetchone()
    before={"store_name":row["name"]}
    after={}
    if isinstance(p,(InquiryMessage,Resolve)):
        item=conn.execute("SELECT subject,status FROM complaints WHERE id=%s AND store_id=%s FOR UPDATE",(p.complaint_id,store)).fetchone()
        if not item:
            raise HTTPException(404,detail={"code":"COMPLAINT_NOT_FOUND"})
        before.update(item)
        if isinstance(p,Resolve):
            if item["status"]=="resolved": conflict()
            after["status"]="resolved"
        else:
            after.update(visibility_label="고객 공개" if p.visibility=="public" else "매장 내부",body=complaints.clean(p.body,"BODY"))
    elif isinstance(p,(Reply,DeleteReply)):
        replies.require_review(conn,store,p.review_id)
        review=conn.execute("SELECT body,rating,created_at FROM reviews WHERE id=%s AND store_id=%s",(p.review_id,store)).fetchone()
        before.update(target_name=review["body"],rating=review["rating"],registered_at=review["created_at"])
        current=replies.reply_row(conn,p.review_id)
        published=bool(current and current["status"]=="published")
        if published==(p.action=="create_reply"): conflict()
        before["body"]=current["body"] if published else None
        after["body"]=None if isinstance(p,DeleteReply) else replies.reply_body(p.body)
    elif isinstance(p,(AddNote,EditNote)):
        customer=crm.require_customer(conn,store,p.customer_id)
        before.update(target_name=customer["display_name"])
        if isinstance(p,EditNote):
            authorize(conn,account,store,"crm.notes.read")
            note=conn.execute("SELECT body,author_account_id FROM customer_notes WHERE store_id=%s AND store_customer_id=%s AND id=%s FOR UPDATE",(store,p.customer_id,p.note_id)).fetchone()
            if not note: raise HTTPException(404,detail={"code":"NOTE_NOT_FOUND"})
            if staff["role_code"]!="owner" and note["author_account_id"]!=account:
                raise HTTPException(403,detail={"code":"NOTE_EDIT_DENIED"})
            before["body"]=note["body"]
        after.update(body=crm.clean_body(p.body),visibility_label="매장 내부")
    elif isinstance(p,SeatWalkIn):
        now=row["now"]
        policy=conn.execute(
            """SELECT occupancy_minutes FROM operating_policies
               WHERE store_id=%s AND effective_from<=%s
                 AND (effective_to IS NULL OR effective_to>%s)
               ORDER BY effective_from DESC LIMIT 1""",(store,now,now),
        ).fetchone()
        occupancy=policy["occupancy_minutes"] if policy and policy["occupancy_minutes"] else 60
        expected_end=now+timedelta(minutes=occupancy)
        if visits.booking_storage.reservation_setup_reached(
            conn,store_id=store,table_id=p.table_id,now=now,expected_end=expected_end,
        ): conflict()
        plan_id=visits.booking_schedule.published_plan_id(conn,store,now)
        plan=visits.booking_storage.load_registered_floor_plan(conn,store_id=store,floor_plan_id=plan_id,
                    starts_at=now,ends_at=expected_end,party_size=p.party_size)
        table=next((t for t in plan.tables if t.table_id==p.table_id and t.is_available),None) if plan else None
        if table is None: conflict()
        after.update(table_label=table.label,party_size=p.party_size)
    elif isinstance(p,(NewOrder,ChangeOrder,CancelOrder)):
        visit=visits.visit_for_store(conn,store,p.visit_id)
        state=visits.visit_state(conn,visit)
        table=conn.execute("SELECT label FROM seating_resources WHERE store_id=%s AND id=%s",(store,state.table_id)).fetchone()
        before.update(table_label=table["label"],registered_at=visit["arrived_at"],party_size=visit["party_size"])
        if visit["completed_at"] is not None: conflict()
        if not isinstance(p,NewOrder):
            order=conn.execute("SELECT id,status,origin FROM sales_orders WHERE store_id=%s AND visit_id=%s AND id=%s FOR UPDATE",(store,p.visit_id,p.order_id)).fetchone()
            if not order or order["origin"]!="virtual_pos" or order["status"]!="placed": conflict()
            if conn.execute("SELECT 1 FROM payments WHERE store_id=%s AND order_id=%s",(store,p.order_id)).fetchone(): conflict()
            snapshot=visits.order_snapshot(conn,p.order_id,store)
            before["body"]=" · ".join(f"{i['name']} × {i['quantity']} ({i['line_amount']} {snapshot['currency']})" for i in snapshot["items"] if i["status"]!="cancelled")
        if isinstance(p,CancelOrder):
            after["status"]="cancelled"
        else:
            priced,currency,gross=visits.priced_menu_items(conn,store,p.items)
            after["body"]=" · ".join(f"{m['name']} × {i.quantity} ({m['current_price']} {currency}/개)" for i,m in priced)
            after["change_value"]=f"{gross} {currency}"
    elif isinstance(p,Depart):
        visit=visits.visit_for_store(conn,store,p.visit_id)
        if visit["completed_at"] is not None: conflict()
        if conn.execute("""SELECT 1 FROM sales_orders WHERE store_id=%s AND visit_id=%s
                           AND status NOT IN ('paid','cancelled') LIMIT 1""", (store,p.visit_id)).fetchone():
            raise HTTPException(409, detail={"code":"VISIT_PAYMENT_REQUIRED"})
        if not visits.visit_has_unsettled_or_retained_payment(conn, store, p.visit_id):
            raise HTTPException(409, detail={"code":"VISIT_CANCEL_REQUIRED"})
        before.update(party_size=visit["party_size"],registered_at=visit["arrived_at"],status=visit["status"])
        after["status"]="completed"
    elif isinstance(p,RegisterWaiting):
        after.update(party_size=p.party_size,contact_label=p.contact_name or "현장 고객")
    elif isinstance(p,(ExpireCall,EditWaiting)):
        entry=waiting.lock_entry(conn,store,p.entry_id)
        before.update(queue_number=entry["queue_number"],party_size=entry["party_size"],status=entry["status"],service_date=entry["service_date"])
        if isinstance(p,ExpireCall):
            grace,_=waiting.require_call_policy(entry)
            if entry["status"]!="called" or not entry["called_at"] or entry["called_at"]+timedelta(minutes=grace)>row["now"]: conflict()
            before.update(called_at=entry["called_at"],call_grace_minutes=grace)
            after["status"]="cancelled"
        else:
            if entry["status"]!="waiting" or not entry["is_active"]: conflict()
            changes=p.changes.model_dump(exclude_unset=True)
            if "contact_name" in changes:
                if entry["requested_by_account_id"]: conflict()
                before["contact_label"]=entry["contact_snapshot"]
                after["contact_label"]=changes.pop("contact_name")
            after.update(changes)
    elif isinstance(p,ExpireArrival):
        res=reservations.lock_reservation(conn,store,p.reservation_id)
        if res["status"] not in ("confirmed", "called") or not res["grace_deadline"] or res["grace_deadline"]>row["now"]: conflict()
        before.update(party_size=res["party_size"],scheduled_start=res["scheduled_start"],status=res["status"])
        after["status"]="grace_expired"
    return existing_preview(p.action,"업무 내용 확인",before,{**before,**after})


def execute(store, account_id, request, key):
    p=adapter.validate_python(request)
    actor={"id":account_id}
    if isinstance(p,InquiryMessage):
        complaints.add_store_message(store,p.complaint_id,complaints.MessageRequest(request_key=key,body=p.body,visibility=p.visibility),actor)
    elif isinstance(p,Resolve):
        complaints.resolve_complaint(store,p.complaint_id,actor)
    elif isinstance(p,Reply):
        fn=replies.create_reply if p.action=="create_reply" else replies.edit_reply
        fn(store,p.review_id,replies.ReplyWrite(request_key=key,body=p.body),actor)
    elif isinstance(p,DeleteReply):
        replies.delete_reply(store,p.review_id,replies.ReplyDelete(request_key=key),actor)
    elif isinstance(p,(AddNote,EditNote)):
        note=crm.NoteBody(body=p.body)
        if isinstance(p,AddNote): crm.create_note(store,p.customer_id,note,actor)
        else: crm.update_note(store,p.customer_id,p.note_id,note,actor)
    elif isinstance(p,SeatWalkIn):
        visits.seat_walk_in(store,visits.WalkInRequest(source_key=str(key),table_id=p.table_id,party_size=p.party_size),actor)
    elif isinstance(p,NewOrder):
        visits.create_order(store,p.visit_id,visits.OrderRequest(source_key=str(key),items=p.items),actor)
    elif isinstance(p,ChangeOrder):
        fn=visits.update_order if p.action=="update_order" else visits.append_order_items
        fn(store,p.visit_id,p.order_id,visits.OrderChangeRequest(source_key=str(key),items=p.items),actor)
    elif isinstance(p,CancelOrder):
        visits.cancel_order(store,p.visit_id,p.order_id,visits.OrderCancelRequest(source_key=str(key)),actor)
    elif isinstance(p,Depart): visits.depart_visit(store,p.visit_id,actor)
    elif isinstance(p,RegisterWaiting):
        waiting.create_walk_in_waitlist(store,waiting.WalkInWaitlistRequest(request_key=key,party_size=p.party_size,contact_name=p.contact_name),actor)
    elif isinstance(p,EditWaiting): waiting.edit_waitlist_entry(store,p.entry_id,p.changes,actor)
    elif isinstance(p,ExpireCall): waiting.expire_waitlist_call(store,p.entry_id,actor)
    elif isinstance(p,ExpireArrival): reservations.expire_reservation_grace(store,p.reservation_id,actor)
    return {}
