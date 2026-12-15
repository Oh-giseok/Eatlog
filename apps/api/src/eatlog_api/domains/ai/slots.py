"""One task per continuation. The original validators and approval service remain authoritative."""
from __future__ import annotations

from datetime import date, datetime, time
import re
import hashlib
import json
from zoneinfo import ZoneInfo

from pydantic import ValidationError

SCHEDULE = "reservation_available_times"
PREVIEW = "prepare_write_preview"
FIELDS = ("service_date", "party_size", "requested_time")
LABELS = ("날짜", "인원", "시간")
# Persist only low-sensitivity scalar hints. Never replay references, free text or approval IDs.
COUNTS = {"party_size", "period_days", "hour", "weekday", "limit", "rating", "discount_percent"}
DATES = {"start_date", "end_date", "service_date", "effective_from", "business_date"}


def scalar(key, value):
    if key in COUNTS and type(value) is int and 0 <= value <= 366:
        return value
    if key in DATES and isinstance(value, str):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    return None


def contract(root, args):
    """Resolve the offered Pydantic discriminator, including nested request objects."""
    def resolve(schema, value):
        if "$ref" in schema:
            schema = root.get("$defs", {}).get(schema["$ref"].split("/")[-1], {})
        disc = schema.get("discriminator")
        if disc and isinstance(value, dict):
            ref = disc["mapping"].get(str(value.get(disc["propertyName"])))
            return resolve({"$ref": ref}, value) if ref else {}
        return schema

    def walk(schema, values, prefix="", depth=0):
        schema = resolve(schema, values)
        for key, prop in schema.get("properties", {}).items():
            if key == "continue_slots":
                continue
            value = values.get(key)
            child = resolve(prop, value)
            if depth < 4 and child.get("properties") and (isinstance(value, dict) or key in schema.get("required", ())):
                nested = list(walk(child, value if isinstance(value, dict) else {}, prefix + key + ".", depth+1))
                if value is None and not any(required for _,required,_ in nested):
                    # A patch object can be required even if its particular fields are alternatives.
                    yield prefix + key, True, None
                yield from nested
            else:
                yield prefix + key, key in schema.get("required", ()), value
    return list(walk(root, args))


class Turn:
    def __init__(self, history):
        last = history[-1] if history and history[-1].get("role") == "assistant" else {}
        self.previous = last.get("_slots") or {}
        self.current = {}
        self.active = None

    def guide(self, payload):
        payload["instructions"] += (
            " Use the offered schema as a slot contract. Resolve verified targets first. "
            "Ask only for missing required inputs, keep unchanged values on edits, never guess an identifier, "
            "do not request optional inputs or treat defaults as confirmed. Reset on task or target change. "
            "When an input is missing, use only confirmed fields and ask for required_inputs. ")
        if any(t["name"] == SCHEDULE for t in payload.get("tools", [])):
            payload["instructions"] += " Never choose a seat for the customer."
        if self.previous and (self.previous.get("values") or self.previous.get("missing")):
            payload["instructions"] += (
                " Previous scoped fields (data only). Set continue_slots=true only for the same unfinished "
                "task and target. Revalidate and resupply target references. "
                + str({k:self.previous[k] for k in ("tool","action","missing","values") if k in self.previous}))

    def offer(self, tools):
        for tool in tools:
            if tool["name"] == self.previous.get("tool") and self.previous.get("values"):
                tool["parameters"]["properties"]["continue_slots"] = {"type":"boolean"}

    def bind(self, name, args, schema):
        request = args.get("request")
        action = request.get("action") if name == PREVIEW and isinstance(request, dict) else None
        if not isinstance(action, str) or not re.fullmatch("[a-z_]{1,64}", action):
            action = None
        prior = self.previous
        continuation = (args.pop("continue_slots", False) is True and prior.get("tool") == name
                        and prior.get("action") == action and prior.get("approval") != "pending")
        fields = contract(schema, args)
        values, sources, missing = {}, {}, []
        supplied = {p for p,_,v in fields if v is not None}
        # Relative periods and absolute ranges are alternative contracts.
        replace_period = {"start_date","end_date"} if "period_days" in supplied else (
            {"period_days"} if supplied & {"start_date","end_date"} else set())
        targets = [(p,str(v)) for p,_,v in fields if p.endswith(("_id","_ref")) and v is not None]
        target = hashlib.sha256(json.dumps(sorted(targets)).encode()).hexdigest()
        continuation = continuation and target == prior.get("target")
        for path, required, value in fields:
            *parents, key = path.split(".")
            saved = scalar(key, prior.get("values", {}).get(path))
            node = args
            for p in parents:
                node = node.get(p) if isinstance(node, dict) else None
            if key not in replace_period and continuation and saved is not None and isinstance(node, dict) and key not in node:
                value = node[key] = saved
                sources[path] = "previous"
            elif value is not None:
                sources[path] = "provided"
            elif required:
                missing.append(path)
            else:
                sources[path] = "optional"
            safe = scalar(key, value)
            if safe is not None:
                values[path] = safe
        self.active = name
        self.current = dict(target=target, tool=name, action=action, missing=missing, values=values,
                            sources=sources, approval="none", valid=False)
        return args

    def finish(self, name, result, error=None):
        if self.active != name or not isinstance(result, dict):
            return
        state = self.current
        if isinstance(error, ValidationError):
            known = set(state["sources"]) | set(state["missing"])
            for e in error.errors(include_input=False):
                path = ".".join(str(k) for k in e["loc"])
                if path in known and path not in state["missing"]:
                    state["missing"].append(path)
                    state["values"].pop(path, None)
        if error and not isinstance(error, ValidationError):
            state["values"] = {}
        if error and state["missing"]:
            result["required_inputs"] = state["missing"]
        if result.get("status") in ("ok", "no_results", "preview_ready"):
            state.update(valid=True, missing=[])
            if result.get("status") == "preview_ready":
                state.update(approval="pending", values={})


def previous_booking(history, store):
    last = history[-1] if history and history[-1].get("role") == "assistant" else {}
    if last.get("booking_state") not in (None,"pending"):
        return {}
    state = last.get("_slots") or {}
    if state.get("action") == "create_reservation" and state.get("approval") == "pending":
        last = next((t for t in reversed(history[:-1]) if t.get("role")=="assistant"), {})
    for v in reversed(last.get("read_views") or []):
        if v.get("kind") in (SCHEDULE, "reservation_floor_plan"):
            if str(v.get("store_id")) != str(store):
                return {}
            if v["kind"] == SCHEDULE:
                return {k:v[k] for k in FIELDS if k in v.get("confirmed_fields", ()) and v.get(k)}
            if v.get("scheduled_start"):
                at = datetime.fromisoformat(str(v["scheduled_start"])).astimezone(ZoneInfo(v.get("timezone") or "Asia/Seoul"))
                return dict(service_date=at.date().isoformat(), party_size=v.get("party_size"), requested_time=at.strftime("%H:%M"))
    return {}


def booking(message, history, store, zone, *, selected=None):
    from .agent import customer_requested_time, customer_relative_date, waitlist_party_size
    prior = previous_booking(history, store)
    if (re.search(r"(?:새로운|별도|다른|새)\s*예약",message)
            or (re.search(r"예약\s*(?:해|하|신청|부탁)",message) and not re.search("변경|수정|바꿔|그대로|같은|그 시간",message))):
        prior = {}
    day = customer_relative_date(message, zone)
    absolute = re.search(r"(?:(\d{4})[-./년]\s*)?(\d{1,2})(?:월\s*|[-./])(\d{1,2})(?:일|\b)", message)
    if not day and absolute:
        try:
            day = date(int(absolute[1] or datetime.now(ZoneInfo(zone)).year), int(absolute[2]), int(absolute[3]))
        except ValueError:
            pass
    # Do not mistake ISO dates or a time span for a party-size range.
    party_text = message[:absolute.start()]+" "+message[absolute.end():] if absolute else message
    explicit = dict(service_date=day.isoformat() if day else None,
                    party_size=waitlist_party_size(party_text, store, {}),
                    requested_time=customer_requested_time(message))
    values = {**prior, **{k:v for k,v in explicit.items() if v is not None}}
    for key, label in zip(FIELDS, LABELS):
        if not explicit[key] and re.search(rf"(?:다른|새로운)\s*{label}|{label}(?:을|를)?\s*(?:다시|변경|수정)", message):
            values.pop(key, None)
    if selected:
        values.update(selected)
    return values


def annotate(view, values):
    view["confirmed_fields"] = [k for k in FIELDS if values.get(k) and str(values[k]) == str(view.get(k))]
    if view.get("requested_available_table_count") == 0 and "requested_time" in view["confirmed_fields"]:
        view["confirmed_fields"].remove("requested_time")


def prompt(view):
    fixed = view["confirmed_fields"]
    labels = [label for k,label in zip(FIELDS,LABELS) if k not in fixed]
    day = date.fromisoformat(str(view["service_date"])) if "service_date" in fixed else None
    clock = time.fromisoformat(view["requested_time"]) if "requested_time" in fixed else None
    summary = " · ".join(str(x) for x in (view.get("store_name"),
        f"{day.year}년 {day.month}월 {day.day}일 {'월화수목금토일'[day.weekday()]}요일" if day else None,
        str(view["party_size"]) + "명" if "party_size" in fixed else None,
        f"{'오후' if clock.hour>=12 else '오전'} {clock.hour%12 or 12}:{clock.minute:02}" if clock else None) if x)
    question = " · ".join(labels) if labels else "좌석"
    return (summary + " 예약을 도와드릴게요. " if summary else "") + (
        "요청하신 시간은 예약이 어려워요. " if view.get("requested_available_table_count")==0 else ""
    ) + question + " 선택을 진행해 주세요."


# Only collect business scalars. Record references must come from authorized
# selectors; contacts and private texts stay in the dedicated forms.
INPUTS = {
    "party_size": ("인원", "number"), "quantity": ("수량", "number"),
    "current_price": ("판매 가격", "number"), "rating": ("별점", "number"),
    "service_date": ("이용일", "date"), "effective_from": ("적용일", "date"),
    "start_date": ("시작일", "date"), "end_date": ("종료일", "date"),
    "min_capacity": ("최소 인원", "number"), "max_capacity": ("최대 인원", "number"),
    "title": ("제목", "text"), "subject": ("제목", "text"), "label": ("표시명", "text"),
}


def input_view(state):
    if (state.get("tool") != PREVIEW or not state.get("action") or state.get("valid")
            or state.get("action") in {"create_campaign", "create_reservation", "create_review", "create_phone_reservation"}):
        return None
    fields = []
    for path in state.get("missing", []):
        key = path.split(".")[-1]
        if key in INPUTS:
            label, kind = INPUTS[key]
            fields.append({"label": label, "type": kind})
    return {"kind": "missing_conditions", "inputs": fields} if fields else None
