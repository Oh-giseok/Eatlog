"""Prepare staff setting changes against the same locked records as the settings screen."""
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter

from .. import store_hours as hours, store_layout as layout, store_menu as menu
from .. import store_policies as policies, store_settings as settings
from ..store_visit_writes import authorize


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


class Weekly(Proposal):
    action: Literal["replace_weekly_hours"]
    weekdays: list[Annotated[int, Field(ge=0, le=6)]] = Field(min_length=1, max_length=7)
    period_kind: Literal["open", "break"]
    periods: list[hours.WeeklyPeriod] = Field(max_length=70)


adapter = TypeAdapter(Annotated[Basic | AddMenu | EditMenu | DeleteMenu | AddTable | EditTable | ChangePolicy | ExceptionDay | DeleteException | Weekly, Field(discriminator="action")])
MESSAGES = {"delete_menu_item":"메뉴가 삭제되었습니다.","update_settings":"매장 기본 정보가 변경되었습니다.", "create_menu_item":"메뉴가 등록되었습니다.",
            "update_menu_item":"메뉴 정보가 수정되었습니다.", "create_table":"테이블이 등록되었습니다.",
            "update_table":"테이블 정보가 변경되었습니다.", "publish_policy":"운영 정책이 변경되었습니다.",
            "put_exception":"예외 영업일이 저장되었습니다.", "delete_exception":"예외 영업일이 삭제되었습니다.",
            "replace_weekly_hours":"주간 영업시간이 변경되었습니다."}
POLICY_FIELDS = (*PolicyChanges.model_fields, "confirmation_mode", "booking_unit")


def prepare(conn, store_id, account_id, request, key):
    from .write_prepare import existing_preview
    authorize(conn, account_id, store_id, "stores.settings.read")
    staff = authorize(conn, account_id, store_id, "stores.settings.manage")
    store = settings.read_settings(conn, store_id, staff["role_code"])
    proposal = adapter.validate_python(request)
    action = proposal.action
    old = {}
    target = store["name"]
    model = getattr(proposal, "changes", None)
    changes = model.model_dump(exclude_unset=True) if model else {}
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
    before = {"store_name":store["name"], "target_name":target, **{k:old.get(k) for k in changes}}
    after = {**before, **changes}
    return existing_preview(action, "매장 설정 변경 확인", before, after), proposal, model


def execute(conn, store_id, account_id, request, key):
    _, p, model = prepare(conn, store_id, account_id, request, key)
    account = {"id":account_id}
    if isinstance(p, Basic):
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
    elif isinstance(p, Weekly):
        hours.replace_weekly_hours(store_id,model,account)
    elif isinstance(p, ExceptionDay):
        hours.put_exception(store_id,p.service_date,model,account)
    elif isinstance(p, DeleteException):
        hours.delete_exception(store_id,p.service_date,account)
    if isinstance(p, (Basic, Weekly, ExceptionDay, DeleteException)):
        from .merchant.store_reads import get_own_store_operations
        from .read_views import project
        report = get_own_store_operations(account_id, store_id)
        report["hours_as_of"] = conn.execute("SELECT clock_timestamp() AS at").fetchone()["at"].isoformat()
        receipt = {"updated_view": project("get_own_store_operations", report)}
        if isinstance(p, Weekly) and len(set(p.weekdays)) == 1:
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
