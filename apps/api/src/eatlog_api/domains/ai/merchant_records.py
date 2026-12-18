"""Staff confirmation adapters for individual records, with scoped snapshots."""
from typing import Annotated, Literal
from uuid import UUID
from datetime import timedelta

from fastapi import HTTPException
from pydantic import AwareDatetime, Field, TypeAdapter
from .. import complaints, review_replies as replies, store_crm as crm, store_visit_writes as visits
from .. import store_reservation_writes as reservations, store_waitlist_calls as waiting
from ..store_visit_writes import authorize
from .merchant_settings import Proposal
from .. import store_feedback_notifications as feedback, store_staff
from .. import store_campaigns as campaigns


class RegisterPosArrival(Proposal):
    action: Literal["register_pos_arrival"]
    party_size: int = Field(strict=True,gt=0,le=2147483647)


class CallReservation(Proposal):
    action: Literal["call_reservation"]
    reservation_id: UUID


class CallPosArrival(Proposal):
    action: Literal["call_pos_arrival"]
    arrival_id: UUID
    table_id: UUID


class ExpirePosArrival(Proposal):
    action: Literal["expire_pos_arrival"]
    arrival_id: UUID


class AdmitPosArrival(Proposal):
    action: Literal["admit_pos_arrival"]
    arrival_id: UUID


class CreateCampaign(Proposal):
    action: Literal["create_campaign"]
    title: str = Field(min_length=1,max_length=120)
    description: str = Field(default="",max_length=2000)
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    coupon: campaigns.CouponTerms | None = None


class CreateFolder(Proposal):
    action: Literal["create_folder"]
    name: str


class RenameFolder(Proposal):
    action: Literal["rename_folder"]
    category_id: UUID
    name: str


class DeleteFolder(Proposal):
    action: Literal["delete_folder"]
    category_id: UUID


class RenameRecord(Proposal):
    action: Literal["rename_record"]
    record_id: UUID
    title: str


class PutCategory(Proposal):
    action: Literal["put_category"]
    record_id: UUID
    category_id: UUID


class RemoveCategory(Proposal):
    action: Literal["remove_category"]
    record_id: UUID


class RevokeInvitation(Proposal):
    action: Literal["revoke_staff_invitation"]
    invitation_id: UUID


class ReadFeedback(Proposal):
    action: Literal["mark_review_read", "mark_complaint_read"]
    record_id: UUID


def check_access(conn, account, store, permission):
    if permission == "staff.owner":
        return store_staff.owner(conn, store, account)
    return authorize(conn, account, store, permission)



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


class ChangeUnpaidLine(Proposal):
    action: Literal["change_unpaid_line"]
    visit_id: UUID
    order_id: UUID
    order_item_id: UUID
    expected_revision: int = Field(ge=0,strict=True)
    quantity: int = Field(ge=0,le=9999999,strict=True)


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


adapter=TypeAdapter(Annotated[ChangeUnpaidLine|RegisterPosArrival|CallReservation|CallPosArrival|ExpirePosArrival|AdmitPosArrival|CreateCampaign|CreateFolder|RenameFolder|DeleteFolder|RenameRecord|PutCategory|RemoveCategory|RevokeInvitation|ReadFeedback|InquiryMessage|Resolve|Reply|DeleteReply|AddNote|EditNote|SeatWalkIn|NewOrder|ChangeOrder|CancelOrder|Depart|RegisterWaiting|EditWaiting|ExpireCall|ExpireArrival,Field(discriminator="action")])
ACTIONS={
    "change_unpaid_line":("pos.manage","미결제 주문 항목을 변경했습니다."),
    "register_pos_arrival":("seating.manage","현장 접수 등록 처리가 완료되었습니다."),
    "call_reservation":("reservations.manage","예약 고객을 호출했습니다."),
    "call_pos_arrival":("seating.manage","현장 접수 호출 처리가 완료되었습니다."),
    "expire_pos_arrival":("seating.manage","현장 호출 만료 처리가 완료되었습니다."),
    "admit_pos_arrival":("seating.manage","현장 접수 입장 처리가 완료되었습니다."),
    "create_campaign":("crm.campaigns.write","캠페인 생성 처리가 완료되었습니다."),
    "create_folder":("reports.read","폴더 생성 처리가 완료되었습니다."),
    "rename_folder":("reports.read","폴더 이름 변경 처리가 완료되었습니다."),
    "delete_folder":("reports.read","폴더 삭제 처리가 완료되었습니다."),
    "rename_record":("reports.read","대화 제목 변경 처리가 완료되었습니다."),
    "put_category":("reports.read","대화 폴더 지정 처리가 완료되었습니다."),
    "remove_category":("reports.read","대화 분류 해제 처리가 완료되었습니다."),

    "revoke_staff_invitation":("staff.owner","직원 초대가 철회되었습니다."),
    "mark_review_read":("reviews.read","리뷰를 읽음 처리했습니다."),
    "mark_complaint_read":("complaints.read","문의를 읽음 처리했습니다."),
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
    from .. import store_ai_conversation_categories as folders
    from .write_prepare import existing_preview
    p=adapter.validate_python(request)
    staff=check_access(conn,account,store,ACTIONS[p.action][0])
    row=conn.execute("SELECT name,statement_timestamp() AS now FROM stores WHERE id=%s",(store,)).fetchone()
    before={"store_name":row["name"]}
    after={}
    if isinstance(p, CreateCampaign):
        if not p.title.strip() or p.starts_at >= p.ends_at or p.ends_at <= row["now"]:
            conflict()
        after.update(subject=p.title.strip(), body=p.description.strip(), starts_at=p.starts_at,
                     ends_at=p.ends_at, state_label="생성만 진행 · 쿠폰 발급 및 앱 공개 제외")
        if p.coupon:
            name,discount,minimum=campaigns.checked_terms(p.coupon,[])
            after.update(coupon_name=name,discount_amount=discount,minimum_payment_amount=minimum)
    elif isinstance(p, (CreateFolder,RenameFolder,DeleteFolder,PutCategory,RemoveCategory,RenameRecord)):
        if isinstance(p,(CreateFolder,RenameFolder,DeleteFolder)):
            folders.require_owner(conn,account,store)
        if isinstance(p,(PutCategory,RemoveCategory,RenameRecord)):
            rec=conn.execute("""SELECT title,category_id,created_at FROM crm_ai_conversation_records
                WHERE store_id=%s AND account_id=%s AND id=%s AND has_messages FOR UPDATE""",
                (store,account,p.record_id)).fetchone()
            if not rec or (isinstance(p,RemoveCategory) and not rec["category_id"]):
                conflict()
            before.update(subject=rec["title"],created_at=rec["created_at"],target_ref=str(p.record_id)[-8:])
            before["folder_label"]="미분류"
            if rec["category_id"]:
                old=conn.execute("SELECT name FROM crm_ai_categories WHERE store_id=%s AND id=%s FOR SHARE",
                                 (store,rec["category_id"])).fetchone()
                if not old:
                    conflict()
                before["folder_label"]=old["name"]
        if isinstance(p,(RenameFolder,DeleteFolder,PutCategory)):
            folder=conn.execute("SELECT name,updated_at FROM crm_ai_categories WHERE store_id=%s AND id=%s FOR UPDATE",
                                (store,p.category_id)).fetchone()
            if not folder:
                conflict()
            if isinstance(p,PutCategory):
                after["folder_label"]=folder["name"]
            else:
                before.update(folder_label=folder["name"],folder_modified=folder["updated_at"])
        if isinstance(p,(CreateFolder,RenameFolder)):
            after["folder_label"]=folders.FolderBody(name=p.name).name
        elif isinstance(p,DeleteFolder):
            if conn.execute("SELECT 1 FROM crm_ai_conversation_records WHERE store_id=%s AND category_id=%s LIMIT 1",
                            (store,p.category_id)).fetchone():
                conflict()
            after["state_label"]="빈 폴더 삭제"
        elif isinstance(p,RemoveCategory):
            after["folder_label"]="미분류"
        elif isinstance(p,RenameRecord):
            after["subject"]=folders.TitleBody(title=p.title).title
    elif isinstance(p,RegisterPosArrival):
        after.update(party_size=p.party_size,state_label="현장 접수 대기")
    elif isinstance(p,CallReservation):
        authorize(conn,account,store,"seating.manage")
        reservation=reservations.lock_reservation(conn,store,p.reservation_id)
        if reservation["status"] not in ("confirmed","grace_expired"):
            conflict()
        seats=conn.execute("""SELECT s.resource_id,r.label FROM seat_allocations s
            JOIN seating_resources r ON (s.store_id,s.resource_id)=(r.store_id,r.id)
            WHERE s.store_id=%s AND s.reservation_id=%s AND s.is_blocking
            AND s.visit_id IS NULL FOR UPDATE OF s""",(store,p.reservation_id)).fetchall()
        if len(seats)!=1:
            conflict()
        arrival=conn.execute("""SELECT called_at,cancelled_at,visit_id FROM pos_arrivals
            WHERE store_id=%s AND reservation_id=%s FOR UPDATE""",(store,p.reservation_id)).fetchone()
        if arrival and (arrival["called_at"] or arrival["cancelled_at"] or arrival["visit_id"]):
            conflict()
        before.update(scheduled_start=reservation["scheduled_start"],party_size=reservation["party_size"],
                      target_ref=str(p.reservation_id)[-8:],status=reservation["status"],
                      table_id=seats[0]["resource_id"],table_label=seats[0]["label"])
        after.update(state_label="예약 고객 호출")
    elif isinstance(p,(CallPosArrival,ExpirePosArrival,AdmitPosArrival)):
        item=conn.execute("""SELECT registered_at,party_size,receipt_number,called_at,call_expires_at
            FROM pos_arrivals WHERE store_id=%s AND id=%s AND visit_id IS NULL AND cancelled_at IS NULL
            AND kind='walk_in' FOR UPDATE""",(store,p.arrival_id)).fetchone()
        if not item:
            conflict()
        before.update(registered_at=item["registered_at"],party_size=item["party_size"],
                      target_ref=str(p.arrival_id)[-8:],receipt_number=item["receipt_number"])
        if isinstance(p,CallPosArrival):
            if item["called_at"]:
                conflict()
            table=next((t for t in visits.list_pos_tables(store,{"id":account}) if t["table_id"]==p.table_id),None)
            if not table or not table["min_capacity"] <= item["party_size"] <= table["max_capacity"] or table["pos_state"]!="empty":
                conflict()
            after.update(table_label=table["label"],state_label="호출")
        else:
            expires=item["call_expires_at"]
            expired=isinstance(p,ExpirePosArrival)
            if not item["called_at"] or not expires or (expires<=row["now"]) != expired:
                conflict()
            hold=conn.execute("""SELECT r.label,r.id FROM seat_allocations s JOIN seating_resources r
                ON (s.store_id,s.resource_id)=(r.store_id,r.id) WHERE s.store_id=%s AND s.pos_arrival_id=%s
                AND s.is_blocking FOR UPDATE""",(store,p.arrival_id)).fetchone()
            if not hold:
                conflict()
            before.update(table_label=hold["label"],table_ref=str(hold["id"])[-8:],called_until=expires)
            after["state_label"]="호출 만료" if expired else "입장"
    elif isinstance(p, RevokeInvitation):
        invite = conn.execute(
            """SELECT role_code,created_at,expires_at FROM store_staff_invitations
               WHERE store_id=%s AND id=%s AND status='pending'
                 AND expires_at>clock_timestamp() FOR UPDATE""", (store,p.invitation_id)).fetchone()
        if not invite:
            conflict()
        before.update(role_label={"hall":"홀","manager":"관리자","finance":"재무","kitchen":"주방"}[invite["role_code"]],
                      created_at=invite["created_at"], invitation_expires_at=invite["expires_at"],
                      target_ref=str(p.invitation_id)[-8:], state_label="초대 대기")
        after["state_label"]="초대 철회"
    elif isinstance(p, ReadFeedback):
        review = p.action == "mark_review_read"
        sql = ("""SELECT r.created_at FROM reviews r WHERE r.id=%s AND r.store_id=%s AND r.status='published'
                   AND NOT EXISTS (SELECT 1 FROM store_review_reads WHERE review_id=r.id AND account_id=%s)
                   FOR UPDATE""" if review else
               """SELECT c.created_at FROM complaints c WHERE c.id=%s AND c.store_id=%s
                   AND NOT EXISTS (SELECT 1 FROM store_complaint_reads WHERE complaint_id=c.id AND account_id=%s)
                   FOR UPDATE""")
        item=conn.execute(sql,(p.record_id,store,account)).fetchone()
        if not item:
            conflict()
        before.update(created_at=item["created_at"], target_ref=str(p.record_id)[-8:], state_label="읽지 않음")
        after["state_label"]="읽음"
    elif isinstance(p,(InquiryMessage,Resolve)):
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
    elif isinstance(p,ChangeUnpaidLine):
        from decimal import Decimal
        visit=visits.visit_for_store(conn,store,p.visit_id)
        order=conn.execute("""SELECT revision FROM sales_orders WHERE store_id=%s AND id=%s
            AND visit_id=%s AND status='placed' AND origin='virtual_pos' FOR UPDATE""",
            (store,p.order_id,p.visit_id)).fetchone()
        if not order or visit["status"]!="arrived" or order["revision"]!=p.expected_revision:
            conflict()
        snapshot=visits.order_snapshot(conn,p.order_id,store)
        item=next((x for x in snapshot["items"] if x["id"]==str(p.order_item_id)),None)
        if not item or item["status"]=="cancelled" or Decimal(item["discount_amount"]) or Decimal(item["quantity"])==p.quantity:
            conflict()
        if conn.execute("SELECT 1 FROM payment_item_allocations WHERE store_id=%s AND order_item_id=%s LIMIT 1",
                        (store,p.order_item_id)).fetchone():
            conflict()
        state=visits.visit_state(conn,visit)
        label=conn.execute("SELECT label FROM seating_resources WHERE store_id=%s AND id=%s",
                           (store,state.table_id)).fetchone()["label"]
        before.update(table_label=label,registered_at=visit["arrived_at"],subject=item["name"],
                      target_ref=str(p.order_item_id)[-8:],body=f"{item['quantity']}개 · {item['line_amount']} {snapshot['currency']}")
        after["body"]=f"{p.quantity}개 · {Decimal(item['unit_price'])*p.quantity} {snapshot['currency']}"
        if p.quantity==0:
            after["state_label"]="항목 삭제 · 마지막 항목이면 주문 취소"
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
            after["status"]="call_expired"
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


def execute(store, account_id, request, key, *, preview=None):
    p=adapter.validate_python(request)
    from .. import store_ai_conversation_categories as folders
    actor={"id":account_id}
    if isinstance(p,CreateCampaign):
        campaigns.create_campaign(store,campaigns.CampaignDraft(request_key=key,**p.model_dump(exclude={"action"})),actor)
    elif isinstance(p,CreateFolder):
        folders.create_folder(store,folders.FolderBody(name=p.name),actor)
    elif isinstance(p,RenameFolder):
        folders.rename_folder(store,p.category_id,folders.FolderBody(name=p.name),actor)
    elif isinstance(p,DeleteFolder):
        folders.delete_folder(store,p.category_id,actor)
    elif isinstance(p,PutCategory):
        folders.put_category(store,p.record_id,folders.CategoryBody(category_id=p.category_id),actor)
    elif isinstance(p,RemoveCategory):
        folders.remove_category(store,p.record_id,actor)
    elif isinstance(p,RenameRecord):
        folders.rename_record(store,p.record_id,folders.TitleBody(title=p.title),actor)
    elif isinstance(p,RegisterPosArrival):
        visits.register_walk_in_arrival(store,visits.PosArrivalRequest(source_key=str(key),party_size=p.party_size),actor)
    elif isinstance(p,CallReservation):
        # Approval re-locked the booking and compared the assigned table with the original snapshot.
        from ... import auth
        with auth.connection() as conn:
            arrival=conn.execute("""SELECT id FROM pos_arrivals WHERE store_id=%s AND reservation_id=%s""",
                                 (store,p.reservation_id)).fetchone()
        result=visits.call_pos_arrival(store,arrival["id"] if arrival else p.reservation_id,
            visits.PosArrivalCallRequest(table_id=preview["before"]["table_id"]),actor)
        if result.get("deferred") or not result.get("called_at"):
            conflict()
    elif isinstance(p,CallPosArrival):
        visits.call_pos_arrival(store,p.arrival_id,visits.PosArrivalCallRequest(table_id=p.table_id),actor)
    elif isinstance(p,(ExpirePosArrival,AdmitPosArrival)):
        fn=visits.expire_pos_arrival if isinstance(p,ExpirePosArrival) else visits.admit_pos_arrival
        fn(store,p.arrival_id,actor)
    elif isinstance(p, RevokeInvitation):
        store_staff.revoke_invitation(store, p.invitation_id, actor)
    elif isinstance(p, ReadFeedback):
        mark = feedback.read_review if p.action == "mark_review_read" else feedback.read_complaint
        mark(store, p.record_id, actor)
    elif isinstance(p,InquiryMessage):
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
    elif isinstance(p,ChangeUnpaidLine):
        visits.change_unpaid_order_item(store,p.visit_id,p.order_id,p.order_item_id,
            visits.OrderLineChangeRequest(source_key=str(key),expected_revision=p.expected_revision,quantity=p.quantity),actor)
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
