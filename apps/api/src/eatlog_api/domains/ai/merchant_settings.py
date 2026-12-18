"""Prepare staff setting changes against the same locked records as the settings screen."""
import hashlib
import re
from datetime import date, time
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter

from .. import store_hours as hours, store_layout as layout, store_menu as menu
from .. import store_policies as policies, store_settings as settings
from ..store_visit_writes import authorize
from .. import store_campaigns as campaigns, store_memberships as memberships


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Basic(Proposal):
    action: Literal["update_settings"]
    changes: settings.BasicStoreUpdate


class AddMenu(Proposal):
    action: Literal["create_menu_item"]
    changes: menu.MenuCreate


class EditMenu(Proposal):
    action: Literal["update_menu_item"]
    menu_id: UUID
    changes: menu.MenuUpdate


class DeleteMenu(Proposal):
    action: Literal["delete_menu_item"]
    menu_id: UUID


class AddTable(Proposal):
    action: Literal["create_table"]
    changes: layout.TableCreate


class EditTable(Proposal):
    action: Literal["update_table"]
    table_id: UUID
    changes: layout.TableUpdate


class PolicyChanges(Proposal):
    reservation_enabled: bool | None = None
    waitlist_enabled: bool | None = None
    slot_minutes: int | None = None
    occupancy_minutes: int | None = None
    no_show_grace_minutes: int | None = None
    waitlist_call_grace_minutes: int | None = None


class ChangePolicy(Proposal):
    action: Literal["publish_policy"]
    changes: PolicyChanges
    effective_from: AwareDatetime | None = None


class ExceptionDay(Proposal):
    action: Literal["put_exception"]
    service_date: date
    changes: hours.DateException


class DeleteException(Proposal):
    action: Literal["delete_exception"]
    service_date: date


class LegacyWeekly(Proposal):
    action: Literal["replace_weekly_hours"]
    weekdays: list[Annotated[int, Field(ge=0, le=6)]] = Field(min_length=1, max_length=7)
    period_kind: Literal["open", "break"]
    periods: list[hours.WeeklyPeriod] = Field(max_length=70)


Day = Literal["월", "화", "수", "목", "금", "토", "일"]
DAYS = "월화수목금토일"


class WeeklyEdit(Proposal):
    days: Literal["영업일", "평일", "주말"] | list[Day] = Field(
        description="기존 영업일 전체, 평일(월~금), 주말(토·일)은 그룹명 그대로 사용. 특정 요일만 배열로 지정.")
    operation: Literal["open", "close", "reopen", "break", "add_break", "clear_break"] = Field(
        description="영업시간 수정(open)은 요청한 시각만, 정기휴무(close)는 시간 생략. 휴무 해제(reopen)는 명시한 요일과 양쪽 시각 필수. break는 교체, add_break는 추가.")
    starts_at: time | None = None
    ends_at: time | None = None
    crosses_midnight: bool | None = None


class Weekly(Proposal):
    action: Literal["replace_weekly_hours"]
    edits: list[WeeklyEdit] = Field(min_length=1, max_length=21,
        description="한 요청의 변경 사항만 모두 포함. 현 시간표를 복사하지 말 것. 날짜별 예외는 별도 처리.")


def verify_weekly_scope(message, request):
    """Check literal day constraints before preview. Never silently rewrite a model proposal."""
    proposal = Weekly.model_validate(request)
    days = set(re.findall(r"([월화수목금토일])\s*요일", message))
    groups = set(re.findall(r"평일|주말|영업일", message))
    if len(days) == 1 and not groups and not re.search(r"[~～·,/]|부터|까지|제외|빼고|말고", message):
        if any(isinstance(e.days, str) or set(e.days) != days for e in proposal.edits):
            raise HTTPException(422, detail={"code":"AI_HOURS_DAY_MISMATCH"})
    if len(groups) == 1 and not days and not re.search(r"제외|빼고|말고", message):
        if any(not isinstance(e.days, str) or e.days not in groups for e in proposal.edits):
            raise HTTPException(422, detail={"code":"AI_HOURS_DAY_MISMATCH"})


def weekly_patch(current, edits):
    rows = [dict(row) for row in current]
    opened = {r["weekday"] for r in current if r["period_kind"] == "open"}
    groups = {"평일": set(range(5)), "주말": {5, 6}, "영업일": opened}
    touched = set()
    def reject():
        raise HTTPException(422, detail={"code":"AI_HOURS_SCOPE_MISMATCH"})

    for edit in edits:
        op = edit.operation
        if isinstance(edit.days, str):
            if op == "reopen":
                reject()
            days = groups[edit.days] & opened
        else:
            days = {DAYS.index(day) for day in edit.days}
        if not days:
            reject()
        kind = "open" if op in ("open", "close", "reopen") else "break"
        for day in sorted(days):
            if (day, kind) in touched and op != "add_break":
                reject()
            touched.add((day, kind))
            matching = [r for r in rows if r["weekday"] == day and r["period_kind"] == kind]
            if op in ("close", "clear_break"):
                if any(x is not None for x in (edit.starts_at, edit.ends_at, edit.crosses_midnight)):
                    reject()
                rows = [r for r in rows if r["weekday"] != day or (op != "close" and r["period_kind"] != kind)]
            elif op == "open":
                if not matching or (edit.starts_at is None and edit.ends_at is None):
                    reject()
                # Adjust outer boundaries only. Never collapse split service intervals.
                if edit.starts_at is not None:
                    matching[0]["starts_at"] = edit.starts_at
                if edit.ends_at is not None:
                    matching[-1]["ends_at"] = edit.ends_at
                    if edit.crosses_midnight is not None:
                        matching[-1]["crosses_midnight"] = edit.crosses_midnight
            else:
                if edit.starts_at is None or edit.ends_at is None or (op == "reopen" and matching):
                    reject()
                if op == "break":
                    rows = [r for r in rows if r not in matching]
                rows.append(dict(weekday=day, period_kind=kind, starts_at=edit.starts_at,
                                 ends_at=edit.ends_at, crosses_midnight=bool(edit.crosses_midnight)))
    rows.sort(key=lambda r: (r["weekday"], r["starts_at"], r["period_kind"]))
    return hours.WeeklySchedule(periods=rows), sorted({day for day, _ in touched})


def describe_week(rows, days):
    descriptions = []
    for day in days:
        periods = [("브레이크 " if r["period_kind"] == "break" else "") +
                   f"{r['starts_at']:%H:%M}~" + ("다음 날 " if r["crosses_midnight"] else "") +
                   f"{r['ends_at']:%H:%M}" for r in rows if r["weekday"] == day]
        descriptions.append(DAYS[day] + "요일 " + (" / ".join(periods) or "정기휴무"))
    return ", ".join(descriptions)


class EarnRate(Proposal):
    action: Literal["update_membership_earn_rate"]
    changes: memberships.MembershipSettings


class Visibility(Proposal):
    action: Literal["set_campaign_app_visibility"]
    campaign_title: str = Field(min_length=1, max_length=120)
    app_visible: bool


class IssueCampaign(Proposal):
    action: Literal["issue_campaign_coupons"]
    campaign_title: str = Field(min_length=1, max_length=120)
    audience: Literal["all_active_unissued_members"]
    coupon: campaigns.CouponTerms


BENEFIT_PERMISSIONS = {"update_membership_earn_rate": "stores.settings.manage",
                       "set_campaign_app_visibility": "crm.campaigns.write", "issue_campaign_coupons": "crm.campaigns.write"}


adapter = TypeAdapter(Annotated[EarnRate | Visibility | IssueCampaign | Basic | AddMenu | EditMenu | DeleteMenu | AddTable | EditTable | ChangePolicy | ExceptionDay | DeleteException | Weekly, Field(discriminator="action")])
MESSAGES = {"update_membership_earn_rate":"멤버십 적립 기준이 변경되었습니다.",
            "set_campaign_app_visibility":"캠페인 앱 공개 설정이 변경되었습니다.",
            "issue_campaign_coupons":"확인한 회원에게 캠페인 쿠폰이 발급되었습니다.", "delete_menu_item":"메뉴가 삭제되었습니다.","update_settings":"매장 기본 정보가 변경되었습니다.", "create_menu_item":"메뉴가 등록되었습니다.",
            "update_menu_item":"메뉴 정보가 수정되었습니다.", "create_table":"테이블이 등록되었습니다.",
            "update_table":"테이블 정보가 변경되었습니다.", "publish_policy":"운영 정책이 변경되었습니다.",
            "put_exception":"예외 영업일이 저장되었습니다.", "delete_exception":"예외 영업일이 삭제되었습니다.",
            "replace_weekly_hours":"주간 영업시간이 변경되었습니다."}
POLICY_FIELDS = (*PolicyChanges.model_fields, "confirmation_mode", "booking_unit")


def benefit_preview(conn, store_id, account_id, proposal):
    from .write_prepare import existing_preview
    authorize(conn, account_id, store_id, BENEFIT_PERMISSIONS[proposal.action])
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
    if isinstance(proposal, EarnRate):
        store = conn.execute("SELECT name,membership_earn_rate_bps FROM stores WHERE id=%s FOR UPDATE", (store_id,)).fetchone()
        before = {"매장": store["name"], "적립률 (bp, 100bp=1%)": store["membership_earn_rate_bps"]}
        after = {**before, "적립률 (bp, 100bp=1%)": proposal.changes.earn_rate_bps}
        return existing_preview(proposal.action, "향후 적립 기준 변경 확인", before, after), proposal, None
    rows = conn.execute("""SELECT *,statement_timestamp() AS observed FROM store_campaigns
                        WHERE store_id=%s AND title=%s AND status<>'cancelled' ORDER BY id FOR UPDATE""",
                        (store_id, proposal.campaign_title)).fetchall()
    if len(rows) != 1:
        raise HTTPException(409, detail={"code":"AI_CAMPAIGN_TARGET_AMBIGUOUS"})
    row = rows[0]
    before = {"캠페인": row["title"], "상태": row["status"], "종료": row["ends_at"], "공개": row["app_visible"]}
    after = dict(before)
    model = None
    if isinstance(proposal, Visibility):
        if proposal.app_visible and (row["status"] != "active" or row["ends_at"] <= row["observed"]):
            raise HTTPException(409, detail={"code":"CAMPAIGN_NOT_PUBLISHABLE"})
        after["공개"] = proposal.app_visible
    else:
        if row["ends_at"] <= row["observed"]:
            raise HTTPException(409, detail={"code":"CAMPAIGN_ENDED"})
        targets = conn.execute("""SELECT m.id FROM store_memberships m WHERE m.store_id=%s AND m.status='active'
                AND NOT EXISTS (SELECT 1 FROM issued_coupons c WHERE c.store_id=m.store_id AND c.membership_id=m.id
                                AND c.campaign_id=%s) ORDER BY m.id LIMIT 101 FOR UPDATE OF m""", (store_id,row["id"])).fetchall()
        if not 1 <= len(targets) <= 100:
            raise HTTPException(409, detail={"code":"AI_CAMPAIGN_RECIPIENT_SCOPE"})
        ids = [m["id"] for m in targets]
        model = campaigns.CampaignIssue(coupon=proposal.coupon, member_ids=ids)
        terms = campaigns.checked_terms(model.coupon, ids)
        if row["coupon_name"] is not None and (row["coupon_name"],row["discount_amount"],row["minimum_payment_amount"]) != terms:
            raise HTTPException(409, detail={"code":"CAMPAIGN_COUPON_TERMS_LOCKED"})
        after.update({"수신 대상":"이 캠페인 쿠폰 발급 이력이 없는 활성 회원 전체", "회원 수":len(ids),
                      "쿠폰":terms[0], "할인액":terms[1], "최소 결제액":terms[2]})
    preview = existing_preview(proposal.action, "캠페인 변경 확인", before, after)
    signature = [str(row["id"]),str(row["updated_at"])] + ([str(member) for member in model.member_ids] if model else [])
    preview["scope_digest"] = hashlib.sha256("|".join(signature).encode()).hexdigest()
    return preview, proposal, (row["id"], model)


def prepare(conn, store_id, account_id, request, key):
    from .write_prepare import existing_preview
    if request.get("action") in BENEFIT_PERMISSIONS:
        return benefit_preview(conn, store_id, account_id, adapter.validate_python(request))
    authorize(conn, account_id, store_id, "stores.settings.read")
    staff = authorize(conn, account_id, store_id, "stores.settings.manage")
    store = settings.read_settings(conn, store_id, staff["role_code"])
    # Pending approvals created before the named-day contract keep their original snapshot.
    proposal = (LegacyWeekly.model_validate(request) if request.get("action") == "replace_weekly_hours" and "weekdays" in request
                else adapter.validate_python(request))
    action = proposal.action
    old = {}
    target = store["name"]
    model = getattr(proposal, "changes", None)
    changes = model.model_dump(exclude_unset=True) if model else {}
    if isinstance(proposal, (AddMenu, EditMenu, DeleteMenu)):
        # The menu service uses this same transaction lock when moving the representative flag.
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s::text,0))", (store_id,))
    if "image_asset_id" in changes:
        raise HTTPException(422, detail={"code":"USE_MENU_IMAGE_SCREEN"})
    if isinstance(proposal, Basic):
        old = store
    elif isinstance(proposal, DeleteMenu):
        old=menu.read_menu(conn,store_id,proposal.menu_id)
        if old["image_asset_id"] is not None:
            raise HTTPException(409,detail={"code":"USE_MENU_IMAGE_SCREEN"})
        target=old["name"]
        changes={"name":None,"description":None,"current_price":None,"is_active":False}
    elif isinstance(proposal, EditMenu):
        old = menu.read_menu(conn, store_id, proposal.menu_id)
        target = old["name"]
    elif isinstance(proposal, EditTable):
        old = layout.table_row(conn, store_id, proposal.table_id)
        target = old["label"]
    elif isinstance(proposal, ChangePolicy):
        state = policies.list_policies(conn, store_id)
        old = state["current_policy"]
        if not old or state["pending_policy"] or not changes or any(v is None for v in changes.values()):
            raise HTTPException(409, detail={"code":"AI_POLICY_REVIEW_REQUIRED"})
        model = policies.PublishPolicy(request_key=key, activation="scheduled" if proposal.effective_from else "now",
                    effective_from=proposal.effective_from, **{**{k:old[k] for k in POLICY_FIELDS}, **changes})
        if proposal.effective_from:
            if proposal.effective_from <= conn.execute("SELECT statement_timestamp() AS now").fetchone()["now"]:
                raise HTTPException(409,detail={"code":"AI_POLICY_START_ELAPSED"})
            changes["effective_from"]=proposal.effective_from
    elif isinstance(proposal, (ExceptionDay, DeleteException)):
        target = proposal.service_date.isoformat()
        old = next((r for r in hours.read_hours(conn,store_id)["exceptions"] if r["service_date"]==proposal.service_date), {})
        if isinstance(proposal, DeleteException) and not old:
            raise HTTPException(404, detail={"code":"HOURS_EXCEPTION_NOT_FOUND"})
        # PUT replaces a whole day's exception; include every field in the approval.
        if model and old and "note" not in model.model_fields_set:
            model = model.model_copy(update={"note":old["note"]})
        changes = model.model_dump() if model else {k:None for k in ("is_closed","starts_at","ends_at","note")}
    elif isinstance(proposal, Weekly):
        current = hours.read_hours(conn,store_id)["periods"]
        model, days = weekly_patch(current, proposal.edits)
        target = "·".join(DAYS[d] for d in days) + " 주간 일정"
        old = {"periods":describe_week(current,days)}
        changes = {"periods":describe_week(model.model_dump()["periods"],days)}
    elif isinstance(proposal, LegacyWeekly):
        days = set(proposal.weekdays)
        def selected(row):
            return row["weekday"] in days and row["period_kind"]==proposal.period_kind
        additions = [p.model_dump() for p in proposal.periods]
        if not all(selected(row) for row in additions):
            raise HTTPException(422, detail={"code":"AI_HOURS_SCOPE_MISMATCH"})
        current = hours.read_hours(conn,store_id)["periods"]
        model = hours.WeeklySchedule(periods=[row for row in current if not selected(row)]+additions)
        def describe(rows):
            return ", ".join(f"{'월화수목금토일'[r['weekday']]} {r['starts_at']:%H:%M}~{r['ends_at']:%H:%M}" for r in rows) or "없음"
        target = "·".join("월화수목금토일"[d] for d in sorted(days)) + (" 영업시간" if proposal.period_kind=="open" else " 브레이크타임")
        old = {"periods":describe([r for r in current if selected(r)])}
        changes = {"periods":describe(additions)}
    if isinstance(proposal, (AddMenu, EditMenu)) and changes.get("is_representative"):
        current = conn.execute("SELECT id, name FROM menu_items WHERE store_id=%s AND is_representative",
                               (store_id,)).fetchone()
        old = {**old, "기존 대표 메뉴": f"{current['name']} ({current['id']})" if current else "없음"}
        changes["기존 대표 메뉴"] = changes.get("name", target)
    elif old.get("is_representative") and (
        isinstance(proposal, DeleteMenu) or changes.get("is_active") is False
        or changes.get("currency", old.get("currency")) != "KRW"
    ):
        changes["is_representative"] = False
    before = {"store_name":store["name"], "target_name":target, **{k:old.get(k) for k in changes}}
    after = {**before, **changes}
    return existing_preview(action, "매장 설정 변경 확인", before, after), proposal, model


def execute(conn, store_id, account_id, request, key):
    preview, p, model = prepare(conn, store_id, account_id, request, key)
    account = {"id":account_id}
    if isinstance(p, EarnRate):
        memberships.update_membership_settings(store_id, p.changes, account)
    elif isinstance(p, Visibility):
        campaigns.change_app_visibility(store_id, model[0], campaigns.CampaignAppVisibility(app_visible=p.app_visible), account)
    elif isinstance(p, IssueCampaign):
        campaigns.issue_campaign(store_id, model[0], model[1], account)
    elif isinstance(p, Basic):
        settings.update_settings(store_id,model,account)
    elif isinstance(p, AddMenu):
        menu.create_menu_item(store_id,model,account)
    elif isinstance(p, DeleteMenu):
        menu.delete_menu_item(store_id,p.menu_id,account)
    elif isinstance(p, EditMenu):
        menu.update_menu_item(store_id,p.menu_id,model,account)
    elif isinstance(p, AddTable):
        layout.create_table(store_id,model,account)
    elif isinstance(p, EditTable):
        layout.update_table(store_id,p.table_id,model,account)
    elif isinstance(p, ChangePolicy):
        policies.publish_policy(store_id,model,account)
    elif isinstance(p, (Weekly, LegacyWeekly)):
        hours.replace_weekly_hours(store_id,model,account)
    elif isinstance(p, ExceptionDay):
        hours.put_exception(store_id,p.service_date,model,account)
    elif isinstance(p, DeleteException):
        hours.delete_exception(store_id,p.service_date,account)
    if isinstance(p, (Basic, Weekly, LegacyWeekly, ExceptionDay, DeleteException)):
        from .merchant.store_reads import get_own_store_operations
        from .read_views import project
        report = get_own_store_operations(account_id, store_id)
        report["hours_as_of"] = conn.execute("SELECT clock_timestamp() AS at").fetchone()["at"].isoformat()
        receipt = {"updated_view": project("get_own_store_operations", report)}
        if isinstance(p, Weekly):
            receipt["summary"] = "주간 영업시간 변경 결과 · " + preview["after"]["periods"]
        if isinstance(p, LegacyWeekly) and len(set(p.weekdays)) == 1:
            windows = [row for row in report["weekly_hours"]
                       if row["weekday"] == p.weekdays[0] and row["kind"] == p.period_kind]
            if len(windows) == 1:
                start, end = (windows[0][key][:5] for key in ("starts_at", "ends_at"))
                day = "월화수목금토일"[p.weekdays[0]]
                label = "영업시간" if p.period_kind == "open" else "브레이크타임"
                next_day = "다음 날 " if windows[0]["crosses_midnight"] else ""
                receipt["summary"] = f"{day}요일 {label}이 {start}~{next_day}{end}로 변경되었습니다."
        return receipt
    return {}
